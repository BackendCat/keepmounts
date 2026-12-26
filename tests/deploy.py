"""Compare the installed command with actual replacements of generated projects."""
from collections import Counter
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys

from judge import TARGETS, docker, vacant

IMAGE = "night-mounts-live:v1"
PREFIX = "night-mounts-up-"


def guarded(tool, args, expected=None):
    call = subprocess.run([tool, "docker", *args], text=True, capture_output=True, timeout=120)
    if call.returncode not in ((0, 78) if expected is None else (expected,)):
        raise RuntimeError((args, call.returncode, call.stdout, call.stderr))
    return call


def project(image, mounts):
    volumes = {}
    rows = []
    for target, (kind, source, offset) in mounts.items():
        row = dict(type=kind, source=source, target=target)
        if kind == "volume":
            volumes[source] = {"external": True}
            if offset:
                row["volume"] = {"subpath": offset}
        rows.append(row)
    service = dict(image=image, network_mode="none", volumes=rows, pull_policy="never")
    return dict(services=dict(db=service), volumes=volumes)


def generate(index, volumes, binds):
    rng = random.Random(53000 + index)

    def source():
        if rng.randrange(3) == 0:
            return "bind", rng.choice(binds), ""
        return "volume", rng.choice(volumes), rng.choice(["", "blue", "green"])

    old = {t: source() for t in TARGETS if t == "/d" or rng.random() < 0.3}
    new = old.copy()
    for _ in range(rng.randrange(4)):
        target = rng.choice(TARGETS)
        if target != "/d" and target in new and rng.choice([True, False]):
            del new[target]
        else:
            new[target] = source()
    return old, new


def identity(name):
    return docker("container", "inspect", "--format", "{{.Id}}", name).stdout.strip()


def replace(tool, index, old, new):
    name = PREFIX + str(index)
    container = name + "-db-1"
    vacant("container", container)
    config = Path(name + ".json")
    args = ["compose", "-p", name, "-f", str(config), "up", "-d", "--force-recreate"]
    config.write_text(json.dumps(project(IMAGE, old)))
    try:
        docker(*args)
        original = identity(container)
        probe = ("exec", container, "/marker")
        docker(*probe, "write", str(index))
        if docker(*probe, "read", str(index)).stdout != "111111":
            raise RuntimeError(("before", index))

        config.write_text(json.dumps(project(IMAGE, new)))
        call = guarded(tool, args)
        if call.returncode == 78:
            if identity(container) != original or docker(*probe, "read", str(index)).stdout != "111111":
                raise RuntimeError(("stop replaced predecessor", index))
            # Only the judge deliberately performs the predicted loss.
            docker(*args)
        if identity(container) == original:
            raise RuntimeError(("no replacement", index))
        seen = docker(*probe, "read", str(index)).stdout
        if len(seen) != 6 or set(seen) - set("01") or (call.returncode == 0) != (seen == "111111"):
            raise RuntimeError((index, old, new, seen, call.stderr))
        print(index, call.returncode, seen, flush=True)
        return call.returncode
    finally:
        docker("container", "rm", "-f", container)


def main(tool, count, start):
    volumes = [PREFIX + name for name in ("oak", "elm")]
    binds = []
    for i in range(2):
        base = Path(PREFIX + str(i)).resolve()
        base.mkdir()
        binds.append(str(base))
        for child in TARGETS:
            for parent in TARGETS:
                if child.startswith(parent + "/"):
                    (base / Path(child).relative_to(parent)).mkdir(parents=True, exist_ok=True)

    seed = PREFIX + "seed"
    vacant("container", seed)
    created = []
    counts = Counter()
    try:
        for name in volumes:
            vacant("volume", name)
            docker("volume", "create", name)
            created.append(name)
            try:
                docker("run", "--name", seed, "--pull", "never", "--network", "none",
                       "-v", name + ":/d", IMAGE, "seed", "0")
            finally:
                docker("container", "rm", "-f", seed)

        for index in range(start, count):
            if shutil.disk_usage(".").free < 5 * 1024**3:
                raise RuntimeError("scratch space low")
            counts[replace(tool, index, *generate(index, volumes, binds))] += 1
        print(counts)
    finally:
        for name in created:
            docker("volume", "rm", name)


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 0)
