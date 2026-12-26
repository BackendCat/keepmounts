"""Exercise the actual process boundary without contacting a daemon."""
import json
import os
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

PROGRAM = Path(os.environ.get("TEST_KEEPMOUNTS", Path(__file__).resolve().parents[1] / "keepmounts"))

# Record only an up invocation. Replies are synthetic, including the old project.
DOCKER = """#!/usr/bin/python3 -I
import json, sys
from pathlib import Path
args = sys.argv[1:]
if args == ["compose", "version", "--short"]:
    print("5.8.0")
elif "config" in args:
    project = args[args.index("-p")+1]
    print(json.dumps({"name": project, "services": {"web": {"image": "test:v1"}}}))
elif args[:2] == ["container", "inspect"]:
    print(json.dumps([{"Name": "/old-web-1", "State": {"Running": True},
        "Config": {"Labels": {"com.docker.compose.service": "web", "com.docker.compose.project": "old"}},
        "Mounts": [], "HostConfig": {}}]))
elif args[:2] == ["image", "inspect"]:
    print('[{"Config": {}}]')
elif "up" in args:
    Path("executed").write_text(json.dumps(args))
    sys.exit(37)
else:
    sys.exit(1)
"""


class Command(unittest.TestCase):
    def test_repair_and_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            docker = Path(tmp, "docker")
            docker.write_text(DOCKER)
            docker.chmod(0o755)
            executed = Path(tmp, "executed")
            env = dict(os.environ, PATH=tmp + ":/usr/bin:/bin")
            tail = ["-f", "db's files.yml", "--profile", "home", "up", "--pull", "never", "-d", "web"]
            changed = ["--from", "web=old-web-1", "docker", "compose", "-p", "new", *tail]

            def run(*args):
                return subprocess.run([PROGRAM, *args], cwd=tmp, env=env,
                                      capture_output=True, text=True, timeout=15)

            stopped = run(*changed)
            self.assertEqual(stopped.returncode, 78, stopped.stderr)
            self.assertFalse(executed.exists())
            repair = shlex.split(stopped.stderr.splitlines()[1])
            self.assertEqual(repair, ["keepmounts", "docker", "compose", "-p", "old", *tail])
            self.assertEqual(run("--check", *repair[1:]).returncode, 0)
            self.assertFalse(executed.exists())
            retried = run(*repair[1:])
            self.assertEqual((retried.returncode, retried.stderr, retried.stdout), (37, "", ""))
            self.assertEqual(json.loads(executed.read_text()), repair[2:])
            forced = run("--override", *changed)
            self.assertEqual(forced.returncode, 37)
            self.assertIn("Project changed", forced.stderr)
            self.assertEqual(json.loads(executed.read_text()), changed[3:])


if __name__ == "__main__":
    unittest.main()
