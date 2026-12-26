# Changes

## 0.1.0

First release.

- Compare the mounts of the existing containers with those that `docker compose up` would make, and start Compose only if the storage is
  the same.
- Stop at renamed projects, services and volumes, missing or replaced folders, images that keep their data elsewhere, and mounts that hide
  old data. Print the lines that bring the old storage back.
- One file for x86-64 Linux, for Compose 2.17 and later.
