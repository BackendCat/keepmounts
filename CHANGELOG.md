# Changes

## Unreleased

- Record the mounts of a Compose project before removing its containers with `keepmounts --save FILE docker compose`. The file contains metadata. Keep separate backups of the data.
- Use `--saved FILE` before a Compose up command to check against a record after removal. The check never starts Compose up. A changed or missing storage location, or an incomplete comparison, gives 78.
- After removal without a record, `--volumes` lists clues and returns 78. It cannot identify the previous attachment. Add `--sizes` to request daemon-wide disk usage.

## 0.2.5 - 2026-12-27

- Warn when removing an orphan would leave a volume behind, even if the other services still exist.
- Warn when an updated image declares its first volume over the old container filesystem.
- Reject invalid `--root` paths even on first starts and with `--override`. The rescue command protects an existing `saved.tar`.
- Restore packaging for macOS, ARM Linux and older PCs. The same Python code runs in every archive. On a Mac, bind mounts stop the check even with `--override`, including on first starts and when removing orphans.

## 0.2.4 - 2026-12-26

- No longer stop for a config or secret with `content` or `environment` inside a volume. Compose mounts nothing for it, so 0.2.2 and 0.2.3 stopped every update of such a service.

## 0.2.3 - 2026-12-26

- Stop after a project folder rename even when Compose named the built image after the folder. Show how to keep the old project name even if the new image is missing.
- Accept a stopped `docker run` container with `--from` when the storage checks pass. A running container still blocks the update.

## 0.2.2 - 2026-12-26

- Stop if a new config or secret would hide all or part of a live volume, including an anonymous volume, or block its mount.

## 0.2.1 - 2026-12-26

- Add optional unproved archives for Apple silicon, Intel Macs, ARM64 Linux
  and older x86-64 Linux processors. See [installation](docs/portable.md).
- The proved x86-64 Linux archive ships independently.

- Stop at a service with more than 255 mounts also if no old data has to be compared. An image that declares 12,000 volumes took 19 seconds.
- Look for a repeated name in an answer of Docker or Compose in time in proportion to its size.

## 0.2.0

- On the first start of Postgres, say when its data folder (`PGDATA`) is on no named volume or host folder. It needs the image to be here. The note goes to standard error and changes neither the exit status nor the command for Compose.
- Ctrl-C during the check prints no traceback. As before, it also ends a loop around the command.

## 0.1.0

First release.

- Compare the mounts of the existing containers with those that `docker compose up` would make, and start Compose only if the storage is
  the same.
- Stop at renamed projects, services and volumes, missing or replaced folders, images that keep their data elsewhere, and mounts that hide
  old data. Print the lines that bring the old storage back.
- One file for x86-64 Linux, for Compose 2.17 and later.
