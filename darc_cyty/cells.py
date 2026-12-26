"""Memory cells of the certified runs: scalars, record fields, view bytes and their mirrors.

A byte every access of which reaches it at one address is a scalar; bytes copies of one
routine reach one per copy, alike over the copies, are the fields of records; any byte
an indexed or pointer access reaches is a view byte (docs/cells.md).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from cloudchaymber import masks
from cloudchaymber.flow.graph import copies
from cloudchaymber.flow.memory import INDEXED as INDEXED_MODES

__all__ = ["Cells", "Mirror", "WHY", "cells", "objects", "synth_bounds", "tables"]

#: Why a byte stays a byte, by the kind of access (or its absence) that keeps it there.
WHY = ("", "indexed", "pointer", "unknown", "init", "family", "unaccessed")
INDEXED, POINTER, UNKNOWN, INIT, FAMILY, UNACCESSED = range(1, 7)
#: The widest address span an access may reach and still be an indexed one, not a pointer's.
BOUNDED = 0x200


@dataclass(frozen=True)
class Mirror:
    """A store of a cell whose bytes a view read's certified runs read: the store at ``pc``
    writes ``lo``-``hi`` (inclusive), the view read at ``load`` from ``base`` reaches ``span``
    (inclusive), ``first`` the least byte its runs read there up to ``hi``; ``always`` where
    every address the store takes lies in the span."""

    pc: int
    lo: int
    hi: int
    load: int
    base: int
    span: tuple
    first: int
    always: bool

    def json(self):
        """JSON-ready record."""
        return {
            "pc": self.pc,
            "bytes": [self.lo, self.hi],
            "load": self.load,
            "base": self.base,
            "span": list(self.span),
            "first": self.first,
            "always": self.always,
        }


@dataclass
class Cells:  # pylint: disable=too-many-instance-attributes
    """The cell decisions: ``scalars``, ``structs`` (``(bases, fields)``: the copies' origins
    and the fields' offsets), ``why`` the :data:`WHY` code per byte left a byte, ``unread`` the
    cells no load reads, ``mirrors`` and ``unmirrorable`` view reads past the address space."""

    scalars: list = field(default_factory=list)
    structs: list = field(default_factory=list)
    why: np.ndarray = field(default_factory=lambda: np.zeros(0x10000, dtype=np.int8))
    unread: list = field(default_factory=list)
    mirrors: list = field(default_factory=list)
    unmirrorable: list = field(default_factory=list)
    at: dict = field(default_factory=dict)

    def __post_init__(self):
        self.at = {int(a): None for a in self.scalars}
        for s, (bases, fields) in enumerate(self.structs):
            for e, b in enumerate(bases):
                self.at.update({int(b + d) & 0xFFFF: (s, e, int(d)) for d in fields})

    def mask(self):
        """The cells and the unread cells, as a boolean array."""
        return masks.mask(at=[*self.at, *self.unread])

    def field_of(self, addrs):
        """``(struct, field, elements)`` of a family's per-copy addresses ``addrs`` when they
        are one field of one struct, else None."""
        places = [self.at.get(int(a)) for a in addrs]
        if None in places or len({(p[0], p[2]) for p in places}) != 1:
            return None
        return places[0][0], places[0][2], np.array([p[1] for p in places], dtype=np.int64)

    def mirrors_of(self, pc):
        """The :class:`Mirror` of the store at ``pc``."""
        return [m for m in self.mirrors if m.pc == pc]

    def counts(self, candidates):
        """``{"scalars", "fields", "unread", "mirrors", "bytes": {why: n}}`` over the
        ``candidates`` (a mask)."""
        field_at = [a for a, p in self.at.items() if p is not None]
        left = candidates.copy()
        left[list(self.at) + list(self.unread)] = False
        why = np.where(left & (self.why == 0), UNACCESSED, self.why)[left]
        kinds, n = np.unique(why, return_counts=True)
        return {
            "scalars": int(candidates[self.scalars].sum()),
            "fields": int(candidates[field_at].sum()),
            "unread": int(candidates[list(self.unread)].sum()),
            "mirrors": len(self.mirrors),
            "bytes": {WHY[k]: int(c) for k, c in zip(kinds, n)},
        }

    def json(self):
        """JSON-ready decisions."""
        return {
            "scalars": [int(a) for a in self.scalars],
            "structs": [[[int(b) for b in bs], [int(d) for d in fs]] for bs, fs in self.structs],
            "unread": [int(a) for a in self.unread],
            "mirrors": [m.json() for m in self.mirrors],
            "unmirrorable": sorted(self.unmirrorable),
        }


def _norm(addrs):
    return tuple(int(a - addrs[0]) for a in addrs)


def _structs(fams):
    """``(structs, at, bad)`` of the families ``fams`` (sorted address tuples), largest first:
    one whose bytes are some of one field's is that field; one alike up to a translation with a
    struct's first family, less than its least gap between copies past its origin, adds a
    field; any other starts a struct; one meeting another struct's bytes is ``bad``."""
    structs, at, bad = [], {}, []
    for fam in sorted(fams, key=lambda a: (-len(a), _norm(a), a[0])):
        places = {at.get(a) for a in fam}
        if len(places) == 1 and None not in places:
            continue
        if places != {None}:
            bad.append(fam)
            continue
        n = _norm(fam)
        s = next(
            (
                s
                for s, (m, base, _) in enumerate(structs)
                if m == n and 0 <= fam[0] - base < min(np.diff(n))
            ),
            None,
        )
        if s is None:
            s = len(structs)
            structs.append((n, fam[0], set()))
        d = fam[0] - structs[s][1]
        structs[s][2].add(d)
        at.update({a: (s, d) for a in fam})
    return structs, at, bad


def classify(candidates, sets, why):
    """``(scalars, structs, why)`` of the ``candidates`` (a mask) given ``sets`` (the addresses
    of each access with one address per copy, or one constant address) and ``why`` (per
    address the :data:`WHY` code of the other accesses touching it, 0 where none does)."""
    why = why.copy()
    fams = sorted({tuple(sorted({int(a) for a in s})) for s in sets if len(set(s)) > 1})
    while True:
        ok = candidates & (why == 0)
        bad = [a for a in fams if not ok[list(a)].all()]
        fams = [a for a in fams if ok[list(a)].all()]
        structs, at, clash = _structs(fams)
        bad += clash
        if not bad:
            break
        for a in bad:
            sel = list(a)
            why[sel] = np.where(why[sel] == 0, FAMILY, why[sel])
    owner = masks.mask(at=at)
    const = masks.mask(at=[int(s[0]) for s in sets if len(set(s)) == 1])
    scalars = np.flatnonzero(candidates & (why == 0) & const & ~owner).tolist()
    out = [(base + np.array(n), sorted(f)) for n, base, f in structs]
    out.sort(key=lambda x: x[0][0])
    return scalars, out, why


def _sites(P):
    """``({(pc, store): addresses}, {pc: mode})`` of the data accesses of the certified runs
    ``P`` outside the volatile ranges and the stack page, an indirect load its data slot's."""
    acc = {}
    for pc in P.insn:
        indirect = P.insn[pc][0]["mode"] in ("indx", "indy")
        for i, store, at in P.accesses(pc):
            if indirect and not store and pc in P.slots and i < len(P.slots[pc]) - 1:
                continue
            at = frozenset(a for a in at if not P.device(a) and not P.stack(a))
            if at:
                acc.setdefault((pc, store), set()).update(at)
    return acc, {pc: P.insn[pc][0]["mode"] for pc in P.insn}


def _operands(P, acc):
    """``copies`` of the sites ``acc``, with the immediate operands of the executed copies of
    an instruction whose operand some copy's store patches and no copies' access of ``acc``
    reaches: each a load of its operand byte, added to ``acc``."""
    imm = {
        (pc, False): {pc + 1}
        for pc, forms in P.insn.items()
        if forms[0]["mode"] == "imm" and (pc, False) not in acc and not P.device(pc + 1)
    }
    group = copies(P.graph, P.mem, {**acc, **imm})
    copied = {a for k, ks in group.items() if k in acc and len(ks) > 1 for a in acc[k]}
    for k, at in imm.items():
        ks = group.get(k, [k])
        ops = {q[0] + 1 for q in ks}
        if len(ks) > 1 and ops & P.stored and not ops & copied:
            acc[k] = at
    return {k: ks for k, ks in group.items() if k in acc}


def objects(lay):
    """The memory objects of ``lay`` (a :class:`~.extents.Layout`) a synthetic run may store
    into where play stores into one (awhbitahl's ``synth`` ``objects``): each object's
    ``[start, end)`` and each family of copies' bytes, one per copy (:func:`cells` over every
    byte)."""
    got = cells(lay, np.ones(0x10000, dtype=bool))
    fields = [[(b + d) & 0xFFFF for b in bases] for bases, fs in got.structs for d in fs]
    return [range(o["start"], o["end"]) for o in lay.objects] + fields


def tables(lay):
    """``[(pc, addresses)]``: each indexed load of ``lay`` (a :class:`~.extents.Layout`) with
    an extent, and the bytes of its extent its index reaches at its stride and the phase its
    runs read it at."""
    out = []
    for pc, store in sorted(lay.site):
        ext = None if store else lay.extent(pc, store)
        if ext is None:
            continue
        start, end, stride, _, base = ext
        ix = min(lay.site[(pc, store)]["ix"])
        out.append((pc, [a for a in range(start, end) if (a - base - ix) % stride == 0]))
    return out


def synth_bounds(lay):
    """``{"objects", "dispatch", "tables"}``: awhbitahl ``synth``'s keyword arguments of
    ``lay``, the :class:`~.extents.Layout` of the song set's certified facts: its
    :func:`objects`, dispatch tables (:meth:`~.extents.Layout.dispatch`) and :func:`tables`."""
    return {"objects": objects(lay), "dispatch": lay.dispatch(), "tables": tables(lay)}


def _views(lay, acc):
    """``{(pc, False): (base, top, reads)}``: each indexed load of an object reaching past the
    bytes it indexes, from its base to the last byte it may reach (``top`` inclusive), with
    the bytes the certified runs of every copy of it read there."""
    out = {}
    for k in lay.site:
        ext = None if k[1] else lay.extent(*k)
        if ext is None:
            continue
        start, end, _, reach, base = ext
        reads = {a for q in lay.copies.get(k, [k]) for a in acc.get(q, ())}
        if reach > end or any(not start <= a < end for a in reads):
            top = max([reach - 1, *reads])
            out[k] = (base, top, {a for a in reads if base <= a <= top})
    return out


def cells(lay, candidates=None):
    """The :class:`Cells` of the certified runs of :class:`~.extents.Layout` ``lay`` over the
    ``candidates`` (a mask; default the bytes the runs store), from the facts alone."""
    P = lay.P
    acc, mode = _sites(P)
    if candidates is None:
        candidates = masks.mask(at=sorted(P.stored))
    candidates = candidates & ~masks.mask(P.volatile)
    candidates[0x100:0x200] = False
    group = _operands(P, acc)
    why = np.zeros(0x10000, dtype=np.int8)
    found, done = [], set()
    for k, at in sorted(acc.items()):
        if k in done:
            continue
        ks = group.get(k, [k])
        if len(ks) > 1 and all(len(acc.get(q, ())) == 1 for q in ks):
            done.update(ks)
            one = sorted(next(iter(acc[q])) for q in ks)
            if candidates[one].all():
                found.append((ks, one))
                continue
        if len(at) == 1:
            if candidates[next(iter(at))]:
                found.append(([k], sorted(at)))
            continue
        own = sorted(at)
        if mode[k[0]] in INDEXED_MODES and candidates[own].all() and min(np.diff(own)) >= 2:
            found.append(([k], own))
            continue
        ext = lay.extent(*k) if k in lay.site else None
        if ext is not None:
            own = [a for a in own if ext[0] <= a < ext[1] or k[1] or not candidates[a]]
        kind = INDEXED if own and own[-1] - own[0] < BOUNDED else POINTER
        if mode[k[0]] not in INDEXED_MODES:
            kind = POINTER
        for a in own:
            if why[a] == 0:
                why[a] = kind
    scalars, structs, why = classify(candidates, [one for _, one in found], why)
    loaded = {a for (_, store), at in P.f.accesses.items() if not store for a in at}
    loaded |= P.code | _pointers(P)
    return _decided(Cells(scalars, structs, why), found, _views(lay, acc), acc, loaded)


def _pointers(P):
    """The pointer bytes the ``JMP (ind)`` the runs execute read, which are no data access of
    the facts, at each operand the runs fetch."""
    out = set()
    for pc, forms in P.insn.items():
        if any(v["mode"] == "ind" for v in forms):
            lows, highs = ((P.f.fetches or {}).get(a, {P.mem[a]}) for a in (pc + 1, pc + 2))
            out |= {h << 8 | x for h in highs for lo in lows for x in (lo, (lo + 1) & 0xFF)}
    return out


def _decided(got, found, views, acc, loaded):  # pylint: disable=too-many-arguments
    """``got`` less its cells no load reads nor view read sees (``unread``; ``loaded`` the
    bytes the runs load, a pointer's bytes among them, and fetch as code), with the mirrors
    of every store of a cell a view read sees."""
    seen = set(loaded)
    for _, _, reads in views.values():
        seen |= reads
    read = {a if p is None else (p[0], p[2]) for a, p in got.at.items() if a in seen}
    for ks, one in found:
        if any(not q[1] for q in ks):
            if len(set(one)) == 1 and one[0] in got.at:
                p = got.at[one[0]]
                read.add(one[0] if p is None else (p[0], p[2]))
            elif (p := got.field_of(one)) is not None:
                read.add(p[:2])
    structs = [(b, [d for d in fs if (s, d) in read]) for s, (b, fs) in enumerate(got.structs)]
    gone = sorted(a for a, p in got.at.items() if (a if p is None else (p[0], p[2])) not in read)
    out = Cells([a for a in got.scalars if a in read], [x for x in structs if x[1]], got.why, gone)
    out.mirrors, out.unmirrorable = _mirrors(out, views, acc)
    return out


def _mirrors(got, views, acc):
    """(``[Mirror]``, view reads past the address space) of every store of a cell of ``got``
    whose certified addresses a view read's runs read: into the view nearest above whose span
    holds them all, else the nearest meeting them."""
    past = sorted({k[0] for k, (_, top, _) in views.items() if top > 0xFFFF})
    spans = sorted(
        ((b, t, k[0], r) for k, (b, t, r) in views.items() if t <= 0xFFFF),
        key=lambda s: (s[0], -s[1]),
    )
    out = []
    for (pc, store), at in sorted(acc.items()):
        if not store or not all(a in got.at for a in at):
            continue
        pts = sorted(at)
        lo, hi = pts[0], pts[-1]
        met = [s for s in spans if s[0] <= hi and lo <= s[1] and not s[3].isdisjoint(pts)]
        whole = [s for s in met if s[0] <= lo and hi <= s[1]]
        best = max(whole or met, key=lambda s: (s[0], -s[1]), default=None)
        if best is not None:
            b, t, load, reads = best
            first = min((a for a in reads if a <= hi), default=b)
            out.append(Mirror(pc, lo, hi, load, b, (b, t), first, all(b <= a <= t for a in pts)))
    return out, past
