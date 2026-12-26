# keepmounts

Stop Docker Compose before a replacement loses sight of a running service's data.

[![Rattle 3237c14](https://img.shields.io/badge/Rattle-3237c14-blue)](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) [![Linux x86-64](https://img.shields.io/badge/Linux-x86--64-blue)](#install) [![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Put `keepmounts docker compose up -d` in your update script while the
old containers still run. On success only Compose speaks. A warning
stops the command before `up` and gives you the old location.

One file for Linux x86-64 with Python 3.10+. The [example](#example)
takes under a minute with the release files. Deployment needs local
Docker, Compose 5.8 and one running replica per service.

## Example

A project rename changes the database volume from old_db to new_db.
Try the comparison in an empty directory. The demo runs offline after
download and leaves Docker alone.

<!-- script -->
```bash
curl -fsSLO https://github.com/BackendCat/keepmounts/releases/download/v0.1.0/keepmounts-0.1.0-linux-x86_64.tar.gz
curl -fsSLO https://github.com/BackendCat/keepmounts/releases/download/v0.1.0/keepmounts-0.1.0-linux-x86_64.tar.gz.sha256
sha256sum --check --status keepmounts-0.1.0-linux-x86_64.tar.gz.sha256
tar -xzf keepmounts-0.1.0-linux-x86_64.tar.gz
./keepmounts-0.1.0-linux-x86_64/keepmounts --demo
```

<!-- output -->
```text
db: /data could start EMPTY. Old storage is volume old_db. New storage is volume new_db.
  Keep the old name under top-level volumes
  "db":
    external: true
    name: "old_db"
```

Check who else uses that volume before merging the suggested lines.
Never attach two database writers. If both copies have received writes,
preserve both before choosing which to use.

## Install

After the example, with `$HOME/.local/bin` on your PATH, run

```bash
install -Dm755 keepmounts-0.1.0-linux-x86_64/keepmounts "$HOME/.local/bin/keepmounts"
```

The program needs /usr/bin/python3, /proc and executable memfd support.
Rattle is a language with checked proofs. Its compiled checker is inside
the file. Only source builds need the compiler.

## Update an existing project

Use trusted files in the deployment directory. For latest tags, pull
first and prevent another pull between inspection and replacement.

```bash
docker compose pull && keepmounts docker compose up -d --pull never
```

Use `--check` before `docker` for a quiet preview. A stop returns 78
and prints to stderr. Option syntax errors can return 2. Once started,
Docker's own exit status passes through, even 78. `--override` runs
despite service warnings. Leave it out of scheduled jobs.

Each running bind, volume and image VOLUME gets checked automatically,
including nested paths. A new image declaration or changed PGDATA can
also trigger a warning. `--root db=/data` restricts that service to one
tree. Other data in that service can then go unchecked.

## Guarantees

In a build with proofs, the comparison accepts exactly when every
requested path and descendant has the same declared storage location
in both [plans](docs/guarantees.md). A mistake reading Docker metadata
can still leave a mount out of a plan.

## Limits

A matching host path must exist. When Linux denies access to the running
mount, a replaced folder under that name can go undetected. A check
cannot see contents, verify migrations or stop another deployment.
Keep backups. Use `docker compose --dry-run` for planned actions and
[compose-check](https://github.com/motsell/compose-check) for a broader
review of two saved configurations.

## Documentation

- [Command guide](docs/usage.md) covers flags, image changes and recovery.
- [Guarantees](docs/guarantees.md) separates proof from Docker tests.
- [Contributing](CONTRIBUTING.md) explains the build and marker tests.

## License

[MIT](LICENSE). The archive includes third-party licenses.
