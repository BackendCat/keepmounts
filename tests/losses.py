"""Reproduce the six detachments with one live predecessor. Never renew a real volume."""
import json
from pathlib import Path
import subprocess
import sys

from deploy import docker, identity, vacant

PROJECT = "night-mounts-loss"
CONTAINER = PROJECT + "-db-1"
OLD = PROJECT + ":old"
NEW = PROJECT + ":new"


def write(path, *, mounts=("store:/d", "./files:/media"), image=OLD, volume=None):
    service = dict(image=image, network_mode="none", pull_policy="never", volumes=mounts)
    volumes = dict(store={"name": volume} if volume else {}, extra={})
    path.write_text(json.dumps(dict(services={"db": service}, volumes=volumes)))


def compare(program, args, name):
    dry = docker(*args[:5], "--dry-run", *args[5:])
    Path(name + ".dry").write_text(dry.stdout + dry.stderr)
    if not program:
        return
    dest = Path(name + ".json")
    dest.write_text(docker(*args[:5], "config", "--format", "json").stdout)
    call = subprocess.run(["node", program, "--file", "old.json", "--compare", str(dest), "--json"],
                          capture_output=True, text=True, timeout=30)
    if call.returncode not in (0, 1):
        raise RuntimeError(call.stderr)
    Path(name + ".review").write_text(call.stdout)
    print(name, "MOTSELL", call.returncode, flush=True)


def run(tool, program):
    path = Path("a/compose.json")
    moved = Path("b/compose.json")
    for folder in (path.parent, moved.parent):
        folder.mkdir()
    (path.parent / "files").mkdir()
    write(path)
    base = ["compose", "-p", PROJECT, "-f", str(path)]
    Path("old.json").write_text(docker(*base, "config", "--format", "json").stdout)

    docker(*base, "up", "-d")
    original = identity(CONTAINER)
    docker("exec", CONTAINER, "/marker", "write", "old")

    def trial(name, keyword, *, file=path, project=PROJECT, renew=False, **options):
        write(file, **options)
        args = ["compose", "-p", project, "-f", str(file), "up", "-d", "--force-recreate"]
        if renew:
            args.append("-V")
        compare(program, args, name)
        flags = ["--from", "db=" + CONTAINER] if project != PROJECT else []
        call = subprocess.run([tool, "--check", *flags, "docker", *args],
                              capture_output=True, text=True, timeout=90)
        expected = 78 if keyword else 0
        if call.returncode != expected or (keyword and keyword not in call.stderr) or (
                not keyword and (call.stdout or call.stderr)):
            raise RuntimeError((name, expected, call.returncode, call.stdout, call.stderr))
        print(name, call.returncode, call.stderr.rstrip(), flush=True)

    trial("same", "")
    trial("project", "docker compose -p " + PROJECT, project=PROJECT + "-other")
    trial("name", "external: true", volume=PROJECT + "-new")
    trial("image", "migration", image=NEW)
    trial("sibling", "", mounts=("store:/d", "./files:/media", "extra:/d2"))
    trial("child", "Remove the extra mount", mounts=("store:/d", "./files:/media", "extra:/d/a"))
    anonymous = ("/d", "./files:/media")
    trial("reuse", "", mounts=anonymous)
    trial("renew", "anonymous", mounts=anonymous, renew=True)
    trial("bind", "Docker will make an empty folder there", file=moved)
    if (moved.parent / "files").exists() or identity(CONTAINER) != original:
        raise RuntimeError("preview changed deployment")
    if docker("exec", CONTAINER, "/marker", "read", "old").stdout != "111111":
        raise RuntimeError("preview lost markers")


def main(tool, archive, program=None):
    vacant("container", CONTAINER)
    names = [PROJECT + "_" + key for key in ("store", "extra")]
    for name in names:
        vacant("volume", name)
    images = []
    try:
        for tag, target in ((OLD, "/d"), (NEW, "/new")):
            vacant("image", tag)
            docker("image", "import", "-c", 'ENTRYPOINT ["/marker"]', "-c", "VOLUME " + target,
                   "-c", "ENV PGDATA=" + target + "/a", archive, tag)
            images.append(tag)
        run(tool, program)
    finally:
        docker("container", "rm", "-f", CONTAINER, required=False)
        for name in names:
            docker("volume", "rm", name, required=False)
        for image in images:
            docker("image", "rm", image)


if __name__ == "__main__":
    main(*sys.argv[1:])
