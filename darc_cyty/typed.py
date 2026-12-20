"""Presentation types from executed pointer constructions and VIC-II register snapshots."""

from collections import defaultdict

from cloudchaymber.flow.graph import LEN

from .extents import observed


def _chain(pc, facts, mem, pred, written):
    """A pair of indexed loads, each with a sink, followed by their consumer."""
    path = []
    for _ in range(5):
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


def _offsets(facts, mem, pc):
    base = mem[pc + 1] | mem[pc + 2] << 8
    return base, {a - base for a in facts.accesses.get((pc, False), ())}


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


def _pointers(facts, mem, cells):
    pred, succ = defaultdict(set), defaultdict(set)
    for p, q in facts.edges:
        pred[q].add(p)
        succ[p].add(q)
    written = {a for (_, store), at in facts.accesses.items() if store for a in at}
    for pc in sorted(facts.executed):
        if mem[pc] not in (0xBD, 0xB9):
            continue
        path = _chain(pc, facts, mem, pred, written)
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

    if ram(screen) and vic[0x11] & 16:
        yield screen, screen + 1000, f"screen matrix at ${screen:04X}"
    for i in range(8):
        ptr = screen + 1016 + i
        if vic[0x15] & (1 << i) and ram(ptr):
            yield ptr, ptr + 1, f"sprite {i} pointer"
            start = bank + mem[ptr] * 64
            if ram(start):
                yield start, start + 63, f"sprite {i} data via ${ptr:04X}"


def rows(facts, image, volatile=(), state=None):
    """Dejennings extents for accessed RAM. Each name gives the observed use.

    A video role describes the supplied snapshot. Only observed control targets
    may seed descent. Split data pointers stay bytes.
    """
    mem = bytes(image)
    plain = observed(facts, mem, volatile)
    if not plain:
        return []
    cells = {a for r in plain for a in range(r["start"], r["end"])}
    labels = defaultdict(set)
    if state is not None:
        for a, end, role in _video(mem, state):
            for p in range(a, end):
                if p in cells:
                    labels[p].add(role)
    words = {}
    for lo, hi, sink, use in _pointers(facts, mem, cells):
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
            if p - 1 in words:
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
