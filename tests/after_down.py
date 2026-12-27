"""Real Compose and a local tests/marker.c archive. Use a disposable Linux daemon."""
from contextlib import ExitStack
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile


def call(*args, status=0):
    result = subprocess.run(args, text=True, capture_output=True, timeout=90)
    if result.returncode != status:
        raise RuntimeError((args, result.returncode, result.stdout, result.stderr))
    return result.stderr if status else result.stdout.strip()


def docker(*args):
    return call("docker", *args)


def reserve(kind, name):
    result = call("docker", kind, "inspect", name, status=1)
    if "no such" not in result.lower():
        raise RuntimeError(result)


def run(tool, archive, cleanup):
    project = "night-keep-before-down-" + secrets.token_hex(6)
    image, volume = project + ":v1", project + "_disk"
    db, holder = project + "-db-1", project + "-holder"
    print(project, flush=True)
    for kind, name in (("image", image), ("volume", volume), ("container", db), ("container", holder)):
        reserve(kind, name)
    docker("image", "import", "-c", 'ENTRYPOINT ["/marker"]', archive, image)
    cleanup.callback(docker, "image", "rm", image)

    compose = ["compose", "-p", project, "-f", "compose.yaml"]
    save = [tool, "--save", "before.json", "docker", *compose]
    check = [tool, "--saved", "before.json", "docker", *compose, "up", "--pull", "never", "-d"]
    path = Path("compose.yaml")
    folder = Path("files")
    folder.mkdir()
    base = ["disk:/d", "./files:/files"]

    def plan(mounts, pgdata="/d/db"):
        service = dict(image=image, container_name=db, network_mode="none", volumes=mounts, stop_grace_period="1s",
                       environment={"PGDATA": pgdata, "UNRELATED": "do-not-store"})
        path.write_text(json.dumps({"services": {"db": service}, "volumes": {"disk": {}}}))

    def up(stack):
        stack.callback(docker, "rm", "-fv", db)
        docker(*compose, "up", "-d", "--pull", "never")
        assert docker("container", "inspect", "--format", "{{.Name}}", db) == "/" + db

    plan(base)
    cleanup.callback(docker, "volume", "rm", volume)
    with ExitStack() as live:
        up(live)
        docker("exec", db, "/marker", "write", "old")
        call(*save)
        call(*check)  # The deploy hook checks the record before allowing removal.
        raw = Path("before.json").read_bytes()
        assert b"do-not-store" not in raw and volume.encode() in raw
        assert "already exists" in call(*save, status=78)
        assert raw == Path("before.json").read_bytes()
    # Exact removal leaves the named volume, as down without -v would.
    assert "No service containers" in call(*save, status=78)
    call(*check)
    assert "Do not attach" in call(tool, "--volumes", "--project", project, status=78)
    assert 'volume key="disk"' in call(tool, "--volumes", volume, status=78)
    plan(base + ["/d/log"])
    assert "/d/log could start EMPTY" in call(*check, status=78)
    plan(["disk:/d"])
    config = json.loads(path.read_text())
    Path("settings").write_text("synthetic")
    config["configs"] = {"settings": {"file": "./settings"}}
    config["services"]["db"]["configs"] = [{"source": "settings", "target": "/files"}]
    path.write_text(json.dumps(config))
    assert "/files could start EMPTY" in call(*check, status=78)
    plan(base, "/d/next")
    assert "moves from /d/db to /d/next" in call(*check, status=78)
    plan(base)
    folder.rename("original")
    folder.mkdir()
    assert "device or inode" in call(*check, status=78)
    folder.rmdir()
    Path("original").rename(folder)
    reserve("container", db)
    call(*check)
    with ExitStack() as live:
        up(live)
        assert docker("exec", db, "/marker", "read", "old") == "111111"

    # Hold this one anonymous volume over rm -fv, just as down leaves it behind.
    plan(["/d"])
    with ExitStack() as live:
        up(live)
        mounts = json.loads(docker("container", "inspect", "--format", "{{json .Mounts}}", db))
        anon, = [m["Name"] for m in mounts if m["Destination"] == "/d" and m["Type"] == "volume"]
        docker("create", "--network", "none", "--name", holder, "-v", anon + ":/kept", image)
        cleanup.callback(docker, "volume", "rm", anon)
        cleanup.callback(docker, "rm", "-fv", holder)
        call(tool, "--save", "anon.json", "docker", *compose)
        assert "a new anonymous volume" in call(tool, "--saved", "anon.json", *check[3:], status=78)
    docker("volume", "inspect", anon)
    text = call(tool, "--saved", "anon.json", *check[3:], status=78)
    assert anon in text and "a new anonymous volume" in text and "external:" not in text
    assert "Cannot tell" in call(tool, "--volumes", anon, status=78)
    reserve("container", db)
    print("Saved mounts, six probes, changed plans, bind identity, surviving anonymous volume and clues passed.")


if __name__ == "__main__":
    program, tar = (str(Path(arg).resolve(strict=True)) for arg in sys.argv[1:])
    with tempfile.TemporaryDirectory() as directory, ExitStack() as stack:
        os.chdir(directory)
        run(program, tar, stack)
