"""Presentation types from executed pointer constructions and VIC-II register snapshots."""

from collections import defaultdict

from cloudchaymber.flow.graph import LEN
from cloudchaymber.masks import mask

from .extents import observed


def _chain(pc, facts, mem, pred, written, length):
    """A linear sequence with no other entry after the first instruction."""
    path = []
    for _ in range(length):
        op = mem[pc]
        end = pc + int(LEN[op])
        if path and pred[pc] != {path[-1]}:
            return None
        if (
            pc not in facts.executed
            or end > len(mem)
            or written.intersection(range(pc, end))
            or set((facts.fetches or {}).get(pc, ())) != {op}
        ):
            return None
        path.append(pc)
        pc = end & 65535
    return path


def _offsets(facts, mem, pc, store=False):
    base = mem[pc + 1] | mem[pc + 2] << 8
    return base, {a - base for a in facts.accesses.get((pc, store), ())}


def _pair(path, facts, mem):
    """LDA indexed pairs feeding a zero-page indirect access or an RTS frame."""
    a, first, b, second, use = path
    if mem[a] != mem[b]:
        return None
    ops = mem[first], mem[second], mem[use]
    if ops == (0x48, 0x48, 0x60):
        return b, a, "RTS"
    if ops[:2] == (0x85, 0x85) and mem[use] in (0xB1, 0x91, 0x6C):
        ptr = mem[use + 1]
        if mem[use] == 0x6C and mem[use + 2]:
            return None
        stores = (facts.accesses.get((p, True), ()) for p in (first, second))
        if 2 <= ptr < 255 and all(set(s) == {v} for s, v in zip(stores, (ptr, ptr + 1))):
            return a, b, "JMP" if mem[use] == 0x6C else f"(${ptr:02X}),Y"
    return None


def _text(facts, mem, cells, screen, pred, written):
    """Immutable source bytes delivered to the text matrix by matching indexed sites."""
    for pc in sorted(facts.executed):
        store = {0xBD: 0x9D, 0xB9: 0x99}.get(mem[pc])
        path = store and _chain(pc, facts, mem, pred, written, 2)
        if not path or mem[path[1]] != store:
            continue
        base, offsets = _offsets(facts, mem, pc)
        dest, indices = _offsets(facts, mem, path[1], True)
        if offsets != indices or not offsets or min(offsets) < 0 or max(offsets) > 255:
            continue
        for i in offsets:
            src, dst = (base + i) & 65535, (dest + i) & 65535
            if (
                screen <= dst < screen + 1000
                and dst in cells
                and src in cells
                and src not in written
            ):
                yield src, f"screen text source at ${pc:04X} for matrix ${screen:04X}"


def _index(facts):
    pred, succ = defaultdict(set), defaultdict(set)
    for p, q in facts.edges:
        pred[q].add(p)
        succ[p].add(q)
    written = {a for (_, store), at in facts.accesses.items() if store for a in at}
    return pred, succ, written


def _pointers(facts, mem, cells, pred, succ, written):
    for pc in sorted(facts.executed):
        if mem[pc] not in (0xBD, 0xB9):
            continue
        path = _chain(pc, facts, mem, pred, written, 5)
        pair = path and _pair(path, facts, mem)
        if not pair:
            continue
        low, high, sink = pair
        lo, ix = _offsets(facts, mem, low)
        hi, upper = _offsets(facts, mem, high)
        if not ix or ix != upper or min(ix) < 0 or max(ix) > 255:
            continue
        lows, highs = {lo + i for i in ix}, {hi + i for i in ix}
        if lows & highs or not (lows | highs) <= cells or (lows | highs) & written:
            continue
        use = path[-1]
        words = {mem[lo + i] | mem[hi + i] << 8 for i in ix}
        if sink in ("RTS", "JMP"):
            targets = {(w + (sink == "RTS")) & 65535 for w in words}
            if targets != succ[use] or not targets <= facts.executed:
                continue
        else:
            actual = facts.accesses.get((use, mem[use] == 0x91), ())
            if not actual or not all(any(((a - w) & 65535) < 256 for w in words) for a in actual):
                continue
        for i in sorted(ix):
            yield lo + i, hi + i, sink, use


def _video(mem, state):
    """RAM roles selected by the effective CIA2 bank, D018 and enabled sprites."""
    vic, cia = state.vic, state.cia2
    bank = (~int(cia[0]) & int(cia[2]) & 3) << 14
    screen = bank + ((int(vic[0x18]) & 0xF0) << 6)

    def ram(addr):
        return not 0x1000 <= (addr & 0x7FFF) < 0x2000

    ctrl = int(vic[0x11])
    extended, bitmap, multi = ctrl & 64, ctrl & 32, vic[0x16] & 16
    if ctrl & 16 and not (extended and (bitmap or multi)):
        if ram(screen):
            role = "bitmap colours" if bitmap else "screen text"
            yield screen, screen + 1000, f"screen matrix at ${screen:04X} ({role})", not bitmap
        if bitmap:
            start = bank + ((int(vic[0x18]) & 8) << 10)
            yield start, start + (
                8000 if ram(start + 4096) else 4096
            ), f"bitmap at ${start:04X}", False
        else:
            start = bank + ((int(vic[0x18]) & 14) << 10)
            if ram(start):
                yield start, start + (
                    512 if extended else 2048
                ), f"character set at ${start:04X}", False
    for i in range(8):
        ptr = screen + 1016 + i
        if vic[0x15] & (1 << i) and ram(ptr):
            yield ptr, ptr + 1, f"sprite {i} pointer", False
            start = bank + mem[ptr] * 64
            if ram(start):
                yield start, start + 63, f"sprite {i} data via ${ptr:04X}", False


def rows(facts, image, volatile=(), state=None, *, copied=()):
    """Dejennings extents for accessed RAM. Each name gives the observed use.

    A video role describes the supplied snapshot. Only observed control targets
    may seed descent. Split data pointers stay bytes. Hide copied destinations
    (half-open ranges) unless they have an observed display role.
    """
    mem = bytes(image)
    plain = observed(facts, mem, volatile)
    if not plain:
        return []
    cells = {a for r in plain for a in range(r["start"], r["end"])}
    labels = defaultdict(set)
    pred, succ, written = _index(facts)
    if state is not None:
        for a, end, role, text in _video(mem, state):
            if text:
                for source, why in _text(facts, mem, cells, a, pred, written):
                    labels[source].add(why)
            for p in range(a, end):
                if p in cells:
                    labels[p].add(role)
    if copied:
        destinations = mask(copied)
        cells = {p for p in cells if p in labels or not destinations[p]}
    words = {}
    for lo, hi, sink, use in _pointers(facts, mem, cells, pred, succ, written):
        why = f"{sink} at ${use:04X}"
        if hi == lo + 1 and lo not in labels and hi not in labels:
            words[lo] = {"RTS": "rts", "JMP": "code"}.get(sink, "words")
            labels[lo].add(f"pointer word for {why}")
            labels[hi].update(labels[lo])
        else:
            labels[lo].add(f"pointer low (high ${hi:04X}) for {why}")
            labels[hi].add(f"pointer high (low ${lo:04X}) for {why}")
    out = []
    for row in plain:
        for p in range(row["start"], row["end"]):
            if p not in cells or p - 1 in words:
                continue
            kind = words.get(p, "bytes")
            stride = 2 if p in words else 1
            name = "observed data"
            if p in labels:
                name += " (" + ", ".join(sorted(labels[p])) + ")"
            join = stride == 2 or p != row["start"]
            if (
                out
                and out[-1]["end"] == p
                and out[-1]["kind"] == kind
                and out[-1]["name"] == name
                and join
            ):
                out[-1]["end"] += stride
            else:
                out.append(dict(row, start=p, end=p + stride, stride=stride, kind=kind, name=name))
    return out
