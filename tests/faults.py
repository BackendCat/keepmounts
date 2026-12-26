"""Build each isolated mutant with the same proof obligations as the original."""
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
FAULTS = {
    "old": ("&& checks(before, after, before)", "&& true"),
    "new": ("&& checks(before, after, after)", "&& true"),
    "offset": ("inherited.push(*name)", "inherited.push(0)"),
    "scope": ("Vec::new(), resolve(rows, root)", "Vec::new(), Vec::new()"),
    "pair": ("&scope(after, &pair.1)", "&scope(after, &pair.0)"),
    "tail": ("&& all_roots(before, after, rest)", "&& true"),
}


def main(command):
    for name, (before, after) in FAULTS.items():
        folder = Path("proof-" + name).resolve()
        shutil.copytree(ROOT, folder, ignore=shutil.ignore_patterns(
            ".cache", ".git", "bazel-*", ".scratch", "__pycache__"))
        if not command or command[0] == "bazel":
            (folder / ".cache").mkdir()
            (folder / ".cache/upstream").symlink_to((ROOT / ".cache/upstream").resolve())
        source = folder / "src/lib.rt"
        text = source.read_text()
        if text.count(before) != 1:
            raise ValueError(name)
        source.write_text(text.replace(before, after))

        args = [arg.replace("{folder}", str(folder)) for arg in command]
        call = subprocess.run(args, cwd=folder, capture_output=True, text=True, timeout=180)
        log = call.stdout + call.stderr
        (folder.parent / (name + ".log")).write_text(log)
        goal = "loop-row-init" if name == "scope" else "returns"
        hits = [line.strip() for line in log.splitlines() if line.strip().startswith("goal " + goal)]
        if not call.returncode or not hits:
            raise RuntimeError(log[-1500:])
        print(name, hits[0].split(" : ")[0], flush=True)


if __name__ == "__main__":
    main(sys.argv[1:] or ["bazel", "build", "//:mounts"])
