"""Indexed accesses kept separate by effective CPU mapping and backing store."""

from collections import defaultdict
from itertools import groupby
from math import gcd

from awhbitahl import banked


def space(machine, bank, addr, store=False):
    """Backing store of a CPU bus operand, including RAM under ROM."""
    if addr < 2:
        return "port"
    if banked.window(machine.io, bank, addr):
        return "io"
    if not store and banked.window(machine.roms, bank, addr):
        return "rom"
    return "ram"


def indexed(facts, machine):
    """Exact runs by site and base, split at holes, wraps and mapping boundaries."""
    groups = defaultdict(set)
    for (pc, store, bank, slot, addr), pairs in (facts.bank_bases or {}).items():
        region = space(machine, bank, addr, store)
        for base, index in pairs:
            groups[bank, pc, store, slot, base, region].add((addr, index))
    for key, hits in sorted(groups.items()):
        bank, pc, store, slot, base, region = key
        points = sorted(hits)
        stride = gcd(*(b[0] - a[0] for a, b in zip(points, points[1:]))) or 1
        for _, group in groupby(
            enumerate(points), lambda p, stride=stride: p[1][0] - p[0] * stride
        ):
            run = [pair for _, pair in group]
            yield {
                "bank": bank,
                "pc": pc,
                "store": store,
                "slot": slot,
                "base": base,
                "space": region,
                "start": run[0][0],
                "end": run[-1][0] + 1,
                "stride": stride,
                "indices": [i for _, i in run],
            }


def presentation(rows, fetched):
    """Only adjacent indexed RAM data bytes with identical supporting sites."""
    owners = defaultdict(set)
    for n, row in enumerate(rows):
        if row["space"] == "ram" and row["stride"] == 1 and len(row["indices"]) > 1:
            for a in range(row["start"], row["end"]):
                if a not in fetched:
                    owners[a].add(n)
    for _, group in groupby(enumerate(sorted(owners)), lambda p: (p[1] - p[0], owners[p[1]])):
        cells = [a for _, a in group]
        yield {"start": cells[0], "end": cells[-1] + 1, "stride": 1, "kind": "bytes", "high": None}
