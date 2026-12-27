"""Run from a new scratch directory with a verified locations executable."""
import os
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
FAULTS = [
    ("mac-bind", "keepmounts", 'if sys.platform == "darwin" and "bind" in kinds:', 'if False:'),
    ("mac-override", "keepmounts", 'except DesktopBind:', 'except InterruptedError:'),
    ("initial", "keepmounts", "if key not in opts.root:", "if False:"),
    ("initial-status", "keepmounts", 'print(f"{key}: first start, {note}", file=sys.stderr)', 'yield note'),
    ("initial-override", "keepmounts", 'path = (service.get("environment") or {}).get("PGDATA", pgdata(image))', 'path = pgdata(image)'),
    ("initial-parent", "keepmounts", 'if row and row.kind in ("bind", "volume"):', 'if row:'),
    ("initial-layer", "keepmounts", 'if row and row.kind in ("bind", "volume"):', 'if not row or row.kind in ("bind", "volume"):'),

    ("subpath", "storage.py", 'opts.get("Subpath", m.get("Subpath", ""))', '""'),
    ("exit", "keepmounts", "if warnings and not opts.override:", "if False:"),
    ("renew", "keepmounts", 'inherit = ours and not (opts.after_down or opts.command.has("-V", "--renew-anon-volumes"))',
     "inherit = ours"),
    ("image", "storage.py", "for path in volumes:", "for path in []:"),
    ("inode", "keepmounts", "if not os.path.samestat(host, seen):", "if False:"),
    ("discovery", "keepmounts", 'r.kind == "volume" or (r.kind == "bind" and not system(r))', 'r.kind == "bind"'),
    ("check", "keepmounts", "    if opts.only_check:\n        return 0\n", ""),
    ("handover", "keepmounts", "opts.command.words[0], opts.command.words)",
     "opts.command.words[0], opts.command.compose + opts.command.tail)"),
    ("replica", "keepmounts", "for current in found:\n        yield from compare_one", "for current in found[:1]:\n        yield from compare_one"),
    ("pull", "keepmounts", '"never", "build"),', '"never", "build", "always"),'),
    ("fewer", "keepmounts", "if len(found) > count:", "if False:"),
    ("value", "command.py", "value = words.pop(0)", "value = words[0]"),
    ("moved", "keepmounts", "or not gone(source) or empty(place)", ""),
    ("rename", "keepmounts", "elif project == named_after and gone(home):", "elif False:"),
    ("build-name", "keepmounts", "or built and (", "or False and ("),
    ("from-stopped", "keepmounts", 'if current["State"]["Running"] is not False:', "if True:"),
    ("slash", "storage.py", "known = path == path_text(target)", "known = True"),
    ("secret", "storage.py", "r.target not in files", "True"),
    ("inline", "storage.py", 'if not any(source.get(kind)', 'if True or not any(source.get(kind)'),
    ("volume-file", "storage.py", 'r.kind == "bind" and r.target in targets', 'r.target in targets'),
    ("many", "storage.py", "require(len(entries) < MOST_ROWS,", "require(True,"),
    ("many-allowed", "storage.py", "len(entries) < MOST_ROWS", "len(entries) < MOST_ROWS - 1"),
    ("many-off-by-one", "storage.py", "len(entries) < MOST_ROWS", "len(entries) <= MOST_ROWS"),
    ("many-of-the-image", "storage.py", "len(entries) < MOST_ROWS", "len(volumes) < MOST_ROWS"),
    ("unknown", "keepmounts", "issues = [str(error)]", "issues = []"),
    ("signal", "keepmounts", "signal.signal(signal.SIGPIPE, signal.SIG_DFL)", "pass"),
    ("interrupt", "keepmounts", "signal.signal(signal.SIGINT, signal.SIG_DFL)",
     "signal.signal(signal.SIGINT, lambda *_: sys.exit(130))"),
    ("unreadable", "keepmounts", 'print("keepmounts:", error, file=sys.stderr)\n    except subprocess',
     'print("keepmounts:", error, file=sys.stderr)\n        sys.exit(0)\n    except subprocess'),
    ("backup-job", "keepmounts", "if not starts_postgres(service, image):", "if False:"),
]


RECORD_FAULTS = [
    ("overwrite", "storage.py", "os.link(tmp, path)", "Path(path).write_bytes(raw)"),
    ("checksum", "storage.py", "raw == record_bytes(data)", "True"),
    ("bind-list", "keepmounts", "check_bind_specs(current, rows)", "pass"),
    ("racing-save", "keepmounts", "ids == sorted(container_ids(project=project))", "True"),
    ("server", "keepmounts", 'engine_id() == data["engine"]', "True"),
    ("reused", "keepmounts", "facts != actual[name]", "False"),
    ("undated", "keepmounts", 'require(dated(facts),', 'require(True,'),
    ("saved-anonymous", "command.py", "opts.after_down = True", "opts.after_down = False"),
    ("saved-config", "storage.py", "targets[r.target] == path_text(r.offset)", "True"),
    ("saved-status", "keepmounts", "return STOP if warnings else 0", "return 0"),
    ("clue-status", "keepmounts", "volume_clues(opts)\n        return STOP", "volume_clues(opts)\n        return 0"),
]


def run(folder):
    env = os.environ.copy()
    env.setdefault("KEEPMOUNTS_CORE", str(ROOT / ".cache" / "locations"))
    return subprocess.run(["python3", "-m", "unittest", "discover", "-s", "tests"],
                          cwd=folder, capture_output=True, text=True, timeout=30, env=env)


def try_faults(faults, tests):
    for name, filename, before, after in faults:
        folder = Path("mutation-" + name)
        folder.mkdir()
        for src in ("keepmounts", "command.py", "storage.py"):
            shutil.copy(ROOT / src, folder / src)
        (folder / "tests").mkdir()
        for src in tests:
            shutil.copy(ROOT / "tests" / src, folder / "tests")

        target = folder / filename
        text = target.read_text()
        if text.count(before) != 1:
            raise ValueError("stale mutation " + name)
        target.write_text(text.replace(before, after))
        call = run(folder)
        failures = [line.split()[1] for line in call.stderr.splitlines() if line.startswith(("FAIL:", "ERROR:"))]
        if call.returncode != 1 or not failures:
            raise RuntimeError((name, call.stderr))
        print(name, failures)


if __name__ == "__main__":
    run(ROOT).check_returncode()
    try_faults(FAULTS, ("test_preview.py", "test_command.py"))
    try_faults(RECORD_FAULTS, ("test_record.py",))
