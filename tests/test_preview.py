import io
import os
import tempfile
import json
import runpy
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import Mock, patch

from storage import Unknown, live_rows, planned_rows, read_json

tool = runpy.run_path(str(Path(__file__).resolve().parents[1] / "keepmounts"))
main = tool["main"]
command = ["docker", "compose", "up", "-d"]


class Preview(unittest.TestCase):
    def setUp(self):
        self.service = {"image": "sample:v1", "volumes": [
            {"type": "volume", "target": "/data", "source": "store"}]}
        self.config = {"name": "night-mounts-test", "services": {"db": self.service},
                       "volumes": {"store": {"name": "night-mounts-disk"}}}
        self.image = {"Config": {"Env": ["PGDATA=/data/db"], "Volumes": {}}}
        self.old = {"Name": "/night-mounts-test-db-1", "State": {"Running": True, "Pid": 123},
                    "Config": {"Env": ["PGDATA=/data/db"], "Labels": {
                        "com.docker.compose.service": "db",
                        "com.docker.compose.project": "night-mounts-test"}},
                    "Mounts": [{"Type": "volume", "Destination": "/data",
                                "Name": "night-mounts-disk", "Driver": "local"}],
                    "HostConfig": {}}
        self.volume = {"Driver": "local", "Name": "night-mounts-disk"}

    def engine(self, *args):
        if args == ("compose", "version", "--short"):
            return b"5.8.0"
        if args == ("compose", "config", "--format", "json"):
            return json.dumps(self.config)
        if args[:2] == ("context", "inspect"):
            return b"unix:///var/run/docker.sock"
        self.assertEqual(args[1:3], ("inspect", "--"))
        item = {"image": self.image, "volume": self.volume, "container": self.old}[args[0]]
        return json.dumps([item])

    def preview(self, expected, *options, extra=()):
        errors = io.StringIO()
        with patch.dict(main.__globals__, docker=self.engine), redirect_stderr(errors):
            status = main(["--check", *options, *command, *extra])
        self.assertEqual(status, expected, errors.getvalue())
        self.assertEqual(bool(errors.getvalue()), expected != 0)
        return errors.getvalue()

    def test_shadow_and_sibling(self):
        self.service["volumes"].append({"type": "tmpfs", "target": "/data/db2"})
        self.preview(0, "--root", "db=/data/db")
        self.service["volumes"][1]["target"] = "/data/db/deep/log"
        self.assertIn("/data/db/deep/log", self.preview(78))

    def test_unrelated_bind_does_not_make_the_root_uncertain(self):
        self.service["volumes"].append({"type": "bind", "source": "/host", "target": "/data/db2"})
        self.preview(0, "--root", "db=/data/db")

    def test_live_subpath(self):
        self.old["HostConfig"]["Mounts"] = [{"Target": "/data", "VolumeOptions": {"Subpath": "blue"}}]
        self.assertIn("blue", self.preview(78))
        self.assertIn("blue/db", self.preview(78, "--root", "db=/data/db"))
        self.service["volumes"][0].update(target="/data/db", volume={"subpath": "blue/db"})
        self.preview(0, "--root", "db=/data/db")

    def test_changed_offsets(self):
        self.service["volumes"][0]["volume"] = {"subpath": "blue"}
        self.assertIn("blue", self.preview(78))
        self.assertIn("blue/db", self.preview(78, "--root", "db=/data/db"))
        self.service["volumes"][0]["volume"] = {"nocopy": True}
        self.preview(0)

    def test_identity_and_repair(self):
        self.config["volumes"]["store"]["name"] = "night-mounts-other"
        message = self.preview(78)
        self.assertIn('external: true\n    name: "night-mounts-disk"', message)
        self.assertEqual(message.count("external: true"), 1)

    def test_anonymous(self):
        del self.service["volumes"][0]["source"]
        self.preview(0)
        self.assertIn("anonymous", self.preview(78, extra=["--renew-anon-volumes"]))
        self.assertEqual(self.run_command("--after-down")[0], 78)
        self.config["name"] = "night-mounts-moved"
        self.preview(78, "--from", "db=night-mounts-test-db-1")

    def test_image_inheritance(self):
        self.service["volumes"] = []
        self.image["Config"]["Volumes"] = {"/data": {}}
        self.preview(0)
        self.preview(78, extra=["-V"])

    def test_image_root(self):
        self.image["Config"].update(Env=["PGDATA=/other/db"], Volumes={"/other": {}})
        self.assertIn("migration", self.preview(78))
        self.service["environment"] = {"PGDATA": "/data/db"}
        self.assertIn("now declares", self.preview(78))
        self.preview(0, "--root", "db=/data/db")

    def run_command(self, *options, status=37):
        errors = io.StringIO()
        with patch.dict(main.__globals__, docker=self.engine), redirect_stderr(errors), \
                patch("os.execvp", side_effect=SystemExit(status)) as execute:
            try:
                code = main([*options, *command])
            except SystemExit as exit:
                code = exit.code
        return code, execute, errors.getvalue()

    def test_executes_only_on_success_or_override(self):
        code, execute, message = self.run_command()
        self.assertEqual((code, message), (37, ""))
        execute.assert_called_once_with("docker", command)

        self.config["volumes"]["store"]["name"] = "other"
        code, execute, message = self.run_command()
        self.assertEqual(code, 78)
        execute.assert_not_called()
        self.assertIn("other", message)

        code, execute, message = self.run_command("--override")
        self.assertEqual(code, 37)
        execute.assert_called_once_with("docker", command)
        self.assertIn("other", message)

    def test_all_mounts_without_pgdata(self):
        self.old["Config"]["Env"] = []
        self.image["Config"]["Env"] = []
        self.preview(0)
        self.old["Mounts"].append(dict(Type="volume", Driver="local", Name="night-mounts-disk",
                                       Destination="/pictures"))
        self.assertIn("/pictures", self.preview(78))
        self.preview(0, "--root", "db=/data")

    def test_non_pg_image_move_even_if_old_directory_stays_mounted(self):
        self.old["Config"].update(Env=[], Volumes={"/data": {}})
        self.image["Config"].update(Env=[], Volumes={"/srv": {}})
        message = self.preview(78)
        for fragment in ["/data", "/srv", "night-mounts-disk"]:
            self.assertIn(fragment, message)

    def bind(self, path):
        self.service["volumes"] = [{"type": "bind", "target": "/data", "source": path, "bind": {}}]
        self.old["Mounts"] = [{"Type": "bind", "Destination": "/data", "Source": path}]

    def test_same_path_evidence(self):
        self.bind("/sample")
        first = os.stat_result((0, 55, 11, 0, 0, 0, 0, 0, 0, 0))
        other = os.stat_result((0, 57, 11, 0, 0, 0, 0, 0, 0, 0))
        for live, expected in [(first, 0), (other, 78), (PermissionError(), 0), (FileNotFoundError(), 78)]:
            with patch.dict(main.__globals__, stat=Mock(side_effect=[first, live])):
                self.preview(expected)

    def test_remote_host(self):
        self.bind("/sample")
        with patch.dict(os.environ, DOCKER_HOST="ssh://other", DOCKER_CONTEXT=""):
            self.assertIn("Docker host", self.preview(78))

    def test_missing_bind(self):
        with tempfile.TemporaryDirectory() as path:
            self.bind(path)
            self.service["volumes"][0]["source"] = path + "/different"
            message = self.preview(78)
            self.assertIn("Docker will make an empty folder there", message)
            self.assertIn(path + "/different", message)
            self.assertIn("host " + path, message)

            self.service["volumes"][0]["bind"]["create_host_path"] = False
            self.assertNotIn("make an empty folder", self.preview(78))

    def test_same_missing_bind(self):
        self.bind("/made-up-keepmounts-path")
        with patch.dict(main.__globals__, stat=Mock(side_effect=FileNotFoundError())):
            self.assertIn("is missing", self.preview(78))

    def test_image_declaration_missing_from_live_mounts(self):
        self.old["Config"]["Volumes"] = {"/missing": {}}
        self.assertIn("/missing", self.preview(78))

    def test_pgdata_disappears(self):
        self.image["Config"]["Env"] = []
        self.assertIn("PGDATA", self.preview(78))

    def test_plain_stateless_service(self):
        self.old["Mounts"] = []
        self.old["Config"]["Env"] = []
        self.image["Config"]["Env"] = []
        self.service["volumes"] = []
        self.preview(0)

    def test_relocated_old_storage(self):
        self.service["volumes"][0]["target"] = "/elsewhere"
        self.assertIn("visible at /elsewhere", self.preview(78))

    def test_external_driver(self):
        self.config["volumes"]["store"]["external"] = True
        self.preview(0)
        self.volume["Options"] = {"type": "nfs"}
        self.preview(78)

    def test_missing_predecessor_metadata(self):
        del self.old["Mounts"]
        self.preview(78)

    def test_latest_is_not_a_stable_preview(self):
        self.service["image"] = "sample:latest"
        self.preview(78)
        self.service["pull_policy"] = "never"
        self.preview(0)

    def test_wrong_replica(self):
        self.old["Config"]["Labels"]["com.docker.compose.container-number"] = "2"
        self.preview(78)

    def test_unrelated_parent_is_not_a_repair(self):
        self.service["volumes"] = [{"type": "tmpfs", "target": "/data/db"}]
        self.assertNotIn("Remove the extra mount", self.preview(78))

    def test_singleton_repair_key(self):
        self.config["volumes"]["recovered"] = {"name": "taken"}
        self.service["volumes"] = []
        self.assertIn("recovered2", self.preview(78))

    def test_malformed_engine_rows(self):
        self.old["HostConfig"]["Mounts"] = [{"Target": "/data", "Type": "bind"}]
        self.preview(78)

    def test_implicit_mount(self):
        self.preview(78, "--root", "db=/etc")

    def test_bad_inputs(self):
        with self.assertRaises(Unknown):
            read_json('{"x":{"source":"a","source":"b"}}')
        with self.assertRaises(Unknown):
            main(["docker", "compose", "down"])
        with self.assertRaises(Unknown):
            main([*command, "--build"])
        with self.assertRaises(Unknown):
            planned_rows({}, {"volumes_from": ["other"]}, {}, [])
        with self.assertRaises(Unknown):
            live_rows({"HostConfig": {}, "Mounts": [{"Destination": "/a/..", "Type": "tmpfs"}]})


if __name__ == "__main__":
    unittest.main()
