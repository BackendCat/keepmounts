"""Feed Docker trials back through the two different input readers."""
from collections import Counter
import json
import sys
from storage import compare, live_rows, planned_rows, below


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
        if (witness is None) != (seen == "111111"):
            raise ValueError((n, old, new, seen, witness))
        probes = [(), ("a",), ("a", "b"), ("c",), ("log",), ("ab",)]
        for suffix, bit in zip(probes, seen, strict=True):
            path = ("d",) + suffix
            left = [r for r in before if below(path, r.target)]
            right = [r for r in after if below(path, r.target)]
            if (compare(left, right, path, path) is None) != (bit == "1"):
                raise ValueError(("wrong location", n, path, bit))
        if witness:
            if seen[probes.index(witness[0])] != "0":
                raise ValueError(("wrong witness", n, seen, witness))
        counts["changed" if witness else "same"] += 1
    print(counts)


if __name__ == "__main__":
    check(sys.stdin)
