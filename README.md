# mounttrace

Preview the storage a **replacement** would see. Run in the deployment
directory while the old service is running. Prefix a trusted command with
`./mounttrace`. It runs Compose config and exact Docker inspections. It
does not run up, pull, modify files or open a volume.

    ./mounttrace docker compose up -d
    ./mounttrace --from db=old-db-1 docker compose -p moved up -d db
    ./mounttrace --root app=/srv/files docker compose -f stack.yaml up -d
    ./mounttrace --root app=/old,/new --after-down docker compose up -d

A zero exit means the declared storage mapping agrees under the assumptions
below. One means a change, or a project change that can leave two writers.
Two means uncertainty or bad input. Read each service line. A line can
show a changed path and still return two. A message about an empty start
is a possibility. Inspect metadata cannot establish contents or last write.

Use trusted Compose files. Config may read environment files. Metadata
stays in memory. The program prints service, path and volume names. Keep
its output private. Review suggested YAML against the full project, especially
other services sharing a key. Preserve access modes and options. Do not
attach a second writer, remove old storage, or mistake a path edit for a
database upgrade. Preserve both histories if the replacement accepted writes.

## Inputs

Python 3.10+, Linux x86-64, Compose 5.8, single replica, one daemon.
Use a locally present, fixed image and the same environment and directory
for deployment. Provide the old container name if the inferred name changed.
An unknown predecessor stops that comparison. Service labels must match.
Use one --root per service, or rely on PGDATA in each container configuration.
Image VOLUME does not identify an application's chosen data folder.

Supports -f, -p, --project-directory, --profile and --env-file before up,
with separate values. Supports service selection, -d, --wait, --no-build,
--force-recreate and -V after up. No prediction of whether up will
recreate the container. A pull, tag change, second deployment or driver
reconfiguration can invalidate the preview.

A source-less target or image volume may inherit the old source at that
exact target on replacement. Explicit mounts supersede image defaults.
-V, a different project or --after-down models loss of the inheritance
link. Run --after-down before removing the predecessor. Plain down can leave
an anonymous volume on disk without reconnecting it. Down with -v can
delete storage and is outside this preview. External volumes must exist.

Ordinary local volumes use the exact engine name and subpath. This assumes
continuous identity under the name. No check of existence of directories,
copy-up, read access, links inside a container or volume, filesystem aliases,
device mounts or contents. A bind compares declared host paths and returns
uncertain even when unchanged. A host symlink or remounted filesystem may
point elsewhere. Drivers and local volume options need separate verification.
Fresh tmpfs and writable layers have distinct identities. Ambiguous paths,
implicit system mounts, extra mounts through configs, secrets or volumes_from,
multiple replicas, build and platform selection can yield unknown.

## Proof boundary

In `specs/Lib.antt`, `subtree` quantifies over two absolute roots and every
finite suffix. Targets use reversed component ids. A location is a storage
id followed by forward components. `resolve` extends the parent location
unless a matching target replaces it. `scoped` proves projection preserves
every location. `exact` reduces universal comparison to the root and both
sets of targets. The total functions in `src/lib.rt` implement those specs.

The Python adapter and Rattle argument and output handling are outside
that functional proof. The adapter rejects duplicate targets, interns
names jointly without hashing them into ids and inserts distinct writable
layers. A versioned invocation carries two roots and both complete plans.
The adapter cross-checks a changed witness before describing it.
Limits include 128 components per input path, 256 rows including the layer
per side and 16 MiB per JSON response. The OS argument limit also applies.

## Build and checks

Use a Rattle workspace with this module mapped as mounts. For a standalone
checkout point .cache/upstream at the upstream tree containing rattle.
Build @mounts//... and test @mounts//:mounts_test through the workspace.
Place the cli:locations executable in .cache/locations or set MOUNTTRACE_CORE
to its absolute path. No binary is tracked.

    python3 -m unittest discover -s tests

Run tests/mutations.py in a new empty directory. For the Docker judge, use
a fresh test directory on a disposable engine with the night-mounts-judge-
prefix reserved. Set M to this checkout's absolute path. The image tag
must be free. Commands use synthetic files and no container network.

    mkdir image
    gcc -static -Os -s "$M/tests/marker.c" -o image/marker
    tar -C image -cf image.tar .
    docker image import -c 'ENTRYPOINT ["/marker"]' image.tar night-mounts-judge:v1
    python3 "$M/tests/judge.py" 500 > seen.jsonl
    PYTHONPATH="$M" python3 "$M/tests/replay.py" < seen.jsonl
    docker image rm night-mounts-judge:v1

The judge removes its named containers and volumes. It leaves bind test
folders in the test directory. The optional second number to judge.py
resumes at that zero-based index in a fresh directory. Join the completed
rows in order. The generator probes every possible target in its grammar.
Replay reconstructs inspect and config shapes from the run arguments.
