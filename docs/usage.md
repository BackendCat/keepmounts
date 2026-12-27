# Command guide

    keepmounts [OPTIONS] docker compose [PROJECT OPTIONS] up [UP OPTIONS] [SERVICE...]

Run in the project folder as the Compose user. Even standalone `docker-compose` 2.17+ needs the Docker CLI for inspection.

## Scheduled updates

For one existing project, save this as `update.sh`. Schedule `sh update.sh /srv/blog` with the project's directory and the same user and environment as usual.

```sh
#!/bin/sh
set -e
cd "${1:?project directory}"
docker compose pull --quiet
exec keepmounts docker compose up -d --pull never
```

Leave the old containers in place for comparison. Have the scheduler report any failure. A refusal (78) or a missing keepmounts (127) skips `up`. Check the error before retrying.

## Options

| Option | What it does |
|---|---|
| `--check` | Only looks. It never starts anything |
| `--override` | Accepts service warnings only. On macOS even this option stops at a current or planned bind mount, including a config or secret mounted from a file |
| `--save FILE docker compose [PROJECT OPTIONS]` | Save the service containers of this project to a new file. Omit `up` and `down` |
| `--saved FILE` | Check a planned up against saved mounts after removal. Never start it |
| `--volumes NAME...` or `--volumes --project PROJECT` | List clues about surviving volumes. Always returns 78 |
| `--volumes --sizes ...` | Also ask Docker for disk usage across the daemon |
| `--after-down` | Only looks, and tells what `docker compose down` and then `up` would leave behind. Run it before `down` |
| `--from SERVICE=CONTAINER` | Compares with this container, for example one that `docker run` made |
| `--root SERVICE=/PATH` | Compares only this folder of the service, and what is below it |
| `--root SERVICE=/OLD,/NEW` | The same, if the folder moves from `/OLD` to `/NEW` |
| `--demo` | Shows a stop, without Docker |
| `--version`, `--help` | Print and end |

With `--root`, changes in the other folders of that service are not noticed. For a container made by `docker run`, stop it before using `--from`. Leave it in place for the comparison. If the Compose service already has containers, their mounts are checked too. Give `--from` and `--root` once for each service.

## Before down

For routine updates, keep the old containers until the check. If a deploy needs
`down`, put this step in the script. Set `records` to an existing private directory
outside the project. For the save and down commands, specify the old project
name, files and Docker server. Keep the printed record path with the deployment log.

```bash
run=$(mktemp -d "${records:?}/deploy.XXXXXXXX") &&
  keepmounts --save "$run/mounts.json" docker compose -p blog &&
  keepmounts --saved "$run/mounts.json" docker compose -p blog up --pull never -d &&
  docker compose -p blog down
```

The second command records locations. The third reads the new file and checks
what would happen after removal, while the containers are still available.
An anonymous volume can be recorded successfully and still be left behind.
Leave the containers in place on any failure. Check again against the actual
new plan before starting it. Include all profiles and the intended options.
A timer can miss a change just before removal. No lock prevents a second deploy
between the commands. Serialize deployments and keep backups. A mount record
contains no data files. It cannot undo `down -v`.

The file includes stopped service containers, replicas and orphans in this
project, excluding one-off runs. It contains paths, names, IDs, time, mount
types, subpaths, declared volumes, PGDATA and filesystem identifiers. Keep it
private. Other environment variables, unrelated labels and driver options
are omitted. The file needs a new name on a filesystem with hard links.
It is written with private permissions, synced and linked into place.
A kill can leave a hidden temporary file. After a late error the complete
record may already exist. Use a fresh name before trying again.
If a volume has no creation time or driver, the record is still written
but the save returns 78. Leave the containers in place.

## Check a saved project

Use the record for that deployment. Prepare the local images for the new plan
and use the same Docker server. Pass the exact project name, files and options
you plan to use for the next start. If you intend to start under another name,
replace `-p blog` here with the new name. Checking the old name can hide a change.

```bash
keepmounts --saved "$run/mounts.json" docker compose -p blog up --pull never -d
```

The check prints the recorded project and UTC time. It never runs `up`.
It compares the saved replicas with the selected services after removal,
without handing on anonymous volumes. An unmatched service on either side
stops the check. Include all saved profiles. `--root` narrows the comparison
as usual. A saved check still checks the identity of all recorded mounts.
Do not combine it with `--from` or `--override`.

A zero status means the checked paths agree. Each container without a data
path gets a note. If there are no data paths to compare in the whole project,
the check returns 78. Check the date and project yourself.
A newer deployment can have used other storage. Verify your backups and make
sure no writer is using the old volume before starting anything. A changed
server, missing volume, missing creation time, changed driver or creation time,
or changed host device or inode prevents a match. Equal values can recur.
A folder can also have changed before the save, especially without root.

Use a trusted, unedited regular file (format `keepmounts/1`, up to 16 MiB, no
symlinks). SHA-256 detects accidental edits. Anyone can make a new record
with a valid checksum. The check uses the local Docker CLI and Compose.
A record alone cannot establish which volumes still exist.

## Down already ran and there is no record

Do not start the database or attach a volume on a guess. Keep all copies.
Use the old project name if you know it. For an anonymous or external volume,
pass its exact Engine name from `docker volume ls`.

```bash
keepmounts --volumes --project blog
keepmounts --volumes blog_db notes_db
```

Even one result gives 78 and this warning on standard error.

```text
Cannot tell which volume a removed container used. Do not attach a volume on this evidence.
Labels, names, creation times and sizes do not identify a service or mount path.
```

- The project and volume key are Compose labels. A key can be shared
  by several services at different paths. External and anonymous volumes
  can lack both labels and then a project search misses them.
- An Engine name can differ from the key. A long random name says nothing
  about the application. Names can be reused.
- Creation time says when the volume was created. It says nothing about the
  last write or the last attachment.
- Docker normally omits size from inspection. For a server you can afford
  to scan, `keepmounts --volumes --sizes blog_db notes_db` requests
  [disk usage](https://docs.docker.com/reference/cli/docker/system/df/)
  across the daemon and shows Docker's rounded sizes for those names.
  Missing or unsupported sizes stay unknown. Size can change during inspection.
  An empty database can already contain many files.

keepmounts never mounts a volume or opens its files. No result is ranked.
Look for old container inspections or deployment records that link the name,
service and destination. Verify the contents independently against a backup.
If evidence is missing, the former attachment remains unknown.

## Exit status

| Status | Meaning |
|---|---|
| 0 | Record saved or check passed. A live check can print first-start notes |
| 78 | Change, uncertainty or error, including every volume clue report. The reason is on standard error. No up was started |
| 2 | Unknown flag or missing argument. Invalid `SERVICE=VALUE` assignments give 78 |
| any other | From Compose |

A check can return 78 with just a service message. Once `up` starts, Compose sets the status.

## Options of Compose

Pass Boolean flags without `=`. These options can stop the check.

- `--build`. Build first. With a container to compare, use `--no-build` for `pull_policy: build`.
- On updates, `--pull always` and scheduled pulls. Run `docker compose pull` first, then `up --pull never`. First starts can bypass these policy and mount count checks.
- `-y` and `--yes`. If the options of a volume in the file have changed, Compose asks whether to delete the volume and its data. These options answer yes.
- `--watch`, `-f -`, and several short options in one word, such as `-dV`.

An image with the tag `latest` needs nothing special. `up` does not pull an image that is already there.

## First start

Before you load data into a new database, pull or build the image and run `keepmounts --check docker compose up`. If the service starts Postgres and its data folder is on no named volume or host folder, a note on standard error says so. The note does not change the exit status and does not stop the start.

Images put the database in different places. These are the settings of the public images on 26 December 2026:

| Image | `PGDATA` | Mount a volume at |
|---|---|---|
| `postgres`, `postgis/postgis`, `timescale/timescaledb`, `pgvector/pgvector`, up to 17 | `/var/lib/postgresql/data` | the same path |
| those images from 18 | `/var/lib/postgresql/<major>/docker` | `/var/lib/postgresql` |
| `timescale/timescaledb-ha` | `/home/postgres/pgdata/data` | `/home/postgres/pgdata/data` |
| `bitnami/postgresql` | not set | `/bitnami/postgresql`. There is no note for this image |

With 18, a volume at the old path `/var/lib/postgresql/data` misses the database, and the image may refuse to start. For a database that exists already, save it and follow the [guide of the image](https://hub.docker.com/_/postgres) first.

The note takes `PGDATA` from the service, then from the local image. The deepest mount over that path counts. Memory (`tmpfs`) is lost at each stop. An unnamed volume stays when Compose replaces a container, but after `docker compose down` no container finds it again.

There is no note if the image is not here yet or is due for a pull, with `--root` for the service, or if the mounts cannot be read. A nonempty `entrypoint` or a command other than `postgres`, such as a backup job, also suppresses the note. It cannot see where a program really writes.

## After a stop

Leave the old container as it is. It still knows where the data is.

**"is from the project ..."** The project has another name, because its folder or `-p` changed. For a service with `build:` and no `image:`, even the image name can change with the folder. If the old folder is gone, a container of the same service still matches by the old image name, if it had a volume or a folder of the host, or by a volume of the old project that the service still declares. The command restores the name. Resolve separate storage warnings too. Top-level `name:` survives a folder rename. `COMPOSE_PROJECT_NAME` overrides it and `-p` overrides both. If both projects have already run, each may have newer data than the other. Save both before you choose one. Never let two databases use the same volume.

**"could start EMPTY"** The message names the old and the new storage. The lines below it bring the old one back. Look first whether another service uses the same volume.

**"is missing"** A bind path is absent. Mount the disk or correct the path. With `create_host_path: false`, Docker cannot create it for you.

**"is another folder now"** The path changed. Only the running container may still see the old files. Use the printed command with a fresh archive name and `tar` in the image. Verify the exit status and archive before stopping the container. `docker cp` reopens the path and copies the new folder.

**"The data folder moves"** or **"The image now declares"** The new image keeps its data in another place. Read its upgrade guide. Another mount alone does not upgrade a database.

**"Remove the extra mount"** A new mount lies on top of a part of the old data. Remove it, or copy the old files into it.

**"containers become"** With fewer replicas, an unnamed volume of a removed one stays without a service.

**"is not in the Compose file any more"** Stopping the old container prevents simultaneous writes but leaves this warning. Save all orphan data before using `--remove-orphans`.

If the change is what you want, run the same command once with `--override`.

## What it finds

- The project, a service or a volume has another name. This includes a renamed folder with a service that uses `build:` without `image:`.
- A folder is missing, for example because a disk is not mounted, and Docker would make an empty one.
- A new image keeps its data elsewhere. The PostgreSQL 18 image does so, and Uptime Kuma 2 no longer declares its volume.
- A new mount hides a part of the old data.
- A config or secret file would hide data in a volume or block its mount.
- Removing an orphan container would leave a volume that the project no longer names.
- An updated image declares its first `VOLUME` over files that may be in the old container.

## What it compares

It looks at every container of the service, running or stopped, and at each volume and each folder of the host in it. Below each of them it compares every path, so a mount inside another one counts too. For the new container it follows the rules of Compose: a volume without a name goes over to the next container only if the path is the same, and never with `-V`.

In a live check these count as the same: the same volume name, also with other driver options, since Docker does not change a volume that exists; the same path on the host; and a nonempty or unreadable folder at the same relative path once the old folder and project have gone. Verify the contents. Memory (`tmpfs`) is empty after each start and is not data. Secrets and configs come from the project and are not data either. But a config or secret from a `file` is mounted, and a new one can hide the contents of a volume. If its target is at, above or inside a live volume, move the file outside the volume before you run `up`. One with `content` or `environment` is not mounted: Compose writes it into the container, also over a file of that name in a volume, and keepmounts does not check it. A Compose bind mount already at the target is assumed to be a project file. Check it by hand if you are replacing a host folder.

For saved checks there is no assumption that moving the project also moved
a bind. A planned config or secret at a saved bind target needs the same
source path. A new file mount inside a saved bind counts as a change too.

Live checks can miss the following changes.

- another user in the container who may not read the old files;
- a data folder set in a way that Docker does not know, such as a line in the configuration of the application, or a variable other than `PGDATA`;
- a renamed project whose old containers are gone. First starts list new non-external named volumes and missing binds;
- a replaced folder, or a missing disk below an empty mount point, unless you run it as root.

It reads with `docker compose config`, `docker container`, `docker image`, `docker volume` and `docker context`, and it looks at the folders on the host. Records also use the server ID from `docker info`. Only `--sizes` asks for `docker system df`. The preview leaves Compose files alone. Its messages have the names of services, volumes and paths, so do not post them without a look.
