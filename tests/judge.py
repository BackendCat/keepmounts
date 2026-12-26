"""Run in fresh scratch with the synthetic marker image already imported."""
import json
from pathlib import Path
import random
import shutil
import subprocess
import sys

PREFIX = "night-mounts-judge-"
IMAGE = "night-mounts-judge:v1"
VOLUMES = [PREFIX + name for name in ("oak", "ash", "elm")]
TARGETS = ("/d", "/d/a", "/d/a/b", "/d/c", "/d/log", "/d/ab")
RANDOM = random.Random(2612)


def docker(*args, required=True):
    call = subprocess.run(["docker", *args], capture_output=True, text=True, timeout=90)
    if required and call.returncode:
        raise RuntimeError((args, call.stderr))
    return call


def vacant(kind, name):
    check = docker(kind, "inspect", name, "--format", "{{.Name}}", required=False)
    if not name.startswith("night-mounts-") or not check.returncode or "no such" not in check.stderr.lower():
        raise RuntimeError(f"cannot reserve {name}")


def source():
    pick = RANDOM.randrange(10)
    if pick == 0:
        return "tmpfs", "", ""
    if pick <= 2:
        return "bind", str(Path(PREFIX + str(pick)).resolve()), ""
    return "volume", RANDOM.choice(VOLUMES), RANDOM.choice(["", "", "blue", "green"])


def plans():
    old = {target: source() for target in TARGETS if target == "/d" or RANDOM.random() < 0.35}
    new = old.copy()
    for _ in range(RANDOM.randrange(4)):
        target = RANDOM.choice(TARGETS)
        if target != "/d" and target in new and RANDOM.choice([True, False]):
            del new[target]
        else:
            new[target] = source()
    return old, new


def execute(action, index, plan):
    name = PREFIX + action
    args = ["run", "--name", name, "--network", "none", "--pull", "never"]
    for target, (kind, src, sub) in plan.items():
        spec = f"type={kind},dst={target}"
        if src:
            spec += ",src=" + src
        if sub:
            spec += ",volume-subpath=" + sub
        args.extend(["--mount", spec])
    try:
        return docker(*args, IMAGE, action, str(index)).stdout.strip()
    finally:
        docker("container", "rm", name)


def main(count, start=0):
    for action in ("write", "read", "seed"):
        vacant("container", PREFIX + action)
    for volume in VOLUMES:
        vacant("volume", volume)
    for i in (1, 2):
        base = Path(PREFIX + str(i))
        base.mkdir()
        # Keep every possible bind directory removable by the test user.
        for target in TARGETS:
            for parent in TARGETS:
                if target.startswith(parent + "/"):
                    (base / Path(target).relative_to(parent)).mkdir(parents=True, exist_ok=True)
    created = []
    try:
        for volume in VOLUMES:
            docker("volume", "create", volume)
            created.append(volume)
            execute("seed", 0, {"/d": ("volume", volume, "")})
        for _ in range(start):
            plans()
        for index in range(start, count):
            if shutil.disk_usage(".").free < 5 * 1024**3:
                raise RuntimeError("scratch space low")
            old, new = plans()
            execute("write", index, old)
            seen = execute("read", index, new)
            if len(seen) != len(TARGETS) or set(seen) - set("01"):
                raise RuntimeError((index, seen))
            print(json.dumps([old, new, seen]), flush=True)
    finally:
        for volume in created:
            docker("volume", "rm", volume)


if __name__ == "__main__":
    main(*map(int, sys.argv[1:]))
