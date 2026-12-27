# keepmounts

A renamed project folder, or a move from PostgreSQL 17 to 18, can start a database empty. keepmounts stops such a `docker compose up`.<br>
It compares the storage of your existing containers with what Compose would mount next, and stops before starting Compose if it finds a change.

[![Rattle at commit 3237c14](https://img.shields.io/badge/Rattle-3237c14-5cc8b8)](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56)
[![Linux and macOS](https://img.shields.io/badge/platform-Linux%20%7C%20macOS-e9a93c)](#install)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Use Docker CLI, Compose 2.17+ and Python 3.10+. On a Mac, host bind mounts stop the check even with `--override`.

## Example

Rename `blog` to `notes` and Compose can start an empty database under the new project name. This example assumes an installed copy and an existing project. For the same output without Docker, try the [demo](#install).

<!-- output of the next script -->
```text
$ keepmounts docker compose up -d
db: Container blog-db-1 is from the project blog. It would keep running beside a new one. Keep the old project name with
  keepmounts docker compose -p blog up -d
db: /var/lib/postgresql/data could start EMPTY. Old storage is volume blog_db. New storage is volume notes_db.
  Keep the old name under top-level volumes
  "db":
    external: true
    name: "blog_db"
Stopped before up, nothing was changed. If you want this change, run once with --override.
```

## Install

The proved build is for x86-64-v3 Linux.
[Mac, ARM Linux and older PCs](docs/portable.md) have optional `-unproved` downloads.
Unproved means this build lacks Rattle's compiler proof.
[Set `file`](docs/portable.md#download-and-check), run `gh auth login`, then
`gh attestation verify "$file" --repo BackendCat/keepmounts --source-ref refs/tags/v0.2.5 --signer-workflow BackendCat/keepmounts/.github/workflows/unproved.yml`.

### Proved build

These lines download the program and print the example without Docker. A successful `--demo` exits with 0. A real refusal exits with 78.

<!-- script -->
```bash
curl -fsSLO "https://github.com/BackendCat/keepmounts/releases/download/v0.2.5/keepmounts-0.2.5-linux-x86_64.tar.gz{,.sha256}" &&
  sha256sum --check --quiet keepmounts-0.2.5-linux-x86_64.tar.gz.sha256 &&
  tar -xzf keepmounts-0.2.5-linux-x86_64.tar.gz &&
  ./keepmounts-0.2.5-linux-x86_64/keepmounts --demo
```

Then put it where your scripts find it:

```bash
sudo install keepmounts-0.2.5-linux-x86_64/keepmounts /usr/local/bin/
```

## In an update script

Write `keepmounts` in front of `docker compose up`, and leave the rest of the command as it is:

```bash
failed=0
for project in /srv/*/; do
  cd "$project" && docker compose pull --quiet && keepmounts docker compose up -d || failed=1
done
exit "$failed"
```

A refusal gives 78 and leaves that project alone. The loop tries the remaining projects and returns 1 if any step failed.

- `keepmounts --check docker compose up -d` only looks. It never starts anything.
- `keepmounts --override docker compose up -d` accepts service warnings, including pull warnings. Argument errors still stop it. Use only by hand.
- First starts can list new non-external named volumes and missing bind paths. Anonymous volumes can go unlisted.

Before you load data into a new Postgres, run `docker compose pull` and `keepmounts --check docker compose up`. A note tells you if the database would not be on your volume, for example with PostgreSQL 18 and a volume at the path of 17. It does not stop the start. [Where the images keep their data](docs/usage.md#first-start).

## Across a Compose down

For routine updates, skip `down`. It removes the containers that record the mounts.
If removal is necessary, use the [deploy hook](docs/usage.md#before-down) in the
[source build](CONTRIBUTING.md). These options are unreleased.

- Before removal, `keepmounts --save before.json docker compose -p blog` writes a new private file. Stop on failure.
- Afterwards, `keepmounts --saved before.json docker compose -p blog up -d` checks the plan without starting it. A change or uncertainty gives 78.

Check the recorded date. Names and creation times can recur. Keep data backups.

## What it finds

- The project, a service or a volume has another name. This includes a renamed folder with a service that uses `build:` without `image:`.
- A folder is missing, for example because a disk is not mounted, and Docker would make an empty one.
- A new image keeps its data elsewhere. The PostgreSQL 18 image does so, and Uptime Kuma 2 no longer declares its volume.
- A new mount hides a part of the old data.
- A config or secret file would hide data in a volume or block its mount.
- Removing an orphan container would leave a volume that the project no longer names.
- An updated image declares its first `VOLUME` over files that may be in the old container.

## Guarantees

The comparison is written in Rattle, a Rust-like language whose compiler checks proofs. It is a research preview. Given the two mount lists and the folders to check, the proved comparison accepts exactly when each checked folder, and every path below it, has the same storage before and after.

Reading Docker replies, saving and replaying records are [tested](docs/guarantees.md) separately. Tests cover 36 everyday changes and 200 random ones. Stand-ins reproduce 34 image updates. Three of 68 configurations stop, two for PostgreSQL 18 and one for Uptime Kuma 2.

## Limits

- On one Linux builder a preview of 100 services with one volume each took 0.86 seconds and 25 MiB. A local script replayed the Docker replies. A live server can take longer.
- It compares places, not contents. It cannot tell whether a database can read its old files.
- It knows the `VOLUME` lines of an image and `PGDATA`. If an application moves its data in another way, it does not notice.
- For host bind mounts on Linux, run it as root, or it cannot see that a folder was replaced by another one with the same name, or that a disk is missing below an empty mount point.
- It checks only `up`. A file or an image can still change in the second between the check and the start.
- `--build` and `--yes` are refused. The latter can delete volumes.
- With an existing container, `--pull always` or over 255 mounts including image volumes stops the check.
- It cannot follow `volumes_from`. Host folders on a remote Docker cannot be checked.
- Podman is not supported. Docker Desktop and rootless Docker are not tested.

## Compared to

- **Backups** bring data back, also after a mistake that no check sees.
- **[compose-check](https://github.com/motsell/compose-check)** compares two Compose configurations. It needs no Docker, and looks at more than storage, such as images and startup order. Take it to plan a move to another server. It does not look at running containers.
- **`docker compose --dry-run up -d`** is part of Compose and shows which containers would be replaced. It does not say what happens to their data.
- Top-level `name: blog` survives folder renames unless `COMPOSE_PROJECT_NAME` or `-p` overrides it.

## Documentation

- [Command guide](docs/usage.md): each option, and what to do after a stop
- [Guarantees](docs/guarantees.md): what is proved, and what is only tested
- [Contributing](CONTRIBUTING.md): how to build it and repeat the tests

## License

[MIT](LICENSE).

AI agents (Claude and Codex) wrote the code, the proofs and the texts. [docs/guarantees.md](docs/guarantees.md) says what is proved, what is tested and what is trusted.
