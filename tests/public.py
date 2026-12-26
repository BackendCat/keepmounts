"""Use just the storage declarations from pinned public files, never their images or commands."""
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


def download(folder):
    folder.mkdir()
    for app in APPS:
        source = f"{EXAMPLES}/examples/{app}/docker-compose.yml"
        if app == "nextcloud":
            source = NEXTCLOUD + "/.examples/docker-compose/insecure/mariadb/apache/compose.yaml"
        subprocess.run(["curl", "-qfsSL", "--max-time", "25", "--retry", "2",
                        "https://raw.githubusercontent.com/" + source,
                        "-o", folder / (app + ".yml")], check=True, timeout=85)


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


def trial(tool, app, config):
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
    try:
        docker(*args)
        original = [identity(name) for name in containers]
        call = subprocess.run([tool, "--check", "docker", *args],
                              capture_output=True, text=True, timeout=90)
        if call.returncode or call.stdout or call.stderr:
            raise RuntimeError((app, call.returncode, call.stdout, call.stderr))
        guarded(tool, args, 0)
        for name, old in zip(containers, original, strict=True):
            if old == identity(name):
                raise RuntimeError(("not replaced", name))
        print(app, len(containers), sum(len(s["volumes"]) for s in config["services"].values()), flush=True)
    finally:
        for name in containers:
            docker("container", "rm", "-f", name)
        for name in volumes:
            docker("volume", "rm", name)


if __name__ == "__main__":
    directory = Path(sys.argv[2])
    if not directory.exists():
        download(directory)
    for name in APPS:
        original = yaml.safe_load((directory / (name + ".yml")).read_bytes())
        trial(sys.argv[1], name, isolated(name, original))
