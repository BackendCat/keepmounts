import io
import json
import runpy
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from storage import Unknown, live_rows, planned_rows, read_json

tool = runpy.run_path(str(Path(__file__).resolve().parents[1] / "mounttrace"))
main = tool["main"]
command = ["docker", "compose", "up", "-d"]


class Preview(unittest.TestCase):
    def setUp(self):
        self.service = {"image": "sample:v1", "volumes": [
            {"type": "volume", "target": "/data", "source": "store"}]}
        self.config = {"name": "night-mounts-test", "services": {"db": self.service},
                       "volumes": {"store": {"name": "night-mounts-disk"}}}
        self.image = {"Config": {"Env": ["PGDATA=/data/db"], "Volumes": {}}}
        self.old = {"Name": "/night-mounts-test-db-1", "State": {"Running": True},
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
        self.assertEqual(args[1:3], ("inspect", "--"))
        item = {"image": self.image, "volume": self.volume, "container": self.old}[args[0]]
        return json.dumps([item])

    def preview(self, expected, *options, extra=()):
        stdout = io.StringIO()
        with patch.dict(main.__globals__, docker=self.engine), redirect_stdout(stdout):
            status = main([*options, *command, *extra])
        self.assertEqual(status, expected, stdout.getvalue())
        self.assertEqual(len(stdout.getvalue().splitlines()), 1)
        return stdout.getvalue()

    def test_shadow_and_sibling(self):
        self.service["volumes"].append({"type": "tmpfs", "target": "/data/db2"})
        self.preview(0)
        self.service["volumes"][1]["target"] = "/data/db/deep/log"
        self.assertIn("/data/db/deep/log", self.preview(1))

    def test_unrelated_bind_does_not_make_the_root_uncertain(self):
        self.service["volumes"].append({"type": "bind", "source": "/host", "target": "/data/db2"})
        self.preview(0)

    def test_live_subpath(self):
        self.old["HostConfig"]["Mounts"] = [{"Target": "/data", "VolumeOptions": {"Subpath": "blue"}}]
        self.assertIn("blue/db", self.preview(1))
        self.service["volumes"][0].update(target="/data/db", volume={"subpath": "blue/db"})
        self.preview(0)

    def test_changed_offsets(self):
        self.service["volumes"][0]["volume"] = {"subpath": "blue"}
        self.assertIn("blue/db", self.preview(1))
        self.service["volumes"][0]["volume"] = {"nocopy": True}
        self.preview(0)

    def test_identity_and_repair(self):
        self.config["volumes"]["store"]["name"] = "night-mounts-other"
        self.assertIn('external: true, name: "night-mounts-disk"', self.preview(1))

    def test_anonymous(self):
        del self.service["volumes"][0]["source"]
        self.preview(0)
        self.assertIn("anonymous", self.preview(1, extra=["--renew-anon-volumes"]))
        self.preview(1, "--after-down")
        self.config["name"] = "night-mounts-moved"
        self.preview(1, "--from", "db=night-mounts-test-db-1")

    def test_image_inheritance(self):
        self.service["volumes"] = []
        self.image["Config"]["Volumes"] = {"/data": {}}
        self.preview(0)
        self.preview(1, extra=["-V"])

    def test_image_root(self):
        self.image["Config"].update(Env=["PGDATA=/other/db"], Volumes={"/other": {}})
        self.assertIn("migration", self.preview(1))
        self.service["environment"] = {"PGDATA": "/data/db"}
        self.preview(0)

    def test_uncertain_bind(self):
        self.service["volumes"] = [{"type": "bind", "target": "/data", "source": "/host"}]
        self.old["Mounts"] = [{"Type": "bind", "Destination": "/data", "Source": "/host"}]
        self.assertIn("host links", self.preview(2))

    def test_external_driver(self):
        self.config["volumes"]["store"]["external"] = True
        self.preview(0)
        self.volume["Options"] = {"type": "nfs"}
        self.preview(2)

    def test_missing_predecessor_metadata(self):
        del self.old["Mounts"]
        self.preview(2)

    def test_latest_is_not_a_stable_preview(self):
        self.service["image"] = "sample:latest"
        self.preview(2)
        self.service["pull_policy"] = "never"
        self.preview(0)

    def test_wrong_replica(self):
        self.old["Config"]["Labels"]["com.docker.compose.container-number"] = "2"
        self.preview(2)

    def test_unrelated_parent_is_not_a_repair(self):
        self.service["volumes"] = [{"type": "tmpfs", "target": "/data/db"}]
        self.assertNotIn("remove the overlay", self.preview(1))

    def test_singleton_repair_key(self):
        self.config["volumes"]["recovered"] = {"name": "taken"}
        self.service["volumes"] = []
        self.assertIn("recovered2", self.preview(1))

    def test_malformed_engine_rows(self):
        self.old["HostConfig"]["Mounts"] = [{"Target": "/data", "Type": "bind"}]
        self.preview(2)

    def test_implicit_mount(self):
        self.preview(2, "--root", "db=/etc")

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
