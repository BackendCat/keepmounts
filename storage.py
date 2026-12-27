"""Translate Engine and Compose declarations to root-relative mount tables."""
from dataclasses import dataclass, replace
import hashlib
import json
import os
from pathlib import Path
import re
import signal
from stat import S_ISREG
import subprocess
import tempfile
import zipfile
from functools import cache


# With the container filesystem. An image is free to declare any number of volumes, and each is compared with all others.
MOST_ROWS = 256
MAX_INPUT = 16 * 1024 * 1024


class Unknown(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Unknown(reason)


def parts(path, absolute=True):
    require(isinstance(path, str) and path.startswith("/") == absolute, "expected a canonical path")
    require(path.isprintable(), "control character in path")
    if absolute:
        # Images may declare /data/, which Docker mounts at /data.
        path = "/" + re.sub("/+", "/", path).strip("/")
    if path == ("/" if absolute else ""):
        return ()
    names = tuple(path[int(absolute):].split("/"))
    require(len(names) <= 128 and not {"", ".", ".."}.intersection(names), "ambiguous or deep path")
    return names


def below(path, parent):
    return path[:len(parent)] == parent


def path_text(names):
    return "/" + "/".join(names)


def identifier(name):
    require(isinstance(name, str) and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name), "invalid name")
    return name


@dataclass(frozen=True)
class Mount:
    target: tuple
    kind: str
    name: str
    offset: tuple = ()
    key: str = ""
    create: bool = False

    def at(self, path):
        return replace(self, target=path, offset=self.offset + path[len(self.target):])

    def location(self):
        return (self.kind, self.name, *self.offset)

    def show(self):
        if self.kind == "bind":
            return "host " + path_text(self.offset)
        if self.kind == "volume":
            return "volume " + self.name + (path_text(self.offset) if self.offset else "")
        if self.kind == "project":
            if self.name == "blocked":
                return "a project file (config or secret) blocking a mount"
            return "a project file (config or secret)"
        if self.kind == "anonymous":
            return "a new anonymous volume"
        return "a new tmpfs" if self.kind == "tmpfs" else "the container filesystem"


def table(rows):
    entries = {}
    for row in rows:
        require(row.target not in entries, "duplicate mount target")
        entries[row.target] = row
    return entries


def covering(rows, path):
    return max((r for r in rows if below(path, r.target)), key=lambda r: len(r.target), default=None)


def rooted(rows, side):
    entries = table(rows)
    base = entries.pop((), Mount((), "layer", side))
    return [base, *entries.values()]


def relevant(rows, root):
    parent = covering(rows, root)
    return [r for r in rows if r is parent or below(r.target, root)]


@cache
def portable_digest():
    archive = getattr(__loader__, "archive", None)
    if not archive:
        return None
    with zipfile.ZipFile(archive) as bundle:
        if "locations" in bundle.namelist():
            return None
        require("locations.sha256" in bundle.namelist(), "missing locations checksum")
        return bundle.read("locations.sha256")


@cache
def executable():
    archive = getattr(__loader__, "archive", None)
    if not archive:
        default = Path(__file__).resolve().parent / ".cache" / "locations"
        return os.environ.get("KEEPMOUNTS_CORE", default), ()
    expected = portable_digest()
    if expected is not None:
        sibling = Path(archive).resolve().with_name("locations")
        require(hashlib.sha256(sibling.read_bytes()).hexdigest().encode() == expected,
                "install locations and keepmounts together from one archive")
        return sibling, ()
    # The proved Linux checker never lands in a shared directory.
    with zipfile.ZipFile(archive) as bundle:
        binary = bundle.read("locations")
    fd = os.memfd_create("keepmounts", os.MFD_CLOEXEC)
    with os.fdopen(fd, "wb", closefd=False) as out:
        out.write(binary)
    return f"/proc/self/fd/{fd}", (fd,)


def checker(mode, raw):
    require(len(raw) <= MAX_INPUT, "input exceeds 16 MiB, split the project")
    binary, descriptors = executable()
    call = subprocess.run([binary, mode], input=raw, capture_output=True, timeout=15, pass_fds=descriptors)
    if call.returncode == -signal.SIGILL:
        if portable_digest() is not None:
            raise Unknown("checker stopped on an illegal instruction")
        raise Unknown("this processor has no AVX2, which keepmounts needs")
    return call


def compare_all(oldrows, newrows, roots):
    before, after = rooted(oldrows, "old"), rooted(newrows, "new")

    def plan(rows):
        require(len(rows) <= MOST_ROWS, "too many mount targets, split the service")
        return [(r.target, r.location()) for r in rows]

    request = dict(roots=roots, before=plan(before), after=plan(after))
    call = checker("trees", json.dumps(request).encode())
    if call.returncode == 0 and call.stdout == b"same\n":
        return []
    require(call.returncode == 1 and call.stdout, "checker failed, check limits and installation")

    differences = []
    for line in dict.fromkeys(call.stdout.splitlines()):
        index, sep, raw = line.partition(b" ")
        suffix = json.loads(raw)
        require(sep and index.isdigit() and int(index) < len(roots) and isinstance(suffix, list)
                and all(isinstance(c, str) for c in suffix), "invalid witness")
        oldroot, newroot = roots[int(index)]
        oldpath, newpath = oldroot + tuple(suffix), newroot + tuple(suffix)
        old = covering(before, oldpath).at(oldpath)
        new = covering(after, newpath).at(newpath)
        require(old.location() != new.location(), "witness disagrees with plan")
        differences.append((oldroot, newroot, old, new))
    require(differences, "missing witness")
    return differences


def compare(oldrows, newrows, oldroot, newroot):
    changes = compare_all(oldrows, newrows, [(oldroot, newroot)])
    if changes:
        _, _, old, new = changes[0]
        return old.target[len(oldroot):], old, new


def volume(target, name, offset, key=""):
    # Docker never changes the driver or the options of a volume that exists, so its name is enough.
    return Mount(target, "volume", identifier(name), parts(offset, False), key)


def tmpfs(target):
    # It is empty after each start, also without an update. So one tmpfs counts as equal to another.
    return Mount(target, "tmpfs", "")


def bind(target, source, create=False):
    return Mount(target, "bind", "", parts(source), create=create)


def live_rows(container):
    host = container["HostConfig"]
    detail = {}
    for m in host.get("Mounts") or []:
        target = parts(m["Target"])
        require(target not in detail, "ambiguous inspect options")
        detail[target] = m
    rows = []
    for m in container["Mounts"]:
        target = parts(m["Destination"])
        kind = m["Type"]
        described = detail.get(target, {})
        require(described.get("Type", kind) == kind, "conflicting live mount types")
        if kind == "volume":
            require(described.get("Source") in (None, "", m["Name"]), "conflicting volume names")
            opts = described.get("VolumeOptions") or {}
            offset = opts.get("Subpath", m.get("Subpath", ""))
            require(offset == m.get("Subpath", offset), "conflicting subpaths")
            row = volume(target, m["Name"], offset)
        elif kind == "bind":
            row = bind(target, m["Source"])
        elif kind == "tmpfs":
            row = tmpfs(target)
        else:
            raise Unknown(f"cannot check a mount of type {kind} at {m['Destination']}")
        rows.append(row)
    entries = table(rows)
    for path in host.get("Tmpfs") or {}:
        target = parts(path)
        if target in entries:
            require(entries[target].kind == "tmpfs", "conflicting tmpfs")
        entries[target] = tmpfs(target)
    require(detail.keys() <= entries.keys(), "incomplete live mount list")
    return list(entries.values())


def check_bind_specs(current, rows):
    """HostConfig.Binds also carries volumes in Docker's short syntax."""
    entries = table(rows)
    for spec in current["HostConfig"].get("Binds") or []:
        fields = spec.split(":")
        if len(fields) > 1 and not fields[-1].startswith("/"):
            fields.pop()  # Mode.
        require(len(fields) in (1, 2), "ambiguous bind specification")
        row = entries.get(parts(fields[-1]))
        require(row and row.kind in ("bind", "volume"), "incomplete live mount list")
        if len(fields) == 2:
            source = path_text(row.offset) if row.kind == "bind" else row.name
            require(source == fields[0], "conflicting mount sources")


def data_mounts(current, config, service, image, inherit, compose, saved=False):
    """A planned project file can stand for a live file bind, never a volume."""
    targets, mounted = {}, set()
    for key, folder in (("secrets", "/run/secrets/"), ("configs", "/")):
        for item in service.get(key) or []:
            name = item.get("target") or item["source"]
            target = parts(name if name.startswith("/") else folder + name)
            source = (config.get(key) or {}).get(item["source"]) or {}
            targets[target] = source.get("file")
            # Compose writes these into the container, or refuses to create it. Nothing is mounted over data.
            if not any(source.get(kind) for kind in ("content", "environment", "external")):
                mounted.add(target)
    live = live_rows(current)
    # A bind where the service still declares a volume of its own is data, not an earlier project file.
    declared = {parts(m["target"]) for m in service.get("volumes", [])} - mounted
    files = {r.target for r in live if compose and r.kind == "bind" and r.target in targets and r.target not in declared}
    if saved:
        # A future file at this path is no evidence that the old bind was a config.
        files = {r.target for r in live if r.target in files and targets[r.target] == path_text(r.offset)}
    old = [r for r in live if r.target not in files]
    planned = planned_rows(config, service, image, old if inherit else [])
    # A file also blocks any mount below it. Compare the resulting tree at
    # the requested roots, including a volume that moves to another path.
    new = []
    blocked = set()
    for row in planned:
        parent = next((row.target[:i] for i in range(len(row.target)) if row.target[:i] in mounted), None)
        if parent is not None:
            blocked.add(parent)
        elif row.target not in mounted:
            new.append(row)
    data = {r.target for r in old + planned if r.kind == "volume" or (saved and r.kind == "bind")}
    for path in sorted(mounted):
        if path in blocked or any(path[:i] in data for i in range(len(path) + 1)):
            # A file already here still blocks a newly requested child mount.
            if path in files:
                old.append(Mount(path, "project", "file"))
            new.append(Mount(path, "project", "blocked" if path in blocked else "file"))
    return old, new


def planned_rows(config, service, image, inherited):
    for key in ("volumes_from", "use_api_socket"):
        require(not service.get(key), f"cannot follow {key}, check this service by hand")
    previous = table(inherited)

    def anonymous(target):
        old = previous.get(target)
        if old and old.kind == "tmpfs":
            return old
        if old:
            # Compose 5.8 inherits the source, dropping volume options.
            return replace(old, offset=() if old.kind == "volume" else old.offset)
        return Mount(target, "anonymous", "fresh")

    rows = []
    for m in service.get("volumes", []):
        target = parts(m["target"])
        kind = m["type"]
        if kind == "volume":
            key = m.get("source")
            if not key:
                row = anonymous(target)
            else:
                offset = m.get("volume", {}).get("subpath", "")
                row = volume(target, config["volumes"][key]["name"], offset, identifier(key))
        elif kind == "bind":
            options = m.get("bind")
            create = options is not None and options.get("create_host_path", True)
            row = bind(target, m["source"], create)
        elif kind == "tmpfs":
            # Compose takes the earlier volume here too, since a tmpfs has no source either.
            row = anonymous(target) if target in previous else tmpfs(target)
        else:
            raise Unknown(f"cannot check a mount of type {kind} at {m['target']}")
        rows.append(row)
    for item in service.get("tmpfs", []):
        rows.append(tmpfs(parts(item.split(":", 1)[0])))
    entries = table(rows)
    volumes = image.get("Volumes") or {}
    require(isinstance(volumes, dict), "invalid image volume list")
    for path in volumes:
        target = parts(path)
        # Compose finds the earlier volume only if the image spells the path as Docker does, so not for /data/.
        known = path == path_text(target)
        entries.setdefault(target, anonymous(target) if known else Mount(target, "anonymous", "fresh"))
    require(len(entries) < MOST_ROWS, "too many mount targets, split the service")
    return list(entries.values())


def read_json(raw, problem="invalid or duplicate Docker JSON, check docker compose config"):
    call = checker("metadata", raw if isinstance(raw, bytes) else raw.encode())
    require(call.returncode == 0, problem)
    return json.loads(call.stdout)


def mount_record(row):
    """Only fields live_rows needs. Do not keep driver options or Engine paths."""
    item = {"Type": row.kind, "Destination": path_text(row.target)}
    if row.kind == "volume":
        item.update(Name=row.name, Subpath="/".join(row.offset))
    elif row.kind == "bind":
        item["Source"] = path_text(row.offset)
    return item


def record_bytes(record):
    # A checksum catches a partial write or edit. The owner still has to trust the file.
    body = json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
    envelope = dict(record, sha256=hashlib.sha256(body).hexdigest())
    raw = (json.dumps(envelope, sort_keys=True, indent=2) + "\n").encode()
    require(len(raw) <= MAX_INPUT, "mount record exceeds 16 MiB")
    return raw


def publish(path, raw):
    """Only a complete private file may appear under the requested, unused name."""
    folder = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=".keepmounts-")
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
        try:
            os.link(tmp, path)
        except FileExistsError:
            raise Unknown(f"{path} already exists. Choose a new name for the mount record.") from None
    finally:
        os.unlink(tmp)
    directory = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def read_record(path):
    # Never wait on a pipe or read a device as a mount record.
    fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as src:
        info = os.fstat(fd)
        require(S_ISREG(info.st_mode) and info.st_size <= MAX_INPUT, "expected a regular file up to 16 MiB")
        raw = src.read(MAX_INPUT + 1)
    data = read_json(raw, "invalid or duplicate JSON in the mount record")
    require(isinstance(data, dict) and data.get("format") == "keepmounts/1", "unknown mount record format")
    data.pop("sha256", None)
    require(raw == record_bytes(data), "incomplete or changed mount record")
    return data
