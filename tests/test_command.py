"""Exercise the actual process boundary without contacting a daemon."""
import json
import os
from pathlib import Path
import shlex
import signal
import subprocess
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest

PROGRAM = Path(os.environ.get("TEST_KEEPMOUNTS", Path(__file__).resolve().parents[1] / "keepmounts"))

# Record only an up invocation. Replies are synthetic, including the old project.
DOCKER = """
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
if args == ["compose", "version", "--short"]:
    print("5.8.0")
elif "config" in args:
    project = args[args.index("-p")+1]
    print(json.dumps({"name": project, "services": {"web": {"image": "test:v1"}}}))
elif args[:2] == ["container", "ls"]:
    if "label=com.docker.compose.project=old" in args:
        print("old-web-1")
elif args[:2] == ["container", "inspect"]:
    print(json.dumps([{"Name": "/old-web-1", "Id": "f00", "State": {"Running": True},
        "Config": {"Image": "test:v1", "Labels": {"com.docker.compose.service": "web", "com.docker.compose.project": "old"}},
        "Mounts": [], "HostConfig": {}}]))
elif args[:2] == ["image", "inspect"]:
    print('[{"Config": {}}]')
elif "up" in args:
    Path("executed").write_text(json.dumps(args))
    Path("process").write_text(f"{os.getpid()} {os.environ['IGNORED']}")
    sys.exit(37)
else:
    sys.exit(1)
"""

# Python ignores a closed pipe as soon as it starts, so the shell notes what it was given.
SHELL = """#!/bin/sh
IGNORED=$(sed -n 's/^SigIgn:[[:space:]]*//p' /proc/$$/status) exec python3 -I "$0.py" "$@"
"""


# A private stand-in for the deploy script. Only down leaves a marker.
HOOK = """#!/usr/bin/python3 -I
import json, os, sys
from pathlib import Path
args = sys.argv[1:]
case = os.environ["CASE"]
label = "com.docker.compose."
if args == ["compose", "version", "--short"]:
    print("5.8.0")
elif "config" in args:
    mount = {"type": "volume", "target": "/d"}
    if case != "anonymous":
        mount["source"] = "disk"
    service = {"image": "db:v1", "volumes": [mount]}
    print(json.dumps({"name": "blog", "services": {"db": service}, "volumes": {"disk": {"name": "blog_disk"}}}))
elif args[0] == "info":
    print("engine")
elif args[:2] == ["container", "ls"]:
    print("f00")
elif args[:2] == ["container", "inspect"]:
    labels = {label + "service": "db", label + "project": "blog", label + "oneoff": "False"}
    mount = {"Type": "volume", "Destination": "/d", "Name": "blog_disk"}
    print(json.dumps([{"Name": "/blog-db-1", "Id": "f00", "Config": {"Labels": labels},
                       "Mounts": [mount], "HostConfig": {}}]))
elif args[:2] == ["volume", "inspect"]:
    date = None if case == "undated" else "2026-04-09T00:00:00Z"
    print(json.dumps([{"Name": "blog_disk", "Driver": "local", "CreatedAt": date}]))
elif args[:2] == ["image", "inspect"]:
    print('[{"Config": {}}]')
elif args == ["compose", "-p", "blog", "down"]:
    Path("removed").touch()
else:
    sys.exit(1)
"""


class Command(unittest.TestCase):
    def test_missing_docker_points_to_the_demo(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "python3").symlink_to(sys.executable)
            call = subprocess.run([PROGRAM, "docker", "compose", "up"], env=dict(PATH=folder),
                                  capture_output=True, text=True, timeout=15)
        self.assertEqual((call.returncode, call.stdout), (78, ""))
        self.assertIn("cannot find docker. keepmounts --demo", call.stderr)

    def test_deploy_hook(self):
        hook = """
        run=$(mktemp -d "${records:?}/deploy.XXXXXXXX") &&
          "$0" --save "$run/mounts.json" docker compose -p blog &&
          "$0" --saved "$run/mounts.json" docker compose -p blog up --pull never -d &&
          docker compose -p blog down
        """
        for case, status, message in (("named", 0, "Checked paths agree"), ("anonymous", 78, "new anonymous"),
                                      ("undated", 78, "Missing creation time")):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as tmp:
                docker = Path(tmp, "docker")
                docker.write_text(HOOK)
                docker.chmod(0o755)
                records = Path(tmp, "mount records")
                records.mkdir()
                env = dict(os.environ, PATH=tmp + ":/usr/bin:/bin", CASE=case, records=str(records),
                           DOCKER_HOST="unix://" + tmp + "/unused.sock", DOCKER_CONTEXT="")
                result = subprocess.run(["bash", "-c", hook, PROGRAM], cwd=tmp, env=env, timeout=20,
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode, status, result.stderr)
                self.assertIn(message, result.stderr)
                self.assertEqual(len(list(records.glob("*/mounts.json"))), 1)
                self.assertEqual(Path(tmp, "removed").exists(), status == 0)

    def test_help_explains_the_status(self):
        call = subprocess.run([PROGRAM, "--help"], capture_output=True, text=True, timeout=15)
        self.assertEqual(call.returncode, 0)
        self.assertIn("Status 78: the update was stopped", call.stdout)
        self.assertIn("without Docker, and exit 0", call.stdout)

    def test_repair_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            docker = Path(tmp, "docker")
            docker.write_text(SHELL)
            Path(tmp, "docker.py").write_text(DOCKER)
            docker.chmod(0o755)
            executed = Path(tmp, "executed")
            env = dict(os.environ, PATH=tmp + ":/usr/bin:/bin")
            tail = ["-f", "db's files.yml", "--profile", "home", "up", "--pull", "never", "-d", "web"]
            changed = ["--from", "web=old-web-1", "docker", "compose", "-p", "new", *tail]

            def run(*args):
                with subprocess.Popen([PROGRAM, *args], cwd=tmp, env=env, text=True,
                                      stdout=subprocess.PIPE, stderr=subprocess.PIPE) as process:
                    out, errors = process.communicate(timeout=15)
                return SimpleNamespace(pid=process.pid, returncode=process.returncode, stdout=out, stderr=errors)

            stopped = run(*changed)
            self.assertEqual(stopped.returncode, 78, stopped.stderr)
            self.assertFalse(executed.exists())
            repair, = (shlex.split(line) for line in stopped.stderr.splitlines()
                       if line.lstrip().startswith("keepmounts "))
            self.assertEqual(repair, ["keepmounts", "docker", "compose", "-p", "old", *tail])
            self.assertEqual(run("--check", *repair[1:]).returncode, 0)
            self.assertFalse(executed.exists())
            retried = run(*repair[1:])
            self.assertEqual((retried.returncode, retried.stderr, retried.stdout), (37, "", ""))
            self.assertEqual(json.loads(executed.read_text()), repair[2:])
            # Docker has taken the place of keepmounts, so signals and a closed pipe reach it as without keepmounts.
            pid, ignored = Path(tmp, "process").read_text().split()
            self.assertEqual(int(pid), retried.pid)
            self.assertFalse(int(ignored, 16) & 1 << signal.SIGPIPE - 1)
            forced = run("--override", *changed)
            self.assertEqual(forced.returncode, 37)
            self.assertIn("is from the project old", forced.stderr)
            self.assertEqual(json.loads(executed.read_text()), changed[3:])

    def test_a_bad_answer_never_counts_as_checked(self):
        for answer in ("exit 1", "echo nonsense", "echo 5.8.0", "exit 0"):
            with tempfile.TemporaryDirectory() as tmp:
                docker = Path(tmp, "docker")
                docker.write_text("#!/bin/sh\n" + answer + "\n")
                docker.chmod(0o755)
                for mode in ([], ["--check"], ["--override"]):
                    call = subprocess.run([PROGRAM, *mode, "docker", "compose", "up"], cwd=tmp, text=True,
                                          env=dict(os.environ, PATH=tmp + ":/usr/bin:/bin"), capture_output=True, timeout=15)
                    self.assertEqual((call.returncode, call.stdout), (78, ""), (answer, mode))
                    self.assertTrue(call.stderr.startswith("keepmounts: "), call.stderr)

    def test_interrupt_ends_the_loop(self):
        with tempfile.TemporaryDirectory() as tmp:
            docker = Path(tmp, "docker")
            docker.write_text("#!/bin/sh\necho >> asked\nexec sleep 9\n")
            docker.chmod(0o755)
            loop = 'for project in one two; do "$0" docker compose up; done; echo went on'
            with subprocess.Popen(["env", "--default-signal=INT", "bash", "-c", loop, PROGRAM], cwd=tmp, text=True,
                                  env=dict(os.environ, PATH=tmp + ":/usr/bin:/bin"), start_new_session=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as shell:
                while not Path(tmp, "asked").exists():
                    self.assertIsNone(shell.poll())
                    time.sleep(0.05)
                os.killpg(shell.pid, signal.SIGINT)
                out, _ = shell.communicate(timeout=15)
            self.assertEqual((shell.returncode, out), (-signal.SIGINT, ""))
            self.assertEqual(Path(tmp, "asked").read_text(), "\n")


if __name__ == "__main__":
    unittest.main()
