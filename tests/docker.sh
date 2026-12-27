#!/bin/bash
# Run in a disposable directory on a test daemon with the night-mounts- prefix reserved.
set -euo pipefail
tests=$(cd "$(dirname "$0")" && pwd)
tool=$(realpath "$1")
mkdir image pairs deployments losses layouts history everyday updates
gcc -static -Os -Wall -Werror -s "$tests/marker.c" -o image/marker
tar -C image -cf image.tar .
archive=$PWD/image.tar
TEST_KEEPMOUNTS="$tool" python3 "$tests/test_command.py"
image_name=
cleanup() {
  if [[ -n $image_name ]]; then
    docker image rm "$image_name"
  fi
}
trap cleanup EXIT
import_marker() {
  local name=$1
  local answer
  if answer=$(docker image inspect "$name" --format '{{.Id}}' 2>&1) || [[ $answer != *"No such image"* ]]; then
    echo "Cannot reserve $name" >&2
    exit 1
  fi
  docker image import -c 'ENTRYPOINT ["/marker"]' image.tar "$name"
  image_name=$name
}

python3 -I "$tests/after_down.py" "$tool" "$archive"
import_marker night-mounts-judge:v1
(
  cd pairs
  python3 "$tests/judge.py" 500 > seen.jsonl
  test "$(wc -l < seen.jsonl)" = 500
  PYTHONPATH="$tool" python3 "$tests/replay.py" < seen.jsonl
)
cleanup
image_name=
import_marker night-mounts-live:v1
(cd everyday && python3 "$tests/everyday.py" "$tool")
(cd updates && python3 "$tests/updates.py" "$tool" "$archive")
(cd deployments && python3 "$tests/deploy.py" "$tool" 200)
(cd history && python3 "$tests/history.py" "$tool")
(cd losses && python3 "$tests/losses.py" "$tool" "$archive")
(cd layouts && python3 "$tests/public.py" "$tool" samples)
