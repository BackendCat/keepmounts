"""Preview public files. Only run their isolated storage layouts with local stand-ins."""
from copy import deepcopy
import json
from pathlib import Path
import re
import subprocess
import sys

import yaml

from deploy import IMAGE, docker, guarded, identity, vacant

EXAMPLES = "Haxxnet/Compose-Examples/73a65a318a1cb02a3aa4bfc3ecc33006604192d7"
NEXTCLOUD = "nextcloud/docker/d4b0e03ac41ab20b301cbe0377d34333def83434"
APPS = """nextcloud jellyfin vaultwarden gitea paperless-ngx immich grafana ghost
bookstack uptime-kuma home-assistant caddy code-server syncthing memos wordpress
mealie linkwarden hedgedoc photoprism""".split()


class ComposeLoader(yaml.SafeLoader):
    pass


def integer(loader, node):
    # YAML 1.1 turns Gitea's unquoted port 2222:22 into the integer 133342.
    if ":" in node.value:
        return node.value
    return loader.construct_yaml_int(node)


ComposeLoader.add_constructor("tag:yaml.org,2002:int", integer)


def download(folder):
    folder.mkdir()
    for app in APPS:
        source = f"{EXAMPLES}/examples/{app}/docker-compose.yml"
        if app == "nextcloud":
            source = NEXTCLOUD + "/.examples/docker-compose/insecure/mariadb/apache/compose.yaml"
        subprocess.run(["curl", "-qfsSL", "--max-time", "25", "--retry", "5", "--retry-delay", "5", "--retry-all-errors",
                        "https://raw.githubusercontent.com/" + source,
                        "-o", folder / (app + ".yml")], check=True, timeout=200)


def isolated(app, raw):
    keys = list(raw.get("volumes", {}))
    services = {}
    sources = {}
    for key, body in raw["services"].items():
        if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]*", key):
            raise ValueError(key)
        mounts = []
        for item in body.get("volumes", []):
            # Keep sharing, nesting, trailing slashes and options, but confine
            # every host source to a new synthetic path in this directory.
            source, destination = item.split(":/", 1)
            if not re.fullmatch(r"[a-zA-Z0-9./_-]+(:(ro|z|Z))?", destination) or ".." in destination:
                raise ValueError(destination)
            if source not in keys:
                path = sources.setdefault(source, Path(f"{app}-source-{len(sources)}"))
                if source in ("/etc/localtime", "/etc/timezone") or source.endswith("CaddyFile"):
                    path.touch()
                else:
                    path.mkdir(exist_ok=True)
                source = "./" + str(path)
            mounts.append(source + ":/" + destination)
        services[key] = dict(image=IMAGE, network_mode="none", pull_policy="never", volumes=mounts)
    if any(not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_.-]*", key) for key in keys):
        raise ValueError(keys)
    return dict(services=services, volumes={key: {} for key in keys})


def preview(tool, args, expected, first=False):
    call = subprocess.run([tool, "--check", "docker", *args],
                          capture_output=True, text=True, timeout=90)
    if (call.returncode != expected or call.stdout or
            (expected == 0 and call.stderr and not first) or (expected == 78 and "moved-source" not in call.stderr)):
        raise RuntimeError((args, call.returncode, call.stdout, call.stderr))


def public_pair(tool, args, raw, config, program):
    # Let Compose parse the rest of each example, including dependencies.
    # These files are for config and --check only. Never run their commands.
    project = args[2]
    full = deepcopy(raw)
    if full.keys() - {"services", "networks", "volumes"}:
        raise ValueError("unexpected project field")
    for key, body in full["services"].items():
        if body.keys() - set("""image restart volumes container_name environment expose ports
                hostname depends_on env_file healthcheck networks deploy command dns user
                entrypoint network_mode cap_add init""".split()):
            raise ValueError("unexpected service field")
        body.pop("env_file", None)
        body.update(image=IMAGE, volumes=config["services"][key]["volumes"].copy(),
                    container_name=f"{project}-{key}-1")
    full["volumes"] = config["volumes"]
    plans = []
    for version in ("before", "same", "moved"):
        if version == "moved":
            mounts = next(s["volumes"] for s in full["services"].values() if s["volumes"])
            mounts[0] = "./moved-source:/" + mounts[0].split(":/", 1)[1]
        path = Path(project + "-" + version + ".json")
        # Keep sample environment values literal and independent of the shell.
        path.write_text(json.dumps(full).replace("$", "$$"))
        flags = [*args[:4], str(path)]
        if version != "before":
            preview(tool, [*flags, *args[5:], "--pull", "never"], 78 if version == "moved" else 0)
        if program:
            dest = path.with_suffix(".plan")
            dest.write_text(docker(*flags, "config", "--format", "json").stdout)
            plans.append(dest)
    if Path("moved-source").exists():
        raise RuntimeError("preview created the missing source")
    if program:
        for dest in plans[1:]:
            review = subprocess.run(["node", program, "--file", plans[0], "--compare", dest, "--json"],
                                    capture_output=True, text=True, timeout=30)
            if review.returncode not in (0, 1):
                raise RuntimeError(review.stderr)
            dest.with_suffix(".review").write_text(review.stdout)
            print(dest, "MOTSELL", review.returncode, flush=True)


def trial(tool, app, raw, program=None):
    config = isolated(app, raw)
    project = "night-mounts-sample-" + app
    containers = [f"{project}-{key}-1" for key in config["services"]]
    volumes = [project + "_" + key for key in config["volumes"]]
    for name in containers:
        vacant("container", name)
    for name in volumes:
        vacant("volume", name)
    path = Path(project + ".json")
    path.write_text(json.dumps(config))
    args = ["compose", "-p", project, "-f", str(path), "up", "-d", "--force-recreate"]
    preview(tool, args, 0, first=True)
    try:
        docker(*args)
        original = [identity(name) for name in containers]
        preview(tool, args, 0)
        public_pair(tool, args, raw, config, program)
        if original != [identity(name) for name in containers]:
            raise RuntimeError("preview replaced a service")
        guarded(tool, args, 0)
        for name, old in zip(containers, original, strict=True):
            if old == identity(name):
                raise RuntimeError(("not replaced", name))
        print(app, len(containers), sum(len(s["volumes"]) for s in config["services"].values()), flush=True)
    finally:
        for name in containers:
            docker("rm", "-fv", name)
        for name in volumes:
            docker("volume", "rm", name)


if __name__ == "__main__":
    directory = Path(sys.argv[2])
    if not directory.exists():
        download(directory)
    for name in APPS:
        original = yaml.load((directory / (name + ".yml")).read_bytes(), Loader=ComposeLoader)
        trial(sys.argv[1], name, original, *sys.argv[3:])
