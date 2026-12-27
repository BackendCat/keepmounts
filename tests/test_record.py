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
        if args[1:3] == ("volume", "ls"):
            self.assertEqual(args[3:], ("-q", "--filter", "label=" + LABEL + "project=blog"))
            return b"blog_disk" if self.volumes else b""
        if args[1:3] == ("system", "df"):
            self.assertEqual(args[3:5], ("-v", "--format"))
            self.assertIn('eq .Name "blog_disk"', args[5])
            return b"other 44MB\nblog_disk 2.048kB\nzero -1B\n"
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

    def before_down(self):
        self.invoke(self.save)
        self.members.clear()
        self.calls.clear()
        self.replay = ["--saved", str(self.path), *COMPOSE, "up", "--pull", "never", "-d"]

    def test_replay_is_read_only_and_uses_only_saved_containers(self):
        self.before_down()
        text = self.invoke(self.replay + ["--remove-orphans"])
        self.assertIn("Checking blog as saved at", text)
        self.assertIn("Checked paths agree", text)
        self.assertNotIn("container", [args[1] for args in self.calls])
        self.config["name"] = "notes"
        self.config["volumes"]["disk"]["name"] = "notes_disk"
        text = self.invoke(self.replay, 78)
        for word in ("blog", "notes", "blog_disk", "notes_disk", "/d could start EMPTY"):
            self.assertIn(word, text)
        for word in ("keepmounts docker", "external:", "override", "first start"):
            self.assertNotIn(word, text)

    def test_no_saved_service_is_silently_dropped_or_invented(self):
        self.before_down()
        services = self.config["services"]
        services["other"] = services.pop("db")
        text = self.invoke(self.replay, 78)
        self.assertIn("db: saved service missing", text)
        self.assertIn("other: cannot tell", text)
        self.assertNotIn("first start", text)

    def test_missing_reused_or_undated_volume(self):
        self.before_down()
        for changed in ({"CreatedAt": "2026-11-01T11:12:13Z"}, {"Driver": "other"}, {"CreatedAt": None}):
            self.volumes["blog_disk"] = dict(Name="blog_disk", CreatedAt="2026-10-02T11:12:13Z", Driver="local")
            self.volumes["blog_disk"].update(changed)
            self.assertIn("Cannot tell whether volume blog_disk", self.invoke(self.replay, 78))
        self.volumes.clear()
        self.assertIn("Cannot tell", self.invoke(self.replay, 78))

    def test_anonymous_volume_is_never_inherited(self):
        self.config["services"]["db"]["volumes"][0].pop("source")
        self.before_down()
        self.assertIn("a new anonymous volume", self.invoke(self.replay, 78))
        self.config["services"]["db"]["volumes"].clear()
        self.image["Volumes"] = {"/d": {}}
        self.assertIn("a new anonymous volume", self.invoke(self.replay, 78))

    def test_nested_mount_root_and_pgdata(self):
        self.before_down()
        volumes = self.config["services"]["db"]["volumes"]
        volumes.append({"type": "tmpfs", "target": "/d/new"})
        self.assertIn("/d/new", self.invoke(self.replay, 78))
        self.invoke(["--root", "db=/d/db", *self.replay])
        volumes.pop()
        self.image["Env"] = ["PGDATA=/d/new"]
        text = self.invoke(self.replay, 78)
        self.assertIn("moves from /d/db to /d/new", text)
        self.image.clear()
        self.assertIn("Only one", self.invoke(self.replay, 78))

    def test_second_replica_and_subpath_are_checked(self):
        other = deepcopy(self.db)
        other.update(Name="/blog-db-2", Id="b" * 64)
        other["HostConfig"]["Mounts"] = [{"Target": "/d", "VolumeOptions": {"Subpath": "blue"}}]
        self.members.append(other)
        self.config["services"]["db"]["scale"] = 2
        self.before_down()
        text = self.invoke(self.replay, 78)
        self.assertIn("blog-db-2", text)
        self.assertIn("blog_disk/blue", text)

    def test_same_bind_name_different_folder(self):
        directory = self.path.parent / "data"
        directory.mkdir()
        self.db["Mounts"] = [{"Type": "bind", "Destination": "/d", "Source": str(directory)}]
        self.config["services"]["db"]["volumes"] = [{"type": "bind", "target": "/d", "source": str(directory)}]
        with patch("sys.platform", "linux"):
            self.before_down()
            self.invoke(self.replay)
            directory.rename(directory.with_suffix(".old"))
            directory.mkdir()
            self.assertIn("device or inode", self.invoke(self.replay, 78))
            directory.rmdir()
            self.assertIn("missing", self.invoke(self.replay, 78))
        with patch("sys.platform", "darwin"), redirect_stderr(io.StringIO()), self.assertRaisesRegex(Unknown, "Linux Docker host"):
            main(self.replay)

    def test_wrong_server_bad_file_and_conflicting_modes(self):
        self.before_down()
        self.engine = b"server-two"
        with redirect_stderr(io.StringIO()), self.assertRaisesRegex(Unknown, "another Docker server"):
            main(self.replay)
        self.engine = b"server-one"
        with self.assertRaisesRegex(Unknown, "--from"):
            main(["--from", "db=container", *self.replay])
        with self.assertRaises(SystemExit), redirect_stderr(io.StringIO()):
            main(["--override", *self.replay])
        original = self.path.read_bytes()
        for broken in (b"", original[:80], b"{}", b'{"format":"keepmounts/1",' + original[1:],
                       original.replace(b"keepmounts/1", b"keepmounts/2"),
                       original.replace(b"blog_disk", b"notes_disk")):
            self.path.write_bytes(broken)
            with self.assertRaises(Unknown):
                main(self.replay)
        self.path.unlink()
        os.mkfifo(self.path)
        with self.assertRaisesRegex(Unknown, "regular file"):
            main(self.replay)

    def test_one_label_match_still_cannot_identify_the_volume(self):
        item = self.volumes["blog_disk"]
        item["Labels"] = {LABEL + "project": "blog", LABEL + "volume": "disk", "noise": "omit"}
        args = ["--volumes", "--project", "blog"]
        text = self.invoke(args, 78)
        for phrase in ("Cannot tell", "Do not attach", 'project="blog"', 'volume key="disk"',
                       'created="2026-10-02T11:12:13Z"', "size=unknown"):
            self.assertIn(phrase, text)
        for phrase in ("omit", "external:", "docker run", "likely"):
            self.assertNotIn(phrase, text)
        self.assertTrue(all(call[1] == "volume" for call in self.calls))
        self.volumes.clear()
        self.assertIn("No volumes found", self.invoke(args, 78))

    def test_volume_clues_treat_missing_and_zero_size_differently(self):
        self.volumes.update({"zero": {"Name": "zero", "UsageData": {"Size": 0}},
                             "unknown": {"Name": "unknown", "UsageData": {"Size": -1},
                                         "Labels": {LABEL + "volume": "disk\nfake"}}})
        text = self.invoke(["--volumes", "zero", "unknown", "missing"], 78)
        self.assertIn("missing  cannot read", text)
        self.assertIn("size=0 bytes", text)
        self.assertIn("size=unknown", text)
        self.assertIn('volume key="disk\\nfake"', text)
        self.assertNotIn("\nfake", text)
        self.assertTrue(all(call[1:3] == ("volume", "inspect") for call in self.calls))

    def test_disk_usage_is_opt_in_and_cannot_identify_a_volume(self):
        self.volumes["zero"] = {"Name": "zero"}
        args = ["--volumes", "--sizes", "zero", "blog_disk"]
        text = self.invoke(args, 78)
        self.assertIn("Cannot tell", text)
        self.assertIn("size=2.048kB", text)
        self.assertIn("size=unknown", text)
        self.assertNotIn("44MB", text)
        for bad in (["--volumes"], ["--volumes", "--project", "blog", "disk"],
                    ["--volumes", "--sizes", "bad{{name}}"], ["--sizes", *COMPOSE, "up"]):
            with self.assertRaises(Unknown):
                main(bad)

    def test_project_file_cannot_replace_a_saved_data_bind(self):
        host = str(self.path.parent)
        self.db["Config"].update(Env=[], Volumes=None)
        self.db["Mounts"] = [{"Type": "bind", "Source": host, "Destination": "/d"}]
        self.db["HostConfig"]["Binds"] = [host + ":/d:rw"]
        self.image.clear()
        self.config["services"]["db"].update(volumes=[], configs=[{"source": "app", "target": "/d"}])
        with patch("sys.platform", "linux"):
            self.before_down()
            for config in ({"file": "/another/file"}, {"content": "x"}):
                self.config["configs"] = {"app": config}
                self.assertIn("/d", self.invoke(self.replay, 78))
            self.config["configs"] = {"app": {"file": host}}
            # The only bind still supplies that file. There is no data root left to check.
            self.assertIn("No saved data paths", self.invoke(self.replay, 78))
            self.config["services"]["db"]["configs"][0]["target"] = "/d/child"
            self.config["services"]["db"]["volumes"] = [{"type": "bind", "source": host, "target": "/d"}]
            self.config["configs"] = {"app": {"file": "/another/file"}}
            self.assertIn("/d/child", self.invoke(self.replay, 78))

    def test_incomplete_inspect_cannot_authorize_down(self):
        self.db["Config"].update(Env=[], Volumes=None)
        self.db["Mounts"] = []
        for bind in ("/missing:/d:rw", "disk:/d", "/d"):
            self.db["HostConfig"]["Binds"] = [bind]
            with self.assertRaisesRegex(Unknown, "incomplete"):
                main(self.save)
            self.assertFalse(self.path.exists())

    def test_undated_volume_preserves_evidence_but_stops_deploy(self):
        del self.volumes["blog_disk"]["CreatedAt"]
        with redirect_stderr(io.StringIO()), self.assertRaisesRegex(Unknown, "creation.*blog_disk"):
            main(self.save)
        self.assertTrue(self.path.exists())
        self.assertIn("Cannot tell", self.invoke(["--saved", str(self.path), *COMPOSE, "up"], 78))

    def test_no_data_paths_is_not_a_successful_comparison(self):
        self.db["Mounts"] = []
        self.db["Config"].update(Env=[], Volumes=None)
        self.image.clear()
        self.config["services"]["db"]["volumes"].clear()
        self.before_down()
        text = self.invoke(self.replay, 78)
        self.assertIn("No saved data paths", text)
        self.assertNotIn("Checked paths agree", text)

    def test_mixed_project_names_the_container_with_no_data_path(self):
        web = deepcopy(self.db)
        web.update(Name="/blog-web-1", Id="b" * 64, Mounts=[])
        web["Config"].update(Volumes=None, Env=[])
        web["Config"]["Labels"][LABEL + "service"] = "web"
        self.members.append(web)
        self.config["services"]["web"] = {"image": "db:v1", "environment": {"PGDATA": ""}}
        self.before_down()
        self.assertIn("blog-web-1", self.invoke(self.replay))

    def test_truncated_record_points_to_the_file(self):
        self.before_down()
        self.path.write_bytes(self.path.read_bytes()[:80])
        with self.assertRaisesRegex(Unknown, "invalid or duplicate JSON in the mount record"):
            main(self.replay)
