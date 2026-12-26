# Command guide

Run in the project directory while the service is running. Use one
local Linux daemon and one running container per selected service.
Keep the project name stable. A new project might already have its own
running container under the predicted name. Check that it really is the
predecessor. The command does no discovery across projects.

    keepmounts [OPTIONS] docker compose [PROJECT OPTIONS] up [UP OPTIONS] [SERVICES...]

Use a local image named by digest or a specific tag with normal
pull-if-missing behavior. For a floating tag or a policy that can pull,
run `docker compose pull` first, then use `up --pull never`. A service
with `pull_policy: never` also works. Use the same project options for
both calls. A build or a platform choice needs a separate manual check.

## Choose a check

    keepmounts --check docker compose -f stack.yaml up -d
    keepmounts --from db=old-db-1 docker compose -p moved up -d db
    keepmounts --check --root app=/old,/new docker compose up -d app
    keepmounts --after-down docker compose up -d

- Default mode runs the supplied command on agreement. `--check` only
  previews. `--override` prints service warnings and then proceeds,
  even on missing predecessors or unverified storage. An invalid command,
  unreadable project or unsupported Compose version still stops the run.
- Use `--from SERVICE=CONTAINER` to identify the predecessor explicitly.
  Otherwise the name is container_name or PROJECT-SERVICE-1. Service
  labels must match. A different project always triggers a warning.
- `--root SERVICE=/PATH` replaces automatic discovery for that service.
  Use `/OLD,/NEW` to compare corresponding subtrees across a move.
  Give each option once per service. Narrowing can miss changes elsewhere.
- Run `--after-down` **before** removing anything. It only previews a
  replacement without inheritance. Plain down can leave an anonymous
  volume disconnected. Down with -v can delete storage. Avoid it.
- `--demo` compares two built-in plans. `--help` and `--version` also
  run without Docker.

Before up, use separate values for -p, --project-name, -f, --file,
--profile, --env-file and --project-directory. Use files on disk.
After up, supported options are -d, --detach, --wait, --no-build,
--force-recreate, --pull never, -V and --renew-anon-volumes. Compose
config selects services and their dependencies. Other flags may stop
the check. A stopped run returns 78. Once Docker starts, use its output
to distinguish its own errors, which can also return 78.

## Read a warning

1. Leave the predecessor running. Check its name and the old and new
   paths. A changed location could already contain files. Check backups
   and save both histories before redirecting writes.
2. For a project rename keep the old project name. For a changed volume
   name merge the suggested external name into the top-level volumes
   mapping after checking every service sharing the key. Preserve access
   modes and compatible options. Remove conflicting driver settings.
3. For a relative bind, verify its absolute source on the host. Restore
   the old path in the service's volumes. Long syntax with
   `bind: {create_host_path: false}` prevents silently creating a directory.
   A folder at the same name can be a different inode. If the running
   process sees the old one, preserve that data before stopping it.
4. A new child mount can hide part of the old tree. Check for newer files
   on the child before removing it. A different volume subpath can have
   the same effect.
5. If an image moves PGDATA or declares another VOLUME, follow its upgrade
   procedure. A mount edit cannot upgrade a database. A VOLUME alone
   cannot tell which directory the application uses.
6. Repeat the check with the same options. The program never edits YAML.

[Compose 5.8 inheritance](https://github.com/docker/compose/blob/v5.8.0/pkg/compose/create.go#L1202-L1277)
can reuse a live source at an exact image or source-less target during
replacement. Volume subpaths can drop out. Renewal breaks that link.
Explicit named sources take priority.

## Cases to check manually

Use ordinary local volumes without driver options. Inspect external names.
Review secrets, configs, volumes_from, system mounts, devices, remote
daemons, replicas, extra mounts and unsupported types separately.
Fresh tmpfs and container layers have distinct locations. Use canonical
absolute paths. Limits include 128 path components, 256 root pairs,
256 rows per side including the layer, and 16 MiB per checker input.
A metadata command has 30 seconds and a checker call has 15 seconds.
The final Docker command has no added time limit.
