"""Update real image versions, with stand-ins that declare what the real ones declare.

The table was read from the registry on 2026-12-26. Each line has the image, both tags, the mounts that people use for it,
and the VOLUME paths of the images. After the second bar stand those of the newer one, if they differ."""
import json
import os
from pathlib import Path
import subprocess
import sys

NAME = "night-mounts-updates"
IMAGES = """
postgres 16.3 16.10 | db:/var/lib/postgresql/data | /var/lib/postgresql/data PGDATA=/var/lib/postgresql/data
postgres 17 18 | db:/var/lib/postgresql/data | /var/lib/postgresql/data PGDATA=/var/lib/postgresql/data | /var/lib/postgresql PGDATA=/var/lib/postgresql/18/docker
mysql 8.0 8.4 | db:/var/lib/mysql | /var/lib/mysql
mariadb 10.11 11.8 | db:/var/lib/mysql | /var/lib/mysql
redis 7.2 8.0 | db:/data | /data
mongo 6 8 | db:/data/db | /data/configdb /data/db
valkey/valkey 7.2 8.1 | db:/data | -
influxdb 2.7.1 2.7.12 | db:/var/lib/influxdb2 | /etc/influxdb2 /var/lib/influxdb2
rabbitmq 3.12 4.1 | db:/var/lib/rabbitmq | /var/lib/rabbitmq
jellyfin/jellyfin 10.9.11 10.10.7 | ./config:/config ./media:/media | /cache /config
plexinc/pms-docker 1.40.0.7998-c29d4c0c8 1.41.3.9314-a0bfb8370 | ./config:/config ./media:/data | /config /transcode
linuxserver/sonarr 4.0.9 4.0.15 | ./config:/config ./media:/tv | /config
caddy 2.7 2.10 | db:/data conf:/config ./Caddyfile:/etc/caddy/Caddyfile:ro | -
nginx 1.25 1.29 | ./media:/usr/share/nginx/html:ro | -
traefik v2.11 v3.5 | /var/run/docker.sock:/var/run/docker.sock:ro ./config:/etc/traefik | -
nextcloud 29 31 | db:/var/www/html ./data:/var/www/html/data | /var/www/html
vaultwarden/server 1.31.0 1.34.3 | ./data/:/data/ | /data
gitea/gitea 1.21 1.24 | ./data:/data /etc/localtime:/etc/localtime:ro | /data
wordpress 6.5 6.8 | db:/var/www/html | /var/www/html
grafana/grafana 10.4.0 12.1.0 | db:/var/lib/grafana | -
portainer/portainer-ce 2.20.3 2.33.1 | /var/run/docker.sock:/var/run/docker.sock db:/data | /data
pihole/pihole 2024.07.0 2025.08.0 | ./config:/etc/pihole | -
jc21/nginx-proxy-manager 2.11.3 2.12.6 | ./data:/data ./config:/etc/letsencrypt | /data
syncthing/syncthing 1.27 2.0 | ./data:/var/syncthing | /var/syncthing
registry 2 3 | db:/var/lib/registry | /var/lib/registry
ghost 5 6 | db:/var/lib/ghost/content | /var/lib/ghost/content
prom/prometheus v2.53.0 v3.5.0 | ./config:/etc/prometheus db:/prometheus | /prometheus
eclipse-mosquitto 2.0.18 2.0.22 | ./config:/mosquitto/config ./data:/mosquitto/data | /mosquitto/data /mosquitto/log
louislam/uptime-kuma 1 2 | db:/app/data | /app/data | -
timescale/timescaledb 2.14.2-pg16 2.21.0-pg17 | db:/var/lib/postgresql/data | /var/lib/postgresql/data PGDATA=/var/lib/postgresql/data
neo4j 5.20 2025.07 | db:/data | /data /logs
couchdb 3.3 3.5 | db:/opt/couchdb/data | /opt/couchdb/data
paperlessngx/paperless-ngx 2.10 2.18 | db:/usr/src/paperless/data ./media:/usr/src/paperless/media | /usr/src/paperless/consume /usr/src/paperless/data /usr/src/paperless/export /usr/src/paperless/media
adguard/adguardhome v0.107.50 v0.107.65 | ./data:/opt/adguardhome/work ./config:/opt/adguardhome/conf | -
"""
# These two lose sight of the data. The others don't, with mounts and also without any.
LOST = {"postgres-18", "postgres-18-bare", "louislam-uptime-kuma-2-bare"}


def docker(*words):
    return subprocess.run(["docker", *words], check=True, capture_output=True, text=True, timeout=300,
                          stdin=subprocess.DEVNULL).stdout


def table():
    for line in IMAGES.strip().splitlines():
        head, mounts, *declared = [part.split() for part in line.split(" | ")]
        image, _, newer = head
        yield f"{image.replace('/', '-')}-{newer}".lower(), mounts, declared[0], declared[-1]


def stand_in(archive, made, words):
    """One image for each set of declarations."""
    key = tuple(words)
    if key not in made:
        made[key] = f"{NAME}:{len(made)}"
        changes = ['ENTRYPOINT ["/marker"]', *(("ENV " if "=" in w else "VOLUME ") + w for w in words if w != "-")]
        docker("image", "import", *(w for change in changes for w in ("-c", change)), archive, made[key])
    return made[key]


def main(tool, archive):
    made, before, after, volumes = {}, {}, {}, {}
    for folder in ("config", "data", "media"):
        Path(folder).mkdir()
    Path("Caddyfile").touch()
    try:
        for name, mounts, old, new in table():
            for key, chosen in ((name, mounts), (name + "-bare", [])):
                own = [m if m[0] in "./" else f"{key}-{m}" for m in chosen]
                volumes.update({m.partition(":")[0]: {} for m in own if m[0] not in "./"})
                service = dict(network_mode="none", volumes=own, stop_grace_period="1s")
                before[key] = dict(service, image=stand_in(archive, made, old))
                after[key] = dict(service, image=stand_in(archive, made, new))

        def write(services):
            Path("compose.yaml").write_text(json.dumps(dict(services=services, volumes=volumes)))

        def guarded(*mode):
            return subprocess.run([os.path.abspath(tool), *mode, "docker", "compose", "-p", NAME, "up", "-d"],
                                  capture_output=True, text=True, timeout=600, stdin=subprocess.DEVNULL)

        write(before)
        docker("compose", "-p", NAME, "up", "-d")
        for services in (before, after):
            write(services)
            call = guarded("--check")
            stopped = {line.split(":")[0] for line in call.stderr.splitlines() if not line.startswith(" ")}
            print(len(services), "services,", len(stopped), "stopped:", *sorted(stopped), flush=True)
            if stopped != (LOST if services is after else set()):
                raise RuntimeError(call.stderr)
        print(call.stderr)
        write({key: body for key, body in after.items() if key not in LOST})
        call = guarded()
        if call.returncode or guarded("--check").stderr:
            raise RuntimeError(call.stderr)
    finally:
        for one in docker("ps", "-aq", "--filter", f"label=com.docker.compose.project={NAME}").split():
            docker("rm", "-fv", one)
        for volume in docker("volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={NAME}").split():
            docker("volume", "rm", volume)
        for tag in made.values():
            docker("image", "rm", tag)


if __name__ == "__main__":
    main(*sys.argv[1:])
