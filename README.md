# keepmounts

A renamed project folder, or a move from PostgreSQL 17 to 18, can start a database empty. keepmounts stops such a `docker compose up`.<br>
It compares the storage of your existing containers with what Compose would mount next, and starts Compose only if both are the same.

[![Rattle at commit 3237c14](https://img.shields.io/badge/Rattle-3237c14-5cc8b8)](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56)
[![Linux and macOS](https://img.shields.io/badge/platform-Linux%20%7C%20macOS-e9a93c)](#install)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

You need Compose 2.17+ and Python 3.10+. On a Mac, host bind mounts stop the check even with `--override`.

## Example

You rename the folder `blog` to `notes` and start it again. Compose names volumes after the folder, so the database gets a new, empty volume. It starts without an error, and the posts are gone until somebody finds the old volume. With `keepmounts` in front of the same command, this happens instead:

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

The proved build is for x86-64 Linux with AVX2.
[Mac, ARM Linux and older PCs](docs/portable.md) have optional `-unproved` downloads.
Unproved means this build lacks Rattle's compiler proof.
For these files set `file` as in [Download and check](docs/portable.md#download-and-check), then run
`gh attestation verify "$file" --repo BackendCat/keepmounts --source-ref refs/tags/v0.2.4 --signer-workflow BackendCat/keepmounts/.github/workflows/unproved.yml`.

### Proved build

These lines download the program and print the example without Docker. A successful `--demo` exits with 0. A real refusal exits with 78.

<!-- script -->
```bash
curl -fsSLO "https://github.com/BackendCat/keepmounts/releases/download/v0.2.4/keepmounts-0.2.4-linux-x86_64.tar.gz{,.sha256}" &&
  sha256sum --check --quiet keepmounts-0.2.4-linux-x86_64.tar.gz.sha256 &&
  tar -xzf keepmounts-0.2.4-linux-x86_64.tar.gz &&
  ./keepmounts-0.2.4-linux-x86_64/keepmounts --demo
```

Then put it where your scripts find it:

```bash
sudo install keepmounts-0.2.4-linux-x86_64/keepmounts /usr/local/bin/
```

## In an update script

Write `keepmounts` in front of `docker compose up`, and leave the rest of the command as it is:

```bash
for project in /srv/*/; do
  cd "$project" && docker compose pull --quiet && keepmounts docker compose up -d
done
```

If nothing is wrong, `keepmounts` prints nothing and Compose takes its place, with the same arguments, signals and exit status. Otherwise it prints the reason to standard error and ends with status 78. That project stays as it is, and the loop goes on.

- `keepmounts --check docker compose up -d` only looks. It never starts anything.
- `keepmounts --override docker compose up -d` prints the reasons and starts anyway. Use it by hand, for a change that you want, and never in a script.
- At the first start of a service there is nothing to compare. It prints which volumes and folders will be new, and starts.

Before you load data into a new Postgres, run `docker compose pull` and `keepmounts --check docker compose up`. A note tells you if the database would not be on your volume, for example with PostgreSQL 18 and a volume at the path of 17. It does not stop the start. [Where the images keep their data](docs/usage.md#first-start).

Do not run `docker compose down` before `up` in a script. It removes the containers, and they are the record of where the data was.

## What it finds

- The project, a service or a volume has another name. This includes a renamed folder with a service that uses `build:` without `image:`.
- A folder is missing, for example because a disk is not mounted, and Docker would make an empty one.
- A new image keeps its data elsewhere. The PostgreSQL 18 image does so, and Uptime Kuma 2 no longer declares its volume.
- A new mount hides a part of the old data.
- A config or secret file would hide data in a volume or block its mount.
- An unnamed volume would be left behind.

## Guarantees

The comparison is written in Rattle, a Rust-like language whose compiler checks proofs. It is a research preview. In a build with proofs, the comparison accepts exactly when each checked folder, and every path below it, has the same storage before and after.

The proof does not cover the part in Python, which reads the answers of Docker and Compose. That part is [tested](docs/guarantees.md) with real containers: 36 everyday changes, 200 random ones, and the updates of 34 public images. Of those images, only the two named above were stopped.

## Limits

- On one Linux builder a preview of 100 services with one volume each took 0.86 seconds and 25 MiB. A local script replayed the Docker replies. A live server can take longer.
- It compares places, not contents. It cannot tell whether a database can read its old files.
- It knows the `VOLUME` lines of an image and `PGDATA`. If an application moves its data in another way, it does not notice.
- For host bind mounts on Linux, run it as root, or it cannot see that a folder was replaced by another one with the same name, or that a disk is missing below an empty mount point.
- It checks only `up`. A file or an image can still change in the second between the check and the start.
- It refuses `up --build`, `--pull always` and `--yes`, and says what to run instead. `--yes` lets Compose delete a volume without asking.
- It stops at a service with more than 255 mounts, those that its image declares included.
- It cannot follow `volumes_from`. Host folders on a remote Docker cannot be checked.
- Podman is not supported. Docker Desktop and rootless Docker are not tested.

## Compared to

- **Backups** bring data back, also after a mistake that no check sees.
- **[compose-check](https://github.com/motsell/compose-check)** compares two Compose configurations. It needs no Docker, and looks at more than storage, such as images and startup order. Take it to plan a move to another server. It does not look at running containers.
- **`docker compose --dry-run up -d`** is part of Compose and shows which containers would be replaced. It does not say what happens to their data.
- **A fixed name**, `name: blog` at the top of the Compose file, prevents the mistake in the example without any tool.

## Documentation

- [Command guide](docs/usage.md): each option, and what to do after a stop
- [Guarantees](docs/guarantees.md): what is proved, and what is only tested
- [Contributing](CONTRIBUTING.md): how to build it and repeat the tests

## License

[MIT](LICENSE).

AI agents (Claude and Codex) wrote the code, the proofs and the texts. [docs/guarantees.md](docs/guarantees.md) says what is proved, what is tested and what is trusted.
