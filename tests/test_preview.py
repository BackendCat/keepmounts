import io
import os
import tempfile
import json
import re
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
        # No test may start the real Docker, also not with a fault in the program.
        started = patch("os.execvp", side_effect=AssertionError("started"))
        started.start()
        self.addCleanup(started.stop)
        self.service = {"image": "sample:v1", "volumes": [
            {"type": "volume", "target": "/data", "source": "store"}]}
        self.config = {"name": "night-mounts-test", "services": {"db": self.service},
                       "volumes": {"store": {"name": "night-mounts-disk"}}}
        self.image = {"Config": {"Env": ["PGDATA=/data/db"], "Volumes": {}, "Cmd": ["postgres"]}}
        self.old = {"Name": "/night-mounts-test-db-1", "Id": "f00", "State": {"Running": True, "Pid": 123},
                    "Config": {"Env": ["PGDATA=/data/db"], "Image": "sample:v1", "Labels": {
                        "com.docker.compose.service": "db",
                        "com.docker.compose.project": "night-mounts-test"}},
                    "Mounts": [{"Type": "volume", "Destination": "/data",
                                "Name": "night-mounts-disk", "Driver": "local"}],
                    "HostConfig": {}}
        self.version = b"5.8.0"
        self.others = []
        self.volumes = []

    def engine(self, *words):
        if words[-2:] == ("version", "--short"):
            return self.version
        if "--services" in words:
            return "\n".join(self.config["services"]).encode()
        if "config" in words:
            return json.dumps(self.config).encode()
        kind, action = words[1:3]
        if kind == "context":
            return b"unix:///var/run/docker.sock"
        known = {c["Name"][1:]: c for c in [*self.others, *([self.old] if self.old else [])]}
        if action == "ls":
            wanted = [w.removeprefix("label=").split("=", 1) for w in words if w.startswith("label=")]
            if kind == "volume":
                names = [n for n, labels in self.volumes if "name=^" + re.escape(n) + "$" in words
                         or wanted and all(labels.get(k) == v for k, v in wanted)]
                return "\n".join(names).encode()
            return "\n".join(name for name, c in known.items() if all(
                {"com.docker.compose.oneoff": "False", **c["Config"]["Labels"]}.get(k) == v
                for k, v in wanted)).encode()
        self.assertEqual((words[0], action, words[3]), ("docker", "inspect", "--"))
        if kind == "image":
            if not self.image:
                raise Unknown("no such image")
            return json.dumps([self.image]).encode()
        return json.dumps([known[name] for name in words[4:]]).encode()

    def preview(self, expected, *options, extra=(), note=False):
        errors = io.StringIO()
        with patch.dict(main.__globals__, run=self.engine), redirect_stderr(errors):
            status = main(["--check", *options, *command, *extra])
        self.assertEqual(status, expected, errors.getvalue())
        self.assertEqual(bool(errors.getvalue()), expected != 0 or note)
        return errors.getvalue()

    def test_rescue_protects_an_existing_copy(self):
        import subprocess
        self.bind("/missing-volume")
        with patch.dict(main.__globals__, stat=Mock(side_effect=FileNotFoundError())):
            warning = self.preview(78)
        line, = [s for s in warning.splitlines() if "docker exec" in s]
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder, "saved.tar")
            target.write_bytes(b"first copy")
            result = subprocess.run(["/bin/sh", "-c", "docker() { return 22; }\n" + line],
                                    cwd=folder, capture_output=True, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(target.read_bytes(), b"first copy")

    def test_image_adds_first_volume(self):
        self.old["Config"]["Env"] = self.image["Config"]["Env"] = []
        self.old["Mounts"] = self.service["volumes"] = []
        self.image["Config"]["Volumes"] = {"/data": {}}
        self.assertIn("/data", self.preview(78))

    def test_remove_orphans_alongside_current_service(self):
        import copy
        other = copy.deepcopy(self.old)
        other["Name"] = "/old-worker"
        other["Config"]["Labels"]["com.docker.compose.service"] = "worker"
        other["Mounts"][0]["Name"] = "a" * 64
        self.others = [other]
        self.preview(0)
        for image in ("sample:v1", "other:v1"):
            other["Config"]["Image"] = image
            self.assertIn("old-worker", self.preview(78, extra=["--remove-orphans"]))

    def test_override_cannot_bypass_bad_root(self):
        for old in (self.old, None):
            self.old = old
            with self.assertRaisesRegex(Unknown, "canonical path"):
                self.run_command("--override", "--root", "db=relative")

    def test_first_start_checks_root(self):
        self.old = None
        for root in ("relative", "/old,relative", "/one,/two,/three"):
            with self.assertRaises(Unknown):
                self.preview(78, "--root", "db=" + root)

    def test_many_volumes_of_an_image(self):
        self.old["Config"]["Env"] = self.image["Config"]["Env"] = []
        self.old["Mounts"], self.old["HostConfig"] = [], {"Tmpfs": {"/tmp": ""}}
        self.service.update(volumes=[], tmpfs=["/tmp"])
        self.image["Config"]["Volumes"] = {f"/v{i}": {} for i in range(254)}
        warnings = self.preview(78)
        self.assertIn("/v253", warnings)
        self.assertNotIn("too many mount targets", warnings)
        self.image["Config"]["Volumes"]["/v254"] = {}
        self.assertIn("too many mount targets", self.preview(78))

    def test_first_pgdata_under_anonymous_parent(self):
        self.old = None
        self.image["Config"].update(Volumes={"/pg": {}}, Env=["PGDATA=/pg/18/docker"])
        self.service["volumes"][0]["target"] = "/pg/data"
        text = self.preview(0, note=True)
        self.assertIn("PGDATA /pg/18/docker", text)
        self.assertIn("anonymous volume at /pg", text)
        self.assertIn("down", text)
        self.assertIn("New and empty:", text)
        self.service["environment"] = {"PGDATA": "/pg/data/db"}
        self.assertNotIn("PGDATA", self.preview(0, note=True))
        self.service["environment"] = {"PGDATA": "/pg/data2"}
        self.assertIn("anonymous volume", self.preview(0, note=True))

    def test_first_pgdata_in_layer_or_memory(self):
        self.old = None
        self.volumes = [("night-mounts-disk", {})]
        self.service["environment"] = {"PGDATA": "/tmp/db"}
        self.assertIn("container filesystem", self.preview(0, note=True))
        self.service["tmpfs"] = ["/tmp"]
        self.assertIn("tmpfs", self.preview(0, note=True))
        self.preview(0, "--root", "db=/data")

    def test_first_pgdata_inside_bind_or_shadow(self):
        self.old = None
        self.service["volumes"] = [{"type": "bind", "target": "/data", "source": "/"}]
        self.preview(0)
        self.image["Config"]["Volumes"] = {"/data/db": {}}
        self.assertIn("anonymous volume at /data/db", self.preview(0, note=True))
        self.image["Config"]["Env"] = []
        self.preview(0)

    def test_first_pgdata_only_where_postgres_starts(self):
        self.old = None
        self.service["volumes"] = []
        for command, entrypoint, noted in [
                (None, None, True), (["postgres", "-c", "fsync=off"], None, True), (["-c", "fsync=off"], None, True),
                (["/usr/lib/postgresql/17/bin/postgres"], None, True),
                (["pg_dump", "-h", "db", "-U", "postgres"], None, False), (None, ["/bin/sh", "-c", "psql"], False)]:
            self.service.update(command=command, entrypoint=entrypoint)
            self.assertEqual("PGDATA" in self.preview(0, note=noted), noted, command)
        self.service.update(command=None, entrypoint=None)
        self.image["Config"]["Cmd"] = ["/init.sh"]
        self.preview(0)

    def test_first_pgdata_needs_a_local_image(self):
        self.old = None
        self.service["volumes"] = []
        self.image = None
        self.preview(0)
        self.image = {"Config": {"Env": ["PGDATA=/db"], "Cmd": ["postgres"]}}
        self.preview(0, extra=["--pull", "always"])
        code, execute, text = self.run_command()
        self.assertIn("PGDATA /db", text)
        self.assertEqual(code, 37)
        execute.assert_called_once_with("docker", command)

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
        with patch.dict(main.__globals__, run=self.engine), redirect_stderr(errors), \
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

    def mac_refusal(self, *args):
        for mode in ([], ["--check"], ["--override"]):
            with self.subTest(mode=mode), patch("sys.platform", "darwin"), \
                    patch.dict(main.__globals__, run=self.engine, read_json=json.loads,
                               local_image=Mock(side_effect=AssertionError("inspected image")),
                               stat=Mock(side_effect=AssertionError("checked host path"))):
                with self.assertRaisesRegex(Unknown, "Linux Docker host") as error:
                    main([*mode, *command, *args])
                self.assertIsInstance(error.exception, tool["DesktopBind"])

    def test_mac_bind_issues(self):
        self.bind("/vm")
        rows = live_rows(self.old)
        with patch("sys.platform", "darwin"), self.assertRaises(tool["DesktopBind"]):
            list(tool["bind_issues"](self.old, [], rows))

    def test_mac_first_bind(self):
        self.bind("/vm")
        self.old = None
        self.mac_refusal()

    def test_mac_project_files(self):
        for key in ("configs", "secrets"):
            self.service[key] = [{"source": "settings"}]
            self.config[key] = {"settings": {"file": "/vm/settings"}}
            with self.subTest(key=key):
                self.mac_refusal()
            del self.service[key]

    def test_mac_removed_bind_on_second_replica(self):
        import copy
        other = copy.deepcopy(self.old)
        other["Name"] = "/night-mounts-test-db-2"
        other["Mounts"] = [{"Type": "bind", "Destination": "/data", "Source": "/vm"}]
        self.others = [self.old]
        self.old = other
        self.mac_refusal()

    def test_mac_orphan_bind(self):
        import copy
        other = copy.deepcopy(self.old)
        other["Name"] = "/night-mounts-test-unused-1"
        other["Config"]["Labels"]["com.docker.compose.service"] = "unused"
        other["Mounts"] = [{"Type": "bind", "Destination": "/data", "Source": "/vm"}]
        self.others = [other]
        self.mac_refusal("--remove-orphans")

    def test_mac_named_volume(self):
        with patch("sys.platform", "darwin"):
            self.preview(0)

    def test_same_path_evidence(self):
        self.bind("/sample")
        first = os.stat_result((0o40755, 55, 11, 0, 0, 0, 0, 0, 0, 0))
        other = os.stat_result((0o40755, 57, 11, 0, 0, 0, 0, 0, 0, 0))
        for live, expected in [(first, 0), (other, 78), (PermissionError(), 0)]:
            with patch.dict(main.__globals__, live_root=lambda _: "/proc/123/root",
                            stat=Mock(side_effect=[first, live])):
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

    def test_the_name_is_enough_for_a_volume_with_a_driver(self):
        self.config["volumes"]["store"].update(driver="nfs", driver_opts={"share": "nas:/disk"})
        self.old["Mounts"][0]["Driver"] = "nfs"
        self.preview(0)
        self.config["volumes"]["store"]["name"] = "night-mounts-other"
        self.preview(78)

    def test_missing_predecessor_metadata(self):
        del self.old["Mounts"]
        self.preview(78)

    def test_only_a_pull_after_the_check_is_refused(self):
        self.service["image"] = "sample:latest"
        self.preview(0)
        for policy in ("always", "daily", "every_12h", "refresh"):
            self.service["pull_policy"] = policy
            self.assertIn("docker compose pull first", self.preview(78))
            self.preview(0, extra=["--pull", "never"])
        self.service["pull_policy"] = "build"
        self.assertIn("docker compose build first", self.preview(78))
        self.preview(0, extra=["--no-build"])
        del self.service["pull_policy"]
        self.assertIn("docker compose pull first", self.preview(78, extra=["--pull=always"]))

    def test_missing_image(self):
        self.image = None
        self.assertIn("docker compose pull first", self.preview(78))
        self.service["build"] = {"context": "."}
        self.assertIn("docker compose build first", self.preview(78))

    def test_other_platform(self):
        self.image.update(Os="linux", Architecture="amd64")
        self.service["platform"] = "linux/amd64"
        self.preview(0)
        self.service["platform"] = "linux/arm64/v8"
        self.assertIn("another platform", self.preview(78))

    def replica(self, number, volume):
        other = json.loads(json.dumps(self.old))
        other["Name"] = f"/night-mounts-test-db-{number}"
        other["Mounts"][0]["Name"] = volume
        self.others.append(other)

    def test_every_replica_is_compared(self):
        self.service["scale"] = 2
        self.replica(2, "night-mounts-disk")
        self.preview(0)
        self.old["Mounts"][0]["Name"] = "night-mounts-stray"
        self.assertIn("night-mounts-stray", self.preview(78))

    def test_fewer_replicas(self):
        self.service["volumes"] = [{"type": "volume", "target": "/data"}]
        self.replica(2, "night-mounts-second")
        self.preview(0, extra=["--scale", "db=2"])
        self.assertIn("2 containers become 1", self.preview(78))
        self.assertIn("2 containers become 0", self.preview(78, extra=["--scale=db=0"]))

    def test_versions(self):
        for version in (b"2.17.3", b"v2.40.3-desktop.1", b"2.39.1+ds1-0ubuntu1", b"5.9.0", b"6.0.0"):
            self.version = version
            self.preview(0)
        for version in (b"1.29.2", b"2.16.0", b"dev"):
            self.version = version
            with self.assertRaises(Unknown):
                self.preview(78)

    def test_project_file_cannot_hide_a_live_volume(self):
        self.old["Config"]["Env"] = self.image["Config"]["Env"] = []
        self.image["Config"]["Cmd"] = ["sample"]
        self.service.update(volumes=[], configs=[{"source": "settings", "target": "/data"}])
        self.config.update(configs={"settings": {"file": "/example/settings"}}, volumes={})
        warning = self.preview(78)
        self.assertIn("night-mounts-disk", warning)
        self.assertIn("project file", warning)

    def test_secret_inside_live_volume(self):
        self.service["secrets"] = [{"source": "word", "target": "/data/password"}]
        warning = self.preview(78)
        self.assertIn("/data/password", warning)
        self.assertIn("project file", warning)
        self.preview(0, "--root", "db=/data/db")

    def test_config_above_live_volume(self):
        self.old["Mounts"][0]["Destination"] = "/data/db"
        self.service["volumes"][0]["target"] = "/data/db"
        self.service["configs"] = [{"source": "settings", "target": "/data"}]
        self.assertIn("blocking a mount", self.preview(78))

    def test_config_blocks_new_child_mount(self):
        with tempfile.TemporaryDirectory() as folder:
            self.bind(folder)
            self.service["volumes"].append({"type": "volume", "target": "/data/x/y"})
            self.service["configs"] = [{"source": "settings", "target": "/data/x"}]
            self.assertIn("blocking a mount", self.preview(78))

            self.old["Mounts"].append({"Type": "bind", "Destination": "/data/x", "Source": "/made/up"})
            self.assertIn("blocking a mount", self.preview(78))

    def test_project_file_at_a_moved_volume(self):
        self.old["Mounts"][0]["Destination"] = "/data/db"
        self.service["volumes"][0]["target"] = "/new"
        self.service["configs"] = [{"source": "settings", "target": "/data"}]
        self.preview(0, "--root", "db=/data/db,/new")
        self.service["configs"][0]["target"] = "/new/key"
        self.assertIn("project file", self.preview(78, "--root", "db=/data/db,/new"))

        self.old["Mounts"].append({"Type": "bind", "Destination": "/new/key", "Source": "/made/up"})
        self.assertIn("project file", self.preview(78, "--root", "db=/data/db,/new"))

    def test_secret_replaces_anonymous_volume(self):
        self.old["Mounts"][0]["Name"] = "a" * 64
        self.old["Config"]["Volumes"] = self.image["Config"]["Volumes"] = {"/data": {}}
        self.service.update(volumes=[], secrets=[{"source": "word", "target": "/data"}])
        warning = self.preview(78)
        self.assertIn("a" * 64, warning)
        self.assertIn("project file", warning)

    def test_secret_hides_nothing_and_is_no_data(self):
        self.old["Mounts"].append({"Type": "bind", "Destination": "/run/secrets/gone", "Source": "/made/up"})
        self.old["Mounts"].append({"Type": "bind", "Destination": "/data/app.conf", "Source": "/made/up2"})
        self.service.update(secrets=[{"source": "word"}], configs=[{"source": "conf", "target": "/data/app.conf"}])
        self.preview(0)
        del self.service["configs"]
        self.assertIn("/data/app.conf", self.preview(78))

    def test_inline_config_and_secret_are_no_mounts(self):
        for key in ("configs", "secrets"):
            for definition in ({"content": "a=1"}, {"environment": "WORD"}, {"external": True}):
                with self.subTest(key=key, definition=definition):
                    self.service.pop("configs", None)
                    self.service.pop("secrets", None)
                    self.service[key] = [{"source": "word", "target": "/data/app.ini"}]
                    self.config[key] = {"word": definition}
                    self.preview(0)

    def test_config_from_a_file_still_hides_data(self):
        self.service["configs"] = [{"source": "settings", "target": "/data/app.ini"}]
        self.config["configs"] = {"settings": {"file": "/example/app.ini"}}
        self.assertIn("project file", self.preview(78))

    def test_file_config_becomes_inline(self):
        with tempfile.TemporaryDirectory() as folder:
            self.old["Mounts"].append({"Type": "bind", "Destination": "/data/app.ini", "Source": folder})
            self.service["configs"] = [{"source": "settings", "target": "/data/app.ini"}]
            self.config["configs"] = {"settings": {"content": "a=1"}}
            self.preview(0)
            # The service's own bind at the same path is still compared.
            self.service["volumes"].append({"type": "bind", "target": "/data/app.ini", "source": folder})
            self.preview(0)
            self.service["volumes"][-1]["source"] = "/"
            self.assertIn(folder, self.preview(78))

    def test_edited_file_is_no_other_folder(self):
        self.bind("/sample")
        file, edited = (os.stat_result((0o100644, inode, 11, 0, 0, 0, 0, 0, 0, 0)) for inode in (55, 57))
        with patch.dict(main.__globals__, live_root=lambda _: "/proc/123/root", stat=Mock(side_effect=[file, edited])):
            self.preview(0)

    def test_folder_that_only_root_may_enter(self):
        self.bind("/sample")
        with patch.dict(main.__globals__, stat=Mock(side_effect=PermissionError())):
            self.preview(0)

    def test_disk_that_does_not_answer(self):
        self.bind("/sample")
        with patch.dict(main.__globals__, stat=Mock(side_effect=OSError(116, "Stale file handle"))):
            self.assertIn("Stale file handle", self.preview(78))

    def test_container_on_another_machine(self):
        # The test itself is no container, so its own process id stands for one that means something else here.
        self.old["State"]["Pid"] = os.getpid()
        self.assertIsNone(tool["live_root"](self.old))

    def test_other_project_with_the_same_service_name(self):
        """Many projects have a service db. Only the same file, or a folder that is gone, tells of a rename."""
        labels = self.old["Config"]["Labels"]
        labels.update({"com.docker.compose.project": "other", "com.docker.compose.project.working_dir": "/",
                       "com.docker.compose.project.config_files": "/other/compose.yaml"})
        self.assertIn("first start", self.preview(0, note=True))
        # As Portainer has it: a folder that this host doesn't know.
        labels["com.docker.compose.project.working_dir"] = "/made-up-keepmounts-path/1"
        self.preview(0, note=True)
        labels["com.docker.compose.project.working_dir"] = "/made-up-keepmounts-path/Oth.er"
        self.assertIn("from the project other", self.preview(78))
        self.old["Config"]["Image"] = "registry:5000/another:v1"
        self.preview(0, note=True)

    def test_folder_rename_with_docker_hub_image(self):
        self.old["Config"]["Labels"].update({
            "com.docker.compose.project": "blog",
            "com.docker.compose.project.working_dir": "/made-up-keepmounts-path/blog"})
        self.old["Config"]["Image"] = "postgres:17"
        self.old["Mounts"][0]["Name"] = "blog_store"

        for image in ("docker.io/library/postgres:18", "library/postgres:18", "docker.io/postgres:18"):
            with self.subTest(image=image):
                self.service["image"] = image

                self.assertIn("blog_store", self.preview(78))

        self.service["image"] = "registry:5000/library/postgres:18"
        self.assertIn("first start", self.preview(0, note=True))

    def test_built_image_with_compatibility(self):
        del self.service["image"]
        self.service["build"] = {"context": "."}
        with patch.dict(os.environ, COMPOSE_COMPATIBILITY="true"):
            with patch.dict(main.__globals__, run=Mock(side_effect=self.engine)) as scope:
                self.assertEqual(main(["--check", *command]), 0)
                scope["run"].assert_any_call("docker", "image", "inspect", "--", "night-mounts-test_db")

    def test_renamed_folder_with_built_service(self):
        del self.service["image"]
        self.service["build"] = {"context": "."}
        self.old["State"] = {"Running": False, "Pid": 0}
        self.old["Mounts"][0]["Name"] = "blog_store"
        labels = self.old["Config"]["Labels"]
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp, "blog")
            home.mkdir()
            labels.update({"com.docker.compose.project": "blog",
                           "com.docker.compose.project.working_dir": str(home),
                           "com.docker.compose.project.config_files": str(home / "compose.yaml")})
            self.old["Config"]["Image"] = "blog-db"
            self.assertIn("first start", self.preview(0, note=True))
            home.rename(Path(tmp, "notes"))
            for image in ("blog-db", "blog_db:latest"):
                self.old["Config"]["Image"] = image
                warning = self.preview(78)
                self.assertIn("-p blog up -d", warning)
                self.assertIn("blog_store", warning)
                self.assertNotIn("first start", warning)
                self.assertNotIn("keep running", warning)
            self.image = None
            self.assertIn("-p blog up -d", self.preview(78))
            # Changed from image: to build: in the same step: the volume of the old project still tells.
            self.old["Config"]["Image"] = "elsewhere-db"
            self.assertIn("-p blog up -d", self.preview(78))
            self.old["Mounts"][0]["Name"] = "unrelated"
            self.preview(0, note=True)
            # A container that had no storage has nothing to lose.
            self.old["Config"]["Image"], mounts = "blog-db", self.old["Mounts"]
            self.old["Mounts"] = []
            self.preview(0, note=True)
            self.old["Mounts"] = mounts
            home.mkdir()
            self.preview(0, note=True)

    def test_moved_project_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            old, new = Path(tmp, "old"), Path(tmp, "new")
            (new / "data").mkdir(parents=True)
            self.bind(str(old / "data"))
            self.old["Config"]["Labels"]["com.docker.compose.project.working_dir"] = str(old)
            self.service["volumes"][0]["source"] = str(new / "data")
            words = ["docker", "compose", "--project-directory", str(new), "up"]

            def status():
                with patch.dict(main.__globals__, run=self.engine), redirect_stderr(io.StringIO()):
                    return main(["--check", *words])

            self.assertEqual(status(), 78, "an empty folder is not the one that moved")
            (new / "data" / "file").touch()
            self.assertEqual(status(), 0)
            (old / "data").mkdir(parents=True)
            self.assertEqual(status(), 78, "the old folder is still there")

    def test_declared_path_with_a_slash(self):
        self.service["volumes"] = []
        self.image["Config"]["Volumes"] = {"/data/": {}}
        self.assertIn("a new anonymous volume", self.preview(78))

    def test_unmade_by_compose(self):
        self.old["Config"]["Labels"] = {}
        self.assertIn("was not made by Compose", self.preview(78, "--from", "db=night-mounts-test-db-1"))

    def test_from_stopped(self):
        self.old["Config"]["Labels"] = {}
        self.old["State"] = {"Running": False, "Pid": 0}
        self.config["volumes"]["store"]["external"] = True
        args = ["--from", "db=night-mounts-test-db-1"]
        self.preview(0, *args)
        self.config["volumes"]["store"]["name"] = "other"
        self.assertIn("could start EMPTY", self.preview(78, *args))

    def test_from_also_checks_existing_service(self):
        self.others = [{**self.old, "Name": "/previous", "Id": "f01",
                        "Config": {**self.old["Config"], "Labels": {}},
                        "State": {"Running": False, "Pid": 0}}]
        self.old["Mounts"] = [{**self.old["Mounts"][0], "Name": "current-data"}]
        self.assertIn("current-data", self.preview(78, "--from", "db=previous"))

    def test_from_bind_is_not_a_compose_config(self):
        self.old["Config"].update(Labels={}, Env=[])
        self.old["State"] = {"Running": False, "Pid": 0}
        self.old["Mounts"] = [{"Type": "bind", "Destination": "/data", "Source": "/previous"}]
        self.image["Config"] = {}
        self.service.update(volumes=[], configs=[{"source": "settings", "target": "/data"}])
        self.assertIn("/previous", self.preview(78, "--from", "db=night-mounts-test-db-1"))

    def test_volume_with_another_name_after_down(self):
        self.old = None
        labels = {"com.docker.compose.project": "night-mounts-test", "com.docker.compose.volume": "store"}
        self.assertIn("New and empty: volume night-mounts-disk", self.preview(0, note=True))
        self.volumes = [("night-mounts-before", labels)]
        self.assertIn("night-mounts-before before", self.preview(78))
        self.volumes = [("night-mounts-disk", labels)]
        self.preview(0)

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
        for words in (["--build"], ["-y"], ["--yes"], ["--watch"], ["--check"], ["--pull"], ["-dV"], ["--wait=false"]):
            with self.assertRaises(Unknown):
                main([*command, *words])
        for words in (["docker", "compose", "-f", "-", "up"], ["docker", "compose", "-f-", "up"],
                      ["docker", "compose", "restart"], ["docker", "up"], ["podman", "compose", "up"], [],
                      ["sudo", *command]):
            with self.assertRaises(Unknown):
                main(words)
        with self.assertRaises(Unknown):
            planned_rows({}, {"volumes_from": ["other"]}, {}, [])
        with self.assertRaises(Unknown):
            live_rows({"HostConfig": {}, "Mounts": [{"Destination": "/a/..", "Type": "tmpfs"}]})


if __name__ == "__main__":
    unittest.main()
