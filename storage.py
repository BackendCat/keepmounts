"""Translate Engine and Compose declarations to root-relative mount tables."""
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import re
import subprocess


class Unknown(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Unknown(reason)


def parts(path, absolute=True):
    require(isinstance(path, str) and path.startswith("/") == absolute, "expected a canonical path")
    require(not any(ord(c) < 32 or ord(c) == 127 for c in path), "control character in path")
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
    doubt: str = ""

    def at(self, path):
        return replace(self, target=path, offset=self.offset + path[len(self.target):])

    def location(self):
        return ((self.kind, self.name), *self.offset)

    def show(self):
        if self.kind == "bind":
            return "host " + path_text(self.offset)
        return f"{self.kind} {self.name}{path_text(self.offset)}"


def table(rows):
    entries = {}
    for row in rows:
        require(row.target not in entries, "duplicate mount target")
        entries[row.target] = row
    return entries


def covering(rows, path):
    return max((r for r in rows if below(path, r.target)), key=lambda r: len(r.target), default=None)


def scope(rows, root, side):
    ancestor = covering(rows, root)
    base = ancestor.at(root) if ancestor else Mount(root, "layer", side)
    scoped = [replace(base, target=())]
    scoped.extend(replace(r, target=r.target[len(root):]) for r in rows
                  if r.target != root and below(r.target, root))
    require(len(scoped) <= 256, "too many mount targets")
    return scoped


def compare(before, after):
    """No fallback verdict if the binary is absent or its reply is inconsistent."""
    symbols = {}

    def encode(tokens):
        return "/".join(str(symbols.setdefault(token, len(symbols))) for token in tokens)

    def arguments(rows):
        return [arg for r in rows for arg in (encode(reversed(r.target)), encode(r.location()))]

    binary = os.environ.get("MOUNTTRACE_CORE", Path(__file__).resolve().parent / ".cache" / "locations")
    call = subprocess.run([binary, *arguments(before), "--", *arguments(after)],
                          capture_output=True, text=True, timeout=12)
    if call.returncode == 0 and call.stdout == "same\n":
        return None
    changed = re.fullmatch(r"changed ([0-9]+)\n", call.stdout)
    require(call.returncode == 1 and changed, "checker failed")
    index = int(changed[1])
    require(index < len(before) + len(after), "bad witness")
    target = (before + after)[index].target
    old = covering(before, target).at(target)
    new = covering(after, target).at(target)
    require(old.location() != new.location(), "witness disagrees with plan")
    return target, old, new


def volume(target, name, offset, key, driver, options):
    reason = "" if driver == "local" and not options else "driver or volume options need inspection"
    return Mount(target, "volume", identifier(name), parts(offset, False), key, reason)


def bind(target, source):
    return Mount(target, "bind", "", parts(source), doubt="host links and mount identity unknown")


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
        if kind == "volume":
            opts = detail.get(target, {}).get("VolumeOptions") or {}
            offset = opts.get("Subpath", m.get("Subpath", ""))
            require(offset == m.get("Subpath", offset), "conflicting subpaths")
            row = volume(target, m["Name"], offset, "", m["Driver"], None)
        elif kind == "bind":
            row = bind(target, m["Source"])
        elif kind == "tmpfs":
            row = Mount(target, "tmpfs", "old")
        else:
            raise Unknown("unsupported live mount")
        rows.append(row)
    entries = table(rows)
    for path in host.get("Tmpfs") or {}:
        target = parts(path)
        if target in entries:
            require(entries[target].kind == "tmpfs", "conflicting tmpfs")
        entries[target] = Mount(target, "tmpfs", "old")
    require(detail.keys() <= entries.keys(), "incomplete live mount list")
    return list(entries.values())


def planned_rows(config, service, image, inherited):
    require(not any(service.get(k) for k in ("volumes_from", "secrets", "configs", "use_api_socket")),
            "additional mounts need inspection")
    previous = table(inherited)

    def anonymous(target):
        old = previous.get(target)
        if old and old.kind in ("volume", "bind"):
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
                definition = config["volumes"][key]
                offset = m.get("volume", {}).get("subpath", "")
                row = volume(target, definition["name"], offset, identifier(key),
                             definition.get("driver") or "local", definition.get("driver_opts"))
        elif kind == "bind":
            row = bind(target, m["source"])
        elif kind == "tmpfs":
            row = Mount(target, "tmpfs", "fresh")
        else:
            raise Unknown("unsupported planned mount")
        rows.append(row)
    for item in service.get("tmpfs", []):
        rows.append(Mount(parts(item.split(":", 1)[0]), "tmpfs", "fresh"))
    entries = table(rows)
    for path in image.get("Volumes") or {}:
        target = parts(path)
        entries.setdefault(target, anonymous(target))
    return list(entries.values())


def unique(items):
    obj = {}
    for key, value in items:
        require(key not in obj, "duplicate JSON key")
        obj[key] = value
    return obj


def read_json(raw):
    require(len(raw) <= 16 * 1024 * 1024, "JSON too large")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: require(False, "invalid JSON"))
