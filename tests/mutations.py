"""Run from a new scratch directory with a verified locations executable."""
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FAULTS = [
    ("subpath", "storage.py", 'opts.get("Subpath", m.get("Subpath", ""))', '""'),
    ("exit", "keepmounts", "if warnings and not opts.override:", "if False:"),
    ("renew", "keepmounts", "if previous == project and not opts.renew else []", "if previous == project else []"),
    ("image", "storage.py", "for path in volumes:", "for path in []:"),
    ("inode", "keepmounts", "if not os.path.samestat(host, live):", "if False:"),
    ("discovery", "keepmounts", 'r.kind in ("volume", "bind")}', 'r.kind == "bind"}'),
]


def run(folder):
    env = os.environ.copy()
    env.setdefault("MOUNTTRACE_CORE", str(ROOT / ".cache" / "locations"))
    return subprocess.run(["python3", "-m", "unittest", "discover", "-s", "tests"],
                          cwd=folder, capture_output=True, text=True, timeout=30, env=env)


def main():
    run(ROOT).check_returncode()
    for name, filename, before, after in FAULTS:
        folder = Path("mutation-" + name)
        folder.mkdir()
        for src in ("keepmounts", "storage.py"):
            shutil.copy(ROOT / src, folder / src)
        (folder / "tests").mkdir()
        shutil.copy(ROOT / "tests/test_preview.py", folder / "tests")

        target = folder / filename
        text = target.read_text()
        if text.count(before) != 1:
            raise ValueError("stale mutation " + name)
        target.write_text(text.replace(before, after))
        call = run(folder)
        failures = [line.split()[1] for line in call.stderr.splitlines() if line.startswith("FAIL:")]
        if call.returncode != 1 or not failures:
            raise RuntimeError((name, call.stderr))
        print(name, failures)


if __name__ == "__main__":
    main()
