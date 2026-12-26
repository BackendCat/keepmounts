"""Feed Docker trials back through the two different input readers."""
from collections import Counter
import json
import sys
from storage import below, compare, covering, live_rows, planned_rows

PROBES = [(), ("a",), ("a", "b"), ("c",), ("log",), ("ab",)]


def inspect(plan):
    rows, options = [], []
    for target, (kind, name, offset) in plan.items():
        rows.append(dict(Type=kind, Name=name, Source=name, Driver="local", Destination=target))
        options.append(dict(Target=target, VolumeOptions=dict(Subpath=offset)))
    return live_rows(dict(Mounts=rows, HostConfig=dict(Mounts=options)))


def config(plan):
    rows, volumes = [], {}
    for target, (kind, name, offset) in plan.items():
        rows.append(dict(type=kind, target=target, source=name, volume=dict(subpath=offset)))
        if kind == "volume":
            volumes[name] = dict(name=name)
    return planned_rows(dict(volumes=volumes), dict(volumes=rows), {}, [])


def check(lines):
    counts = Counter()
    for n, line in enumerate(lines):
        old, new, seen = json.loads(line)
        before = inspect(old)
        after = config(new)
        witness = compare(before, after, ("d",), ("d",))
        # Memory is empty after each start, so a marker there is gone and still no data was lost.
        memory = [all(covering(rows, ("d",) + suffix).kind == "tmpfs" for rows in (before, after)) for suffix in PROBES]
        seen = "".join("1" if both else bit for both, bit in zip(memory, seen, strict=True))
        if witness and witness[1].kind == witness[2].kind == "tmpfs":
            # A second tmpfs inside the first is reported, though nothing can be lost by it.
            counts["memory"] += 1
            continue
        if (witness is None) != (seen == "111111"):
            raise ValueError((n, old, new, seen, witness))
        for suffix, bit, both in zip(PROBES, seen, memory, strict=True):
            if both:
                continue
            path = ("d",) + suffix
            left = [r for r in before if below(path, r.target)]
            right = [r for r in after if below(path, r.target)]
            if (compare(left, right, path, path) is None) != (bit == "1"):
                raise ValueError(("wrong location", n, path, bit))
        if witness:
            if seen[PROBES.index(witness[0])] != "0":
                raise ValueError(("wrong witness", n, seen, witness))
        counts["changed" if witness else "same"] += 1
    print(counts)


if __name__ == "__main__":
    check(sys.stdin)
