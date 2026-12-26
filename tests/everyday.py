"""Ordinary updates against real Docker. Run in an empty directory, with night-mounts-live:v1 imported.

everyday.py TOOL [COMPOSE] uses docker compose, or the standalone program COMPOSE in its place."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

from judge import vacant

IMAGE = "night-mounts-live:v1"
KEY = "night-mounts-db"
ALL, NONE = "111111", "000000"
CASES = []


def case(function):
    CASES.append(function)
    return function


def docker(*words, required=True):
    call = subprocess.run(["docker", *words], capture_output=True, text=True, timeout=90)
    if required and call.returncode:
        raise RuntimeError((words, call.stderr))
    return call.stdout.strip()


class Project:
    def __init__(self, tool, compose, name):
        self.tool, self.compose = tool, compose
        self.name = "night-mounts-day-" + name
        self.names = [self.name]
        self.home = Path(name, self.name).resolve()
        self.home.mkdir(parents=True)
        self.volumes, self.tags = set(), []
        self.flags = []

    def write(self, *mounts, file="compose.yaml", volumes=None, services=None, top=None, **more):
        # Compose reads JSON as YAML.
        service = dict(image=IMAGE, network_mode="none", volumes=list(mounts), stop_grace_period="1s", **more)
        body = dict(services=services or {KEY: service}, volumes=volumes or {}, **(top or {}))
        Path(self.home, file).write_text(json.dumps(body))

    def folder(self, *names):
        """Made by us and not by Docker, so that the person who runs the tests can delete all of it."""
        for name in names:
            for probe in ("a/b", "c", "log", "ab"):
                Path(self.home, name, probe).mkdir(parents=True)

    def service(self, *mounts, **more):
        return dict(image=IMAGE, network_mode="none", volumes=list(mounts), stop_grace_period="1s", **more)

    def ids(self):
        found = [i for name in self.names
                 for i in docker("ps", "-aq", "--filter", "label=com.docker.compose.project=" + name).split()]
        # Volumes without a name carry no label of the project. Whoever forgets their names can't remove them.
        for one in found:
            for mount in json.loads(docker("inspect", one))[0]["Mounts"]:
                if mount["Type"] == "volume":
                    self.volumes.add(mount["Name"])
        return found

    def up(self, *words):
        subprocess.run([*self.compose, *self.flags, "up", "-d", *words], cwd=self.home, check=True,
                       capture_output=True, timeout=90)
        self.ids()

    def marker(self, action, key=KEY, number=1):
        return docker("exec", f"{self.names[-1]}-{key}-{number}", "/marker", action, "one")

    def expect(self, status, *words, say="", flags=None, options=(), verb="up", env=None):
        """The preview answers, and the real command starts or leaves all as it is."""
        words = [*(self.flags if flags is None else flags), verb, *(["-d"] if verb == "up" else []), *words]
        before = self.ids()
        for mode in [[]] if "--override" in options else [["--check"], []]:
            call = subprocess.run([self.tool, *mode, *options, *self.compose, *words], cwd=self.home,
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=120, env={**os.environ, **(env or {})})
            if mode or status or say:
                if call.returncode != status or say not in call.stderr or (not status and not say and call.stderr):
                    raise AssertionError(f"{call.returncode} {call.stdout}{call.stderr}".strip())
                if (mode or status) and self.ids() != before:
                    raise AssertionError("HARM: containers changed")
            elif call.returncode:
                raise AssertionError(f"up failed: {call.stderr}")
        return call.stderr

    def clean(self):
        for one in self.ids():
            docker("rm", "-fv", one)
        for name in self.names:
            for volume in docker("volume", "ls", "-q", "--filter", "label=com.docker.compose.project=" + name).split():
                self.volumes.add(volume)
        for volume in self.volumes:
            docker("volume", "rm", volume, required=False)
        for tag in self.tags:
            docker("image", "rm", tag)


@case
def first_start(p):
    p.write("data:/d", "./files:/media", volumes={"data": {}})
    p.expect(0, say="first start")
    p.marker("write")
    p.expect(0, "--force-recreate")
    assert p.marker("read") == ALL


@case
def new_service_beside_old(p):
    p.write("data:/d", volumes={"data": {}})
    p.up()
    p.write(services={KEY: p.service("data:/d"), KEY + "-2": p.service("more:/d")}, volumes={"data": {}, "more": {}})
    p.expect(0, say="more")


@case
def stopped(p):
    p.write("data:/d", "./files:/media", volumes={"data": {}})
    p.up()
    p.marker("write")
    docker("stop", f"{p.name}-{KEY}-1")
    p.expect(0, "--force-recreate")
    assert p.marker("read") == ALL


@case
def stopped_with_change(p):
    p.write("data:/d", volumes={"data": {}})
    p.up()
    docker("stop", f"{p.name}-{KEY}-1")
    p.write("other:/d", volumes={"other": {}})
    p.expect(78, say="could start EMPTY")


@case
def crashing(p):
    p.write("data:/d", volumes={"data": {}}, command=["crash"], restart="always")
    p.up()
    p.expect(0, "--force-recreate")


@case
def two_replicas(p):
    p.write("data:/d", "/anon", volumes={"data": {}}, scale=2)
    p.up()
    p.marker("write", number=2)
    p.expect(0, "--force-recreate")
    assert p.marker("read") == p.marker("read", number=2) == ALL
    p.write("data:/d", "/anon", volumes={"data": {}}, scale=3)
    p.expect(0)
    p.write("other:/d", "/anon", volumes={"other": {}}, scale=3)
    p.expect(78, say="could start EMPTY")


@case
def fewer_replicas(p):
    p.write("/d", scale=2)
    p.up()
    p.write("/d", scale=1)
    p.expect(78, say="2 containers become 1")
    p.write("data:/d", volumes={"data": {}}, scale=1)
    p.expect(0, options=["--override"], say="2 containers become 1")


@case
def one_service(p):
    both = {KEY: p.service("data:/d"), KEY + "-2": p.service("more:/d")}
    p.write(services=both, volumes={"data": {}, "more": {}})
    p.up()
    both[KEY + "-2"] = p.service("lost:/d")
    p.write(services=both, volumes={"data": {}, "lost": {}})
    p.expect(0, KEY)
    p.expect(0, "--no-deps", KEY)
    p.expect(78, say="lost")


@case
def profile(p):
    p.write("data:/d", volumes={"data": {}}, profiles=["night"])
    p.up(KEY)
    p.expect(0, flags=["--profile", "night"])
    p.expect(0, flags=["--profile=night"])
    p.expect(0, KEY)


@case
def several_files(p):
    p.write("data:/d", volumes={"data": {}})
    p.write("more:/more", file="more.yaml", volumes={"more": {}})
    p.flags = ["-f", "compose.yaml", "--file=more.yaml"]
    p.up()
    p.expect(0, "--force-recreate", flags=["-fcompose.yaml", "-f=more.yaml", "--ansi", "never"])
    p.expect(78, flags=["-f", "compose.yaml"], say="/more could start EMPTY")


@case
def env_file(p):
    p.write("data:/d", volumes={"data": {"name": "${WHERE}"}})
    names = [p.name + "_blue", p.name + "_green"]
    p.volumes.update(names)
    Path(p.home, ".env").write_text("WHERE=" + names[0])
    p.up()
    p.expect(0, "--force-recreate")
    Path(p.home, ".env").write_text("WHERE=" + names[1])
    p.expect(78, say=names[0])


@case
def include_and_extends(p):
    p.write("data:/d", file="part.yaml", volumes={"data": {}})
    p.write(file="base.yaml", services={"base": p.service("./files:/media")})
    Path(p.home, "compose.yaml").write_text(json.dumps(dict(include=["part.yaml"], services={
        KEY + "-2": {"extends": {"file": "base.yaml", "service": "base"}}})))
    p.up()
    p.expect(0, "--force-recreate")


@case
def only_up(p):
    p.write("data:/d", volumes={"data": {}})
    p.up()
    p.expect(78, KEY, verb="restart", say="only up is checked")
    p.expect(78, "--rm", KEY, verb="run", say="only up is checked")
    p.expect(78, "-v", verb="down", say="only up is checked")


@case
def folder_moved(p):
    p.folder("data", "../shared")
    p.write("./data:/d", "../shared:/media")
    p.up()
    p.marker("write")
    old = p.home.parent
    p.home = Path("moved-place", p.name).resolve()
    old.rename(p.home.parent)
    p.expect(0)
    assert p.marker("read") == ALL


@case
def folder_copied_without_data(p):
    p.folder("data")
    p.write("./data:/d")
    p.up()
    old = p.home
    p.home = Path("clone", p.name).resolve()
    (p.home / "data").mkdir(parents=True)
    shutil.copy(old / "compose.yaml", p.home)
    p.expect(78, say="could start EMPTY")
    old.parent.rename("no-longer-here")
    p.expect(78, say="could start EMPTY")


@case
def folder_renamed(p):
    p.write("data:/d", volumes={"data": {}})
    p.up()
    p.marker("write")
    name = p.name + "-2"
    p.names.append(name)
    p.home = p.home.rename(p.home.parent / name)
    p.expect(78, say=f"-p {p.name} up -d")
    p.names.pop()
    p.expect(0, flags=["-p", p.name])
    assert p.marker("read") == ALL


@case
def project_renamed(p):
    p.write("data:/d", volumes={"data": {}})
    p.up()
    p.names.append(p.name + "-2")
    p.expect(78, flags=["-p", p.names[1]], say=f"-p {p.name} up -d")
    p.expect(0, flags=["-p", p.names[1]], options=["--override"], say="project")


@case
def service_renamed(p):
    p.write("data:/d", volumes={"data": {}})
    p.up()
    p.marker("write")
    p.write(services={KEY + "-2": p.service("data:/d")}, volumes={"data": {}})
    p.expect(78, say="not in the Compose file any more")
    p.expect(0, "--remove-orphans")
    assert p.marker("read", key=KEY + "-2") == ALL


@case
def orphan(p):
    p.write(services={KEY: p.service("data:/d"), KEY + "-2": p.service()}, volumes={"data": {}})
    p.up()
    p.write("data:/d", volumes={"data": {}})
    p.expect(0)
    p.expect(0, "--remove-orphans", "--quiet-pull", "-t", "3", "--wait", "--wait-timeout=60")


@case
def secrets_and_configs(p):
    Path(p.home, "word").write_text("made up")
    Path(p.home, "word2").write_text("made up")

    def write(file):
        p.write("data:/d", volumes={"data": {}}, secrets=["word"], configs=[dict(source="conf", target="/d/app.conf")],
                top=dict(secrets={"word": {"file": file}}, configs={"conf": {"file": file}}))
    write("word")
    p.up()
    p.expect(0, "--force-recreate")
    write("word2")
    p.expect(0)


@case
def memory_below_volume(p):
    p.write("data:/d", dict(type="tmpfs", target="/d/a"), volumes={"data": {}}, tmpfs=["/run/lock:size=1m"])
    p.up()
    p.expect(0, "--force-recreate")


@case
def built_image(p):
    tag = f"{p.name}-{KEY}"
    docker("tag", IMAGE, tag)
    p.tags.append(tag)
    body = p.service("data:/d")
    del body["image"]
    p.write(services={KEY: {**body, "build": "."}}, volumes={"data": {}})
    p.up("--no-build")
    p.expect(0, "--force-recreate")
    p.expect(78, "--build", say="docker compose build first")
    p.marker("write")
    name = p.name + "-2"
    p.names.append(name)
    p.home = p.home.rename(p.home.parent / name)
    p.expect(78, "--no-build", say=f"-p {p.name} up -d")
    docker("tag", IMAGE, f"{name}-{KEY}")
    p.tags.append(f"{name}-{KEY}")
    p.expect(78, "--no-build", say="could start EMPTY")
    p.names.pop()
    p.expect(0, "--no-build", flags=["-p", p.name])
    assert p.marker("read") == ALL


@case
def from_stopped(p):
    name, volume = p.name + "-old", p.name + "-store"
    vacant("container", name)
    vacant("volume", volume)
    docker("volume", "create", volume)
    p.volumes.add(volume)
    docker("run", "-d", "--name", name, "--network", "none", "-v", volume + ":/d", IMAGE)
    try:
        docker("exec", name, "/marker", "write", "one")
        use = ["--from", f"{KEY}={name}"]
        data = {"data": {"external": True, "name": volume}}
        p.write("data:/d", volumes=data)
        p.expect(78, options=use, say="Stop it before")
        docker("stop", name)
        p.write("other:/d", volumes={"other": {}})
        p.expect(78, options=use, say="could start EMPTY")
        p.write("data:/d", volumes=data)
        p.expect(0, options=use)
        assert p.marker("read") == ALL
    finally:
        docker("rm", "-fv", name)


@case
def latest_after_pull(p):
    docker("tag", IMAGE, p.name + ":latest")
    p.tags.append(p.name + ":latest")
    p.write(services={KEY: {**p.service("data:/d"), "image": p.name}}, volumes={"data": {}})
    p.up()
    p.expect(0, "--force-recreate")
    p.expect(0, "--pull", "never")
    p.expect(0, "--pull", "missing")
    p.expect(78, "--pull", "always", say="docker compose pull first")
    p.write(services={KEY: {**p.service("data:/d"), "image": p.name, "pull_policy": "always"}}, volumes={"data": {}})
    p.expect(78, say="docker compose pull first")
    p.expect(0, "--pull=never")
    p.write(services={KEY: {**p.service("data:/d"), "image": p.name + ":missing"}}, volumes={"data": {}})
    p.expect(78, say="docker compose pull first")


@case
def volume_options(p):
    p.folder("disk", "disk2")

    def write(folder, **name):
        device = dict(type="none", o="bind", device=str(p.home / folder))
        p.write("data:/d", volumes={"data": dict(driver_opts=device, **name)})
    write("disk")
    p.up()
    p.marker("write")
    p.expect(0, "--force-recreate")
    write("disk2")
    p.expect(78, "-y", say="delete a volume")
    p.expect(0)
    assert p.marker("read") == ALL
    write("disk2", name=p.name + "_other")
    p.expect(78, say="could start EMPTY")


@case
def new_folder(p):
    p.write("data:/d", volumes={"data": {}})
    p.up()
    p.write("data:/d", "./backups:/backups", volumes={"data": {}})
    p.expect(0)


@case
def folder_missing(p):
    p.folder("data")
    p.write("./data:/d")
    p.up()
    Path(p.home, "data").rename(p.home / "data2")
    p.expect(78, say="is missing. Docker will make an empty folder there")
    assert not Path(p.home, "data").exists()


@case
def folder_replaced(p):
    """The user of the container is ours, so that keepmounts may look into it, as root may into every one."""
    p.folder("data", "disk1", "disk2")
    Path(p.home, "link").symlink_to("disk1")
    Path(p.home, "conf").write_text("one")
    p.write("./data:/d", "./link:/media", "./conf:/etc/conf", user=f"{os.getuid()}:{os.getgid()}")
    p.up()
    p.expect(0)
    # An editor writes a new file and gives it the old name.
    Path(p.home, "new").write_text("two")
    Path(p.home, "new").rename(p.home / "conf")
    p.expect(0)
    Path(p.home, "link").unlink()
    Path(p.home, "link").symlink_to("disk2")
    p.expect(78, say="link is another folder now")
    p.expect(0, "--force-recreate", options=["--override"], say="link")
    Path(p.home, "data").rename(p.home / "data2")
    p.folder("data")
    p.expect(78, say="data is another folder now")


@case
def link_replaced_unseen(p):
    """What the guide says: without the right to look into a container, another folder at the same path passes."""
    p.folder("disk1", "disk2")
    Path(p.home, "link").symlink_to("disk1")
    p.write("./link:/media")
    p.up()
    Path(p.home, "link").unlink()
    Path(p.home, "link").symlink_to("disk2")
    p.expect(78 if os.getuid() == 0 else 0)


@case
def memory_in_place_of_volume(p):
    p.write("data:/d", volumes={"data": {}})
    p.up()
    p.marker("write")
    # Compose keeps the volume here, though the file asks for memory.
    p.write(dict(type="tmpfs", target="/d"))
    p.expect(0)
    assert p.marker("read") == ALL
    p.write(tmpfs=["/d"])
    p.expect(78, say="a new tmpfs")


@case
def slash_after_declared_path(p):
    """Compose doesn't find the earlier volume if the image says VOLUME /d/, so each update starts with a new one."""
    tag = p.name + ":v1"
    docker("container", "create", "--name", p.name + "-image", "--network", "none", IMAGE)
    try:
        docker("container", "commit", "-c", "VOLUME /d/", p.name + "-image", tag)
    finally:
        docker("rm", "-fv", p.name + "-image")
    p.tags.append(tag)
    p.write(services={KEY: {**p.service(), "image": tag}})
    p.up()
    p.marker("write")
    p.expect(78, say="a new anonymous volume")
    p.expect(0, "--force-recreate", options=["--override"], say="EMPTY")
    assert p.marker("read") == NONE


@case
def after_down(p):
    p.write("data:/d", volumes={"data": {}})
    p.up()
    p.marker("write")
    docker("rm", "-fv", *p.ids())
    p.write("data:/d", volumes={"data": {"name": p.name + "_other"}})
    p.expect(78, say=p.name + "_data before")
    p.write("data:/d", volumes={"data": {}})
    p.expect(0)
    assert p.marker("read") == ALL


@case
def anonymous(p):
    p.write("/d")
    p.up()
    p.marker("write")
    p.expect(0, "--force-recreate")
    assert p.marker("read") == ALL
    p.expect(78, "-V", say="a new anonymous volume")


@case
def unusual_names(p):
    folder = "a folder with $ and $$ in it"
    p.folder(folder)
    p.write("./" + folder.replace("$", "$$") + ":/d/", "../shared//x/../y:/media", "/dev/shm:/dev/shm")
    p.up()
    p.marker("write")
    p.expect(0, "--force-recreate")
    assert p.marker("read") == ALL


@case
def dry_run(p):
    p.write("data:/d", volumes={"data": {}})
    p.up()
    before = p.ids()
    p.expect(0, "--force-recreate", flags=["--dry-run"])
    assert p.ids() == before


@case
def borrowed_volumes(p):
    p.write(services={KEY: p.service("data:/d"), KEY + "-2": p.service(volumes_from=[KEY])}, volumes={"data": {}})
    p.up()
    p.expect(78, say="volumes_from")


def main(tool, *compose):
    compose = compose or ("docker", "compose")
    wanted = os.environ.get("ONLY", "").split()
    bad = 0
    for function in CASES:
        if wanted and function.__name__ not in wanted:
            continue
        project = Project(os.path.abspath(tool), compose, function.__name__.replace("_", "-"))
        if project.ids():
            raise RuntimeError("in use: " + project.name)
        try:
            function(project)
            print("ok  ", function.__name__, flush=True)
        except (AssertionError, subprocess.CalledProcessError) as error:
            bad += 1
            text = getattr(error, "stderr", None) or str(error)
            print("FAIL", function.__name__, str(text)[-400:].replace("\n", " | "), flush=True)
        finally:
            project.clean()
    print(len(CASES) if not wanted else len(wanted), "cases,", bad, "failed")
    return bad > 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
