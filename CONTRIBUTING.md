# Contributing

Use Linux x86-64, Bazelisk with the version in .bazelversion and Python
3.10 or newer. Set up Rattle at commit
3237c1496bb7566637d2bacf51c67d8c984d4e56 as in
[the build workflow](.github/workflows/proved.yml). The pinned action
installs the compiler and sources under .cache/upstream. For an existing
installation, point .cache/upstream at that checkout with a configured
rattle/user.bazelrc.

From a clean checkout with the toolchain in place, run

```bash
bazel build //...
bazel test //:mounts_test //third_party/coilson:coilson_test
cp bazel-bin/cli/locations .cache/locations
python3 -m unittest discover -s tests
tools/release.sh
(cd .scratch/release && sha256sum -c ./*.sha256)
```

The program in the checkout uses .cache/locations. A source-only
KEEPMOUNTS_CORE override can select a built binary by absolute path.
The proved Linux release uses its embedded binary. Optional archives
use the adjacent `locations` after checking its SHA-256 digest.

## Repeat the tests with Docker

On a disposable local daemon reserve the night-mounts- and night-keep-before-down- prefixes. Use
Compose 5.8.0, Engine with volume subpaths, GCC with static libc, curl,
and PyYAML 6.0.3. Leave enough free space for the tests (at least 5 GiB).
Start in the checkout. The Docker tests download pinned public Compose
files. Only locally compiled marker code runs in containers.

```bash
repo=$PWD
work=$(mktemp -d)
tar -xf .scratch/release/*.tar.gz -C "$work"
mkdir "$work/docker" "$work/adapter" "$work/proofs"
(cd "$work/docker" && "$repo/tests/docker.sh" "$work"/keepmounts-*/keepmounts)
(cd "$work/adapter" && python3 "$repo/tests/mutations.py")
(cd "$work/proofs" && python3 "$repo/tests/faults.py")
```

To repeat the saved mount cases alone, use
`python3 -I tests/after_down.py /absolute/path/to/keepmounts "$work/docker/image.tar"`.
This test uses a private temporary directory and unique container names.
It removes each container by name. A second container holds the anonymous
volume across removal. All test volumes and the marker image are removed.

The script compares 500 random pairs of containers and 200 random Compose updates with what the containers really see. It then makes the
everyday changes of `everyday.py`, updates the 34 public images of `updates.py`, and runs six losses and twenty public Compose files.
In some tests a stopped update is started anyway, to see the loss. The tests remove the Docker objects that they made. Temporary files stay
in the work directory.

To try another version of Compose, give `everyday.py` its standalone program, named `docker-compose`, as the second argument.

For an independent comparison, in a fresh directory with the synthetic
marker tar from the Docker tests, run
`python3 "$repo/tests/losses.py" "$work"/keepmounts-*/keepmounts "$work/docker/image.tar" /path/to/compose-check/bin/compose-check.mjs`.
Use Node 24 and [compose-check 0.2.1](https://github.com/motsell/compose-check/tree/7301f2da8190b1091fcbe3be0c7a010e85a7deac).
Compare the saved dry runs and review findings with their controls.
For the same comparison on the public files, run from a separate empty
directory. With the test prefix reserved, import the marker again with
`docker image import -c 'ENTRYPOINT ["/marker"]' "$work/docker/image.tar" night-mounts-live:v1`.
Remove that exact tag with `docker image rm night-mounts-live:v1` after running
`python3 "$repo/tests/public.py" "$work"/keepmounts-*/keepmounts samples /path/to/compose-check/bin/compose-check.mjs`.

Keep tests synthetic. Include the smallest input that shows the failure.
Never post real inspect output, environment files or deployment paths.
Update the guarantees page for any change in coverage. Check builds
with proofs enabled before proposing a change.
