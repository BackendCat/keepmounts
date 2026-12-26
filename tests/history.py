"""Follow two synthetic histories across a stop, a retry and an explicit override."""
import json
from pathlib import Path
import subprocess
import sys

from deploy import IMAGE, docker, identity, vacant
from judge import TARGETS

PROJECT = "night-mounts-history"
CONTAINER = PROJECT + "-db-1"


def history(tool):
    for folder in ("first", "second"):
        for path in TARGETS:
            (Path(folder) / Path(path).relative_to("/d")).mkdir(parents=True, exist_ok=True)
    file = Path("stack.json")
    args = ["compose", "-p", PROJECT, "-f", str(file), "up", "-d", "--force-recreate", "--pull", "never"]

    def source(folder):
        service = dict(image=IMAGE, network_mode="none", volumes=["./" + folder + ":/d"])
        file.write_text(json.dumps(dict(services=dict(db=service))))

    def update(expected, *options):
        before = identity(CONTAINER)
        call = subprocess.run([tool, *options, "docker", *args], capture_output=True, text=True, timeout=90)
        replaced = identity(CONTAINER) != before
        if call.returncode != expected or replaced != (expected == 0 and "--check" not in options):
            raise RuntimeError((expected, replaced, call.returncode, call.stderr))

    def mark(action, label, expected=""):
        result = docker("exec", CONTAINER, "/marker", action, label).stdout
        if result != expected:
            raise RuntimeError((action, label, result))

    vacant("container", CONTAINER)
    source("first")
    try:
        docker(*args)
        mark("write", "first")
        source("missing")
        update(78)
        if Path("missing").exists():
            raise RuntimeError("stop created the missing bind")
        source("first")
        update(0)
        mark("read", "first", "111111")
        source("second")
        update(78)
        mark("read", "first", "111111")
        update(0, "--override")
        mark("read", "first", "000000")
        mark("write", "second")
        update(0, "--check")
        update(0)
        mark("read", "second", "111111")
        source("first")
        update(78)
        mark("read", "second", "111111")
        update(0, "--override")
        mark("read", "first", "111111")
        mark("read", "second", "000000")
    finally:
        docker("container", "rm", "-f", CONTAINER)


if __name__ == "__main__":
    history(sys.argv[1])
