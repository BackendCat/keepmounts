"""Build one executable with an embedded, proved locations binary."""
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def pack(core, output):
    with output.open("xb") as out:
        out.write(b"#!/usr/bin/python3 -I\n")
        with ZipFile(out, "w", compression=ZIP_DEFLATED) as bundle:
            bundle.write(ROOT / "keepmounts", "__main__.py")
            bundle.write(ROOT / "storage.py", "storage.py")
            bundle.write(core, "locations")
    output.chmod(0o755)


if __name__ == "__main__":
    pack(*map(Path, sys.argv[1:]))
