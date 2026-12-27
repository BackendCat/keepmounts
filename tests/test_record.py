"""The daemon and Compose replies are synthetic. No test can run up or down."""
from contextlib import redirect_stderr
from copy import deepcopy
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch

from storage import Unknown, publish

main = runpy.run_path(str(Path(__file__).resolve().parents[1] / "keepmounts"))["main"]
COMPOSE = ["docker", "compose", "-p", "blog"]
LABEL = "com.docker.compose."


class Record(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "before.json")
        self.save = ["--save", str(self.path), *COMPOSE]
        self.config = {"name": "blog", "services": {"db": {"image": "db:v1", "volumes": [
            {"type": "volume", "source": "disk", "target": "/d"}]}}, "volumes": {"disk": {"name": "blog_disk"}}}
        self.db = {"Name": "/blog-db-1", "Id": "a" * 64, "State": {"Running": True, "Pid": 0},
                   "Config": {"Env": ["OTHER=omit", "PGDATA=/d/db"], "Volumes": {"/d": {}},
                              "Labels": {LABEL + "project": "blog", LABEL + "service": "db",
                                         LABEL + "oneoff": "False", "unrelated": "omit"}},
                   "HostConfig": {}, "Mounts": [{"Type": "volume", "Name": "blog_disk",
                                                 "Destination": "/d", "Source": "/omit"}]}
        self.members = [self.db]
        self.volumes = {"blog_disk": {"Name": "blog_disk", "CreatedAt": "2026-10-02T11:12:13Z",
                                     "Driver": "local", "Options": {"device": "omit"}}}
        self.engine = b"server-one"
        self.lists = 0
        self.race = False
        self.image = {"Env": ["PGDATA=/d/db"]}
        self.calls = []
        for guard in (patch.dict(main.__globals__, run=self.run_docker),
                      patch("os.execvp", side_effect=AssertionError("started Compose"))):
            guard.start()
            self.addCleanup(guard.stop)

    def run_docker(self, *args):
        self.calls.append(args)
        if args == ("docker", "compose", "version", "--short"):
            return b"5.8.0"
        if args == (*COMPOSE, "config", "--format", "json"):
            return json.dumps(self.config).encode()
        if args == ("docker", "info", "--format", "{{.ID}}"):
            return self.engine
        if args[1:3] == ("context", "inspect"):
            return b"unix:///var/run/docker.sock"
        if args[1:3] == ("container", "ls"):
            self.assertIn("label=" + LABEL + "project=blog", args)
            self.assertIn("label=" + LABEL + "oneoff=False", args)
            self.lists += 1
            if self.race and self.lists > 1:
                return b""
            return "\n".join(c["Id"] for c in self.members).encode()
        self.assertEqual(args[2:4], ("inspect", "--"))
        if args[1] == "container":
            known = {c["Id"]: c for c in self.members}
        elif args[1] == "image":
            known = {"db:v1": {"Config": self.image}}
        else:
            self.assertEqual(args[1], "volume")
            known = self.volumes
        if not set(args[4:]) <= known.keys():
            raise Unknown("no such object")
        return json.dumps([known[k] for k in args[4:]]).encode()

    def invoke(self, args, status=0):
        out = io.StringIO()
        with redirect_stderr(out):
            result = main(args)
        self.assertEqual(result, status, out.getvalue())
        return out.getvalue()

    def test_save_records_every_replica_but_no_full_inspect(self):
        other = deepcopy(self.db)
        other.update(Name="/blog-db-2", Id="b" * 64, State={"Running": False})
        other["HostConfig"] = {"Mounts": [{"Target": "/d", "VolumeOptions": {"Subpath": "blue"}}],
                               "Tmpfs": {"/tmp": "rw"}}
        self.members.append(other)
        self.assertIn("blog (2 containers)", self.invoke(self.save))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        raw = self.path.read_text()
        self.assertNotIn("omit", raw)
        data = json.loads(raw)
        self.assertEqual((data["format"], data["engine"], data["project"]), ("keepmounts/1", "server-one", "blog"))
        first, second = data["containers"]
        self.assertEqual((first["pgdata"], first["declared"]), ("/d/db", ["/d"]))
        self.assertEqual(second["mounts"][0]["Subpath"], "blue")
        self.assertEqual(second["mounts"][1], {"Type": "tmpfs", "Destination": "/tmp"})
        self.assertEqual(data["volumes"]["blog_disk"]["driver"], "local")

    def test_save_refuses_an_empty_or_changing_project(self):
        self.race = True
        with self.assertRaisesRegex(Unknown, "changed"):
            main(self.save)
        self.members.clear()
        with self.assertRaisesRegex(Unknown, "No service"):
            main(self.save)
        self.assertFalse(self.path.exists())

    def test_save_requires_a_whole_project(self):
        for args in (self.save + ["up"], self.save + ["down"], ["--root", "db=/d", *self.save],
                     ["--from", "db=other", *self.save], ["--save", "", *COMPOSE]):
            with self.assertRaises(Unknown):
                main(args)
        self.assertFalse(self.calls)
        self.db["Config"]["Env"] = ["PGDATA=/d/../else"]
        with self.assertRaises(Unknown):
            main(self.save)
        self.assertFalse(self.path.exists())

    def test_no_overwrite_even_through_symlink(self):
        self.invoke(self.save)
        before = self.path.read_bytes()
        link = self.path.with_suffix(".link")
        link.symlink_to(self.path)
        for path in (self.path, link):
            with self.assertRaisesRegex(Unknown, "already exists"):
                publish(path, b"replacement")
        self.assertEqual(self.path.read_bytes(), before)
        self.assertTrue(link.is_symlink())

    def test_failed_write_leaves_no_record(self):
        with patch("os.fsync", side_effect=OSError("full")), self.assertRaises(OSError):
            main(self.save)
        self.assertEqual(list(self.path.parent.iterdir()), [])
