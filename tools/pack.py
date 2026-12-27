"""Build one executable with an embedded, proved locations binary."""
from pathlib import Path
import sys
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]


def pack(core, output):
    with output.open("xb") as out:
        out.write(b"#!/usr/bin/python3 -I\n")
        with ZipFile(out, "w", compression=ZIP_DEFLATED) as bundle:
            for name, path in (("__main__.py", ROOT / "keepmounts"), ("command.py", ROOT / "command.py"),
                               ("storage.py", ROOT / "storage.py"), ("locations", core)):
                data = path.read_bytes()
                if name.endswith(".py"):
                    compile(data, name, "exec", dont_inherit=True)
                bundle.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
    output.chmod(0o755)


if __name__ == "__main__":
    pack(*map(Path, sys.argv[1:]))
