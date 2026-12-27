# keepmounts

Renaming a project or upgrading PostgreSQL can start an empty database.<br>
keepmounts checks storage against the existing containers and stops `docker compose up` if it finds a change.

[![Rattle at commit 3237c14](https://img.shields.io/badge/Rattle-3237c14-5cc8b8)](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56)
[![Linux and macOS](https://img.shields.io/badge/platform-Linux%20%7C%20macOS-e9a93c)](#install)
[![license: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Use Docker CLI, Compose 2.17+ and Python 3.10+. On a Mac, host bind mounts stop the check even with `--override`.

## Example

Rename `blog` to `notes` and Compose looks for a new volume. Try the [demo](#install) without Docker.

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

A refusal gives 78 and leaves that project alone. The loop tries the rest and exits 1 on any failure.

- `--check` checks without starting services.
- `--override` accepts service warnings, including pull warnings. Use only by hand.
- [First starts](docs/usage.md#first-start) can warn about missing paths, new named volumes and misplaced Postgres data without stopping.

## Before and after `docker compose down`

For routine updates, skip `down`. It removes the containers that record the mounts.
If removal is necessary, use the [deploy hook](docs/usage.md#before-down) in the
[source build](CONTRIBUTING.md). These options are unreleased.

- Before removal, `keepmounts --save before.json docker compose -p blog` writes a new private file. Stop on failure.
- Afterwards, `keepmounts --saved before.json docker compose -p blog up -d` checks the plan without starting it. A change or uncertainty gives 78.
- No record? `keepmounts --volumes --project blog` lists [clues](docs/usage.md#down-already-ran-and-there-is-no-record) and returns 78. Even one match cannot identify the old attachment. Do not attach it on a guess.

Check the recorded date. Names and creation times can recur. Keep data backups.

## Guarantees

In a proved build the comparison accepts exactly when each checked folder and every path below it have the same storage in both mount lists.
Rattle is a Rust-like research language whose compiler checks proofs.

The proof assumes the [specification](specs/Lib.antt). The proof would still pass if the Docker reader missed a mount.
Reading Docker replies, selecting paths and handling records are [tested separately](docs/guarantees.md). Tests cover 36 everyday changes, 200 random updates and 34 image updates with stand-ins.

## Limits

- A preview of 100 services with one volume each took 0.86 seconds and 25 MiB on one Linux builder with recorded Docker replies. A live server can take longer.
- The check compares locations. Verify backups and database compatibility separately. Application moves outside `VOLUME` and `PGDATA` can go unnoticed.
- Linux bind checks need root to detect a disk or folder replaced under a running container. Remote host folders cannot be checked.
- Files and images can change after checking. `--build` and `--yes` are refused. With an existing container, so are `--pull always` and over 255 mounts.
- `volumes_from` and Podman are unsupported. Docker Desktop and rootless Docker are untested.
- Unproved builds lack the compiler proof. Memory can run out.

## Compared to

- Top-level `name: blog` survives a folder rename unless `COMPOSE_PROJECT_NAME` or `-p` overrides it.
- [compose-check](https://github.com/motsell/compose-check) compares two configurations offline, including images and startup order.
- [docker-compose-doctor](https://github.com/rhirwa/docker-compose-doctor) suggests former project names from surviving volumes.
- `docker compose --dry-run up -d` previews replacements. It skips storage comparisons.

## Documentation

- The [command guide](docs/usage.md) covers [what it finds](docs/usage.md#what-it-finds), each option and what to do after a stop.
- [Guarantees](docs/guarantees.md) lists proofs, tests and assumptions.
- [Contributing](CONTRIBUTING.md) explains how to build and repeat the tests.

## License

[MIT](LICENSE).

AI agents (Claude and Codex) wrote the code, the proofs and the texts. [docs/guarantees.md](docs/guarantees.md) says what is proved, what is tested and what is trusted.
