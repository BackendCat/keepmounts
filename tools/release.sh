#!/bin/bash
# Package a binary from the proved build. Nothing is uploaded.
set -euo pipefail
cd "$(dirname "$0")/.."
version=$(sed -n 's/.*version = "\([^"]*\)".*/\1/p' MODULE.bazel)
grep -Fxq "VERSION = \"$version\"" command.py
if [[ -n $(git status --porcelain) ]]; then
  echo "Commit changes before making a release." >&2
  exit 1
fi
core=${1:-bazel-bin/cli/locations}
[[ $(file -bL "$core") == *static* ]]
name=keepmounts-$version-linux-x86_64
out=.scratch/release
mkdir -p "$out"
stage=$(mktemp -d "${TMPDIR:-.scratch}"/pack.XXXXXXXX)
mkdir "$stage/$name"
python3 tools/pack.py "$core" "$stage/$name/keepmounts"
tools/licenses.sh > "$stage/$name/LICENSES-OF-OTHERS.txt"
install -m 644 LICENSE README.md CONTRIBUTING.md CHANGELOG.md "$stage/$name/"
mkdir "$stage/$name/docs"
install -m 644 docs/guarantees.md docs/usage.md docs/portable.md "$stage/$name/docs/"
"$stage/$name/keepmounts" --demo | grep -q 'name: "blog_db"'
tar --sort=name --owner=0 --group=0 --numeric-owner --mtime="@$(git log -1 --format=%ct)" \
    -C "$stage" -cf - "$name" | gzip -n9 > "$stage/$name.tar.gz"
(cd "$stage" && sha256sum "$name.tar.gz" > "$name.tar.gz.sha256")
mv "$stage/$name.tar.gz" "$stage/$name.tar.gz.sha256" "$out/"
