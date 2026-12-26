# Command guide

    keepmounts [OPTIONS] docker compose [PROJECT OPTIONS] up [UP OPTIONS] [SERVICE...]

`docker-compose` works in place of `docker compose`, if it is version 2.17 or later. Run the command in the folder of the project, as the user who runs Compose there, or as root.

## Options

| Option | What it does |
|---|---|
| `--check` | Only looks. It never starts anything |
| `--override` | Prints the reasons and starts anyway |
| `--after-down` | Only looks, and tells what `docker compose down` and then `up` would leave behind. Run it before `down` |
| `--from SERVICE=CONTAINER` | Compares with this container, for example one that `docker run` made |
| `--root SERVICE=/PATH` | Compares only this folder of the service, and what is below it |
| `--root SERVICE=/OLD,/NEW` | The same, if the folder moves from `/OLD` to `/NEW` |
| `--demo` | Shows a stop, without Docker |
| `--version`, `--help` | Print and end |

With `--root`, changes in the other folders of that service are not noticed. For a container made by `docker run`, stop it before using `--from`. Leave it in place for the comparison. If the Compose service already has containers, their mounts are checked too. Give `--from` and `--root` once for each service.

## Exit status

| Status | Meaning |
|---|---|
| 0 | With `--check` or `--after-down`: nothing to report |
| 78 | It stopped, and Compose was not started. The reason is on standard error |
| 2 | An option of `keepmounts` itself is wrong. Compose was not started |
| any other | From Compose |

As soon as Compose runs, the status is its own. A status 78 without the line "Stopped before up" or "keepmounts:" is one of Compose.

## Options of Compose

All options before `up` work, and all options of `up` except these:

- `--build`, and `pull_policy: build` without `--no-build`. The new image does not exist yet, so nobody can look at its volumes. Run `docker compose build` first, then `up` without `--build`.
- `--pull always`, and the pull policies `always`, `daily`, `weekly` and `every_...`. Run `docker compose pull` first, then `up --pull never`.
- `-y` and `--yes`. If the options of a volume in the file have changed, Compose asks whether to delete the volume and its data. These options answer yes.
- `--watch`, `-f -`, and several short options in one word, such as `-dV`.

An image with the tag `latest` needs nothing special. `up` does not pull an image that is already there.

## First start

Before you load data into a new database, pull or build the image and run `keepmounts --check docker compose up`. If the service starts Postgres and its data folder is on no named volume or host folder, a note on standard error says so. The note does not change the exit status and does not stop the start.

Images put the database in different places. These are the settings of the public images on 26 December 2026:

| Image | `PGDATA` | Mount a volume at |
|---|---|---|
| `postgres`, `postgis/postgis`, `timescale/timescaledb`, `pgvector/pgvector`, up to 17 | `/var/lib/postgresql/data` | the same path |
| the same images from 18 on | `/var/lib/postgresql/18/docker` | `/var/lib/postgresql` |
| `timescale/timescaledb-ha` | `/home/postgres/pgdata/data` | `/home/postgres/pgdata/data` |
| `bitnami/postgresql` | not set | `/bitnami/postgresql`. There is no note for this image |

With 18, a volume at the old path `/var/lib/postgresql/data` misses the database, and the image may refuse to start. For a database that exists already, save it and follow the [guide of the image](https://hub.docker.com/_/postgres) first.

The note takes `PGDATA` from the service, then from the local image. The deepest mount over that path counts. Memory (`tmpfs`) is lost at each stop. An unnamed volume stays when Compose replaces a container, but after `docker compose down` no container finds it again.

There is no note if the image is not here yet or is due for a pull, with `--root` for the service, or if the mounts cannot be read. There is none either if the service has its own `entrypoint` or starts another command than `postgres`, such as a backup job from the same image. It cannot see where a program really writes.

## After a stop

Leave the old container as it is. It still knows where the data is.

**"is from the project ..."** The project has another name, because its folder or `-p` changed. For a service with `build:` and no `image:`, even the image name can change with the folder. If the old folder is gone, a container of the same service still matches by the old image name, if it had a volume or a folder of the host, or by a volume of the old project that the service still declares. Check the container and project names before using the command that is printed. A line `name: ...` at the top of the Compose file keeps the name for good. If both projects have already run, each may have newer data than the other. Save both before you choose one. Never let two databases use the same volume.

**"could start EMPTY"** The message names the old and the new storage. The lines below it bring the old one back. Look first whether another service uses the same volume.

**"is missing"** A folder of the host is not there. Mount the disk, or correct the path. With `bind: {create_host_path: false}` in the long form of a mount, Docker does not make an empty folder in such a case.

**"is another folder now"** The container has the earlier folder open, and the path leads to another one. If the earlier one was deleted, only the running container still has its files. Save them before you stop it, with the line that is printed. It needs `tar` in the image. Do not use `docker cp` here: it opens the path again and copies the new folder.

**"The data folder moves"** or **"The image now declares"** The new image keeps its data in another place. Read its upgrade guide. Another mount alone does not upgrade a database.

**"Remove the extra mount"** A new mount lies on top of a part of the old data. Remove it, or copy the old files into it.

**"containers become"** With fewer replicas, an unnamed volume of a removed one stays without a service.

**"is not in the Compose file any more"** Another service of this project runs the same image, and the file no longer has it. If you renamed it, stop the old container or add `--remove-orphans`, so that two services do not write into the same volume.

If the change is what you want, run the same command once with `--override`.

## What it compares

It looks at every container of the service, running or stopped, and at each volume and each folder of the host in it. Below each of them it compares every path, so a mount inside another one counts too. For the new container it follows the rules of Compose: a volume without a name goes over to the next container only if the path is the same, and never with `-V`.

These count as the same: the same volume name, also with other driver options, since Docker does not change a volume that exists; the same path on the host; and all folders of a project that moved to another place together, if the old place is gone. Memory (`tmpfs`) is empty after each start and is not data. Secrets and configs come from the project and are not data either. But a config or secret from a `file` is mounted, and a new one can hide the contents of a volume. If its target is at, above or inside a live volume, move the file outside the volume before you run `up`. One with `content` or `environment` is not mounted: Compose writes it into the container, also over a file of that name in a volume, and keepmounts does not check it. A Compose bind mount already at the target is assumed to be a project file. Check it by hand if you are replacing a host folder.

These are not noticed:

- another user in the container who may not read the old files;
- a data folder set in a way that Docker does not know, such as a line in the configuration of the application, or a variable other than `PGDATA`;
- a renamed project whose old containers are already gone. The first start then prints which volumes will be new;
- a replaced folder, or a missing disk below an empty mount point, unless you run it as root.

It reads with `docker compose config`, `docker container`, `docker image`, `docker volume` and `docker context`, and it looks at the folders on the host. It writes no file. Its messages have the names of services, volumes and paths, so do not post them without a look.
