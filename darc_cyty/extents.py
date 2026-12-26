"""Table extents from certified run facts (docs/extents.md).

Each indexed absolute access with one base reads or writes a table; a table ends where the facts
prove the next object starts (an index family's next array, a contradicting use, code, a loop
bound), else at the bytes its accesses reach. An access past its table's extent overruns it."""

from __future__ import annotations

import collections
from bisect import bisect_left, insort
from types import SimpleNamespace
from dataclasses import dataclass, field

import numpy as np

from awhbitahl.facts import footprint, song_data
from cloudchaymber import ranges
from cloudchaymber.flow import memory, program, semantics
from cloudchaymber.flow.graph import Graph, UnionFind, branch_target, inductions
from cloudchaymber.flow.graph import copies
from cloudchaymber.flow.lattice import Bits, Tags
from cloudchaymber.flow.memory import INDEXED
from cloudchaymber.flow.solve import solve
from . import mapped

__all__ = [
    "Layout",
    "Overrun",
    "Program",
    "code_ranges",
    "layout",
    "observed",
    "KINDS",
    "PROOFS",
    "ENTRIES",
]

#: Locations that hold no data value.
NONVALUE = frozenset({"N", "Z", "C", "V", "D", "I", "B", "SP", "PC"})
DERIVED = semantics.DERIVED
#: The kinds of the sink tags that are no device register: address bytes, index, code.
KINDS = {"alo": "lo", "ahi": "hi", "index": "index", "opcode": "opcode", "branch": "branch"}
#: The proof kinds of an extent's end, in report order: the next table's start or a pointer's
#: base, an index family's domain, the code's index ranges, the value flow, an executed byte,
#: another table's stored byte, a volatile byte.
PROOFS = ("anchor", "parallel", "range", "flow", "executed", "written", "volatile", "none")
#: The proof kinds an end takes from the indexes of its own sites.
SITE_ENDS = ("range", "flow")
#: The proof kinds of an extent's start: the lowest base, the code's least index above it, past
#: executed bytes, past the bytes a lower table claims.
BEGINS = ("base", "range", "executed", "claimed")
#: The kinds of an overrun entry, the byte past its table a site's proven index reaches: song
#: data, unchanging code (executed, never written), a variable (play writes it), a
#: self-modified code byte (executed and written), a volatile or stack byte (a diagnostic).
ENTRIES = ("data", "code", "variable", "smc", "volatile", "unread")


def kind(tag):
    """The kind of sink ``tag``: an address byte, index or code tag's own, a device register's
    by its name's word half (``_LO``, ``_HI``), else a control value."""
    if tag in KINDS:
        return KINDS[tag]
    return "lo" if tag.endswith("_LO") else "hi" if tag.endswith("_HI") else "ctl"


bits = Bits.members


def label(pc, store):
    """An access's name: R or W and its instruction."""
    return f"{'W' if store else 'R'}${pc:04X}"


def gcd_stride(ixs):
    """The gcd of the gaps between index values ``ixs`` (1 for one value)."""
    ixs, g = sorted(ixs), 0
    for a, b in zip(ixs, ixs[1:]):
        x, y = g, b - a
        while y:
            x, y = y, x % y
        g = x
    return g or 1


class Flow:
    """Directed value flow between nodes; a node's type is the set of sink tags reachable from
    it (:meth:`types`), each with one instruction tagging it."""

    def __init__(self):
        self.succ = collections.defaultdict(set)
        self.tags, self.tagwhy = {}, {}

    def edge(self, a, b):
        """Value flows from ``a`` to ``b``."""
        if a != b:
            self.succ[a].add(b)

    def types(self, tagged):
        """Give each node the tags reachable from it, from ``tagged`` ``{node: {tag: pc}}``: a
        backward :class:`.flow.lattice.Tags` solve, each tag's least instruction kept."""
        nodes = dict.fromkeys([*self.succ, *(b for bs in self.succ.values() for b in bs)])
        nodes.update(dict.fromkeys(tagged))
        back = Graph(nodes, self.succ, ()).reversed()
        init = {n: dict(ts) for n, ts in tagged.items()}
        tags = solve(back, Tags, lambda n, s: [(None, s)], init, order="lifo").IN
        self.tagwhy = tags
        self.tags = {n: set(ts) for n, ts in tags.items()}


def executed_image(facts, images):
    """The first of the start ``images`` with each instruction that image does not hold as run,
    its byte none the ``fetches`` of ``facts`` have there, as the first image that does holds
    it."""
    mem = np.stack([np.frombuffer(bytes(m), np.uint8) for m in images])
    out = mem[0].copy()
    for pc in sorted(facts.executed & (facts.fetches or {}).keys()):
        held = np.isin(mem[:, pc], list(facts.fetches[pc]))
        if held.any() and not held[0]:
            of = mem[held.argmax()]
            at = np.arange(pc, pc + semantics.role(int(of[pc])).len) & 0xFFFF
            out[at] = of[at]
    return out.tobytes()


class Program(program.Program):
    """The certified runs of ``facts`` as cloudchaymber's ``flow.program.Program`` (their
    forms, graph and reaching definitions), its stored and code bytes awhbitahl's footprint,
    with the song data and ``names`` naming device registers, resolved once into ``names``
    ``{address: register name}`` over the volatile ranges so the program pickles."""

    def __init__(self, facts, images, entries, volatile=(), names=None):
        # pylint: disable=too-many-arguments,too-many-positional-arguments
        mem = executed_image(facts, images)
        _, stored, code = footprint(facts, mem)
        flow = facts
        if facts.slots is None:
            # An empty slot map selects cloudchaymber's per-instruction access fallback.
            flow = SimpleNamespace(
                executed=facts.executed,
                edges=facts.edges,
                accesses=facts.accesses,
                fetches=facts.fetches,
                slots={},
            )
        super().__init__(flow, [mem, *images[1:]], entries, volatile, stored, code)
        self.memories[0] = bytes(images[0])
        self.f = facts
        self.bases = facts.bases or {}
        self.names = {}
        for lo, hi in self.volatile if names is not None else ():
            for a in range(lo, hi):
                got = getattr(names(a), "name", None)
                if got is not None:
                    self.names[a] = got
        self.song = song_data(facts, mem)

    def tag(self, addrs):
        """The device register named at every one of ``addrs``, None where they name not one."""
        if not addrs or not all(self.device(a) for a in addrs):
            return None
        got = {self.names.get(a) for a in addrs}
        return got.pop() if len(got) == 1 and None not in got else None


def classes(P, graph):  # pylint: disable=too-many-branches
    """Fill ``graph`` with the value flow of the certified runs ``P`` and type its nodes by
    the sinks they reach: device registers, address bytes, indexes, opcodes, branch offsets."""
    tagged = collections.defaultdict(dict)

    def tag(nodes, t, pc):
        for n in nodes:
            tagged[n].setdefault(t, pc)

    for pc, forms in P.insn.items():
        for v in forms:
            mn = v["mn"]
            for o, ins in v["defs"].items():
                if o in NONVALUE:
                    continue
                me = P.ids.get((pc, o), o)
                srcs = () if mn in DERIVED else [x for x in ins if x not in NONVALUE]
                for s in (s for x in srcs for s in P.sources(pc, x)):
                    graph.edge(s, me)
                if isinstance(o, tuple) and o[0] == "dev":
                    t = P.tag(next(at for i, at in v["stores"] if ("dev", pc, i) == o))
                else:
                    t = P.tag({o}) if isinstance(o, int) else None
                if t:
                    tag([me], t, pc)
            for ins, ptr in v["addrs"]:
                for r in ("X", "Y"):
                    if r in ins:
                        tag(P.reach(pc, r), "index", pc)
                if v["mode"] in ("indy", "indx", "ind"):
                    for k, loc in enumerate(ptr[:2]):
                        tag(P.sources(pc, loc), "alo" if k == 0 else "ahi", pc)
                for off, loc in v["operands"].items():
                    if loc in ins:
                        tag(P.reach(pc, loc), "alo" if off == 1 else "ahi", pc)
            if mn in ("JMP", "JSR"):
                for off, loc in v["operands"].items():
                    tag(P.reach(pc, loc), "alo" if off == 1 else "ahi", pc)
        for i, store, at in P.accesses(pc):
            if store and P.loc(pc, i, at) == ("s", pc, i):
                for a in at:
                    if (None, a) in P.ids:
                        graph.edge(("s", pc, i), P.ids[(None, a)])
        if pc in P.stored:
            tag(P.reach(pc, pc), "opcode", pc)
        if forms[0]["mode"] == "rel" and pc + 1 in P.stored:
            tag(P.reach(pc, pc + 1), "branch", pc)
    graph.types(tagged)


@dataclass
class Overrun:  # pylint: disable=too-many-instance-attributes
    """An access past its object's extent ``[start, end)``: its instruction, kind, base, the
    addresses the runs access past it, and ``reach`` past the last byte its proven index
    reaches."""

    pc: int
    store: bool
    base: int
    past: list
    reach: int
    start: int
    end: int

    def json(self):
        """JSON-ready record."""
        return {
            "pc": self.pc,
            "store": self.store,
            "base": self.base,
            "past": [self.past[0], self.past[-1], len(self.past)],
            "reach": self.reach - 1,
            "extent": [self.start, self.end - 1],
        }


@dataclass
class Table:  # pylint: disable=too-many-instance-attributes
    """Indexed sites whose bases lie a field apart within one stride: from ``start`` (``begin``
    its proof) to ``end`` (``proof`` its proof), ``reach`` past the last byte the runs access,
    ``stored`` past the last they store (:meth:`Layout._stored`), which no other evidence ends
    the table below."""

    base: int
    stride: int
    sites: list
    at: dict
    fields: list
    start: int
    reach: int
    end: int | None = None
    proof: dict | None = None
    begin: dict | None = None
    ftags: dict = field(default_factory=dict)
    fstored: dict = field(default_factory=dict)
    stored: int = 0


class Layout:  # pylint: disable=too-many-instance-attributes,too-many-public-methods
    """The tables, objects, block operations and overruns of the certified runs ``P``."""

    mapped = ()
    mapped_fetches = frozenset()

    def __init__(self, P, code):
        self.P = P
        self._sites()
        self.code_ranges(code)
        self.tables, self.starts, self.owner = [], [], {}
        self.flow = Flow()
        for (_, store), st in self.site.items():
            if store:
                self.flow.edge(st["node"], ("F", st["base"]))
            else:
                self.flow.edge(("F", st["base"]), st["node"])
        classes(P, self.flow)
        self.tags, self.tagwhy = self.flow.tags, self.flow.tagwhy
        self.loops = inductions(P) if P.bases else {}
        self.copies = copies(P.graph, P.mem, self.site)
        self.joined, self.disagree = {}, []
        self._tables()
        self._claims()
        self._start()
        self._families()
        self._claimed()
        self._families()
        self._objects()
        self._types()

    def _sites(self):
        """``site`` ``{(pc, store): {base, ix, node}}``: indexed absolute accesses with one
        base; ``bybase`` the sites of each base."""
        P, bases = self.P, collections.defaultdict(set)
        for (pc, _, _), pairs in P.bases.items():
            bases[pc].update(b for b, _ in pairs)
        self.site = {}
        for (pc, store, i), pairs in sorted(P.bases.items()):
            if pc not in P.insn:
                continue
            b, *more = sorted(bases[pc])
            if P.insn[pc][0]["mode"] in INDEXED and not more and not P.device(b) and not P.stack(b):
                s = self.site.setdefault(
                    (pc, store), {"base": b, "ix": set(), "node": ("s", pc, i)}
                )
                s["ix"].update(x for _, x in pairs)
        self.bybase = collections.defaultdict(list)
        for k, s in self.site.items():
            self.bybase[s["base"]].append(k)

    def _tables(self):
        """``tables`` of the sites; ``block`` the loop-bounded (``loops`` or :meth:`_swept`)
        dense sweeps across another table's start, grouped apart."""
        self.block = set()
        self._group()
        for k in self.site:
            at = sorted(self.tables[self.owner[k]].at[k])
            dense = at[-1] - at[0] + 1 == len(at)
            if dense and any(at[0] < s <= at[-1] for s in self.starts):
                if k in self.loops or self._swept(k):
                    self.block.add(k)
        if self.block:
            self._group()

    def _swept(self, k):
        """Whether site ``k``'s index is a counter one of its definitions steps from its own
        value, over exactly the values the code bounds it to: a loop whatever computes its
        first value."""
        P, v = self.P, self.values(k)
        if len(v) == 256 or set(v) != self.site[k]["ix"]:
            return False
        steps = {d: P.defs[d] for d in P.index_defs(k[0])}
        return any(pc in P.insn and d in P.reach(pc, reg) for d, (pc, reg) in steps.items())

    def _group(self):
        """``tables`` of the sites but block operations, by start: bases a field apart within
        one stride."""
        groups = []
        bybase = {b: [k for k in ks if k not in self.block] for b, ks in self.bybase.items()}
        bybase = {b: ks for b, ks in bybase.items() if ks}
        for b in sorted(bybase):
            st = gcd_stride(set().union(*(self.site[k]["ix"] for k in bybase[b])))
            g = groups[-1] if groups else {"bases": [b], "stride": 0}
            if groups and st == g["stride"] > 1 and b - g["bases"][0] < st:
                g["bases"].append(b)
            else:
                groups.append({"bases": [b], "stride": st})
        self.tables = []
        for g in groups:
            ks = [k for b in g["bases"] for k in bybase[b]]
            at = {k: {self.site[k]["base"] + x for x in self.site[k]["ix"]} for k in ks}
            self.tables.append(
                Table(
                    base=g["bases"][0],
                    stride=g["stride"],
                    sites=ks,
                    at=at,
                    fields=[b - g["bases"][0] for b in g["bases"]],
                    start=min(min(a) for a in at.values()),
                    reach=max(max(a) for a in at.values()) + 1,
                    stored=self._stored(set().union(*(a for k, a in at.items() if k[1]))),
                )
            )
        self._order()

    def _stored(self, at):
        """Past the last of the bytes ``at`` a table's stores write before a volatile or stack
        byte, 0 where they write none."""
        lo, hi = min(at, default=0), min(max(at, default=-1) + 1, 0x10000)
        stop = next((a for a in range(lo, hi) if self.P.device(a) or self.P.stack(a)), hi)
        return max((a for a in at if a < stop), default=-1) + 1

    def _order(self):
        """Sort the tables by start; ``starts`` and ``owner`` (each site's table)."""
        self.tables.sort(key=lambda t: t.start)
        self.starts = sorted({t.start for t in self.tables})
        self.owner = {k: j for j, t in enumerate(self.tables) for k in t.sites}

    def _claims(self):
        """``claims`` ``{address: [claim]}``: every access's value class there, but block
        operations'."""
        P = self.P
        self.claims = collections.defaultdict(list)
        for pc, forms in P.insn.items():
            mode = forms[0]["mode"]
            for i, store, at in P.accesses(pc):
                k = (pc, store)
                if k in self.block or all(P.device(a) or P.stack(a) for a in at):
                    continue
                loc = P.loc(pc, i, at)
                if k in self.site:
                    nodes = [self.site[k]["node"]]
                elif store:
                    nodes = [P.ids.get((pc, loc), loc)]
                else:
                    nodes = [
                        P.ids[(pc, o)]
                        for v in forms
                        for o, ins in v["defs"].items()
                        if loc in ins
                        and o not in NONVALUE
                        and (pc, o) in P.ids
                        and v["mn"] not in DERIVED
                    ]
                if not nodes:
                    continue
                c = {
                    "pc": pc,
                    "store": store,
                    "site": k,
                    "indexed": mode in INDEXED or mode in ("indy", "indx"),
                    "tags": set().union(*(self.tags.get(n, set()) for n in nodes)),
                    "why": {t: w for n in nodes for t, w in self.tagwhy.get(n, {}).items()},
                }
                for a in at:
                    self.claims[a].append(c)
        self.code_ends = {a + 1 for a in P.fixed if a + 1 not in P.fixed}

    def families(self):
        """``[(defs, {base: (lo, hi)}, [site])]``: index families of two or more bases, the
        sites but block operations sharing their index register's definitions."""
        fam = collections.defaultdict(list)
        for k in self.site:
            ds = self.P.index_defs(k[0])
            if ds and k not in self.block:
                fam[ds].append(k)
        out = []
        for ds, ks in sorted(fam.items(), key=lambda x: sorted(x[1])):
            rng = {}
            for k in ks:
                ix = self.site[k]["ix"]
                lo, hi = rng.get(self.site[k]["base"], (min(ix), max(ix)))
                rng[self.site[k]["base"]] = (min(lo, *ix), max(hi, *ix))
            if len(rng) > 1:
                out.append((ds, dict(sorted(rng.items())), ks))
        return out

    def arrays(self, rng, ks):
        """``[[first base, [bases], lo, hi, index lo, index hi]]`` of one family's bases ``rng``
        (``lo``/``hi`` from the first base): bases a stride or less apart one array, and bases
        whose index values are disjoint from its own."""
        stride = max(self.tables[self.owner[k]].stride for k in ks)
        out = []
        for b, (lo, hi) in rng.items():
            a = out[-1] if out else [b, [b - stride - 1], lo, hi, lo, hi]
            if out and (b - a[1][-1] <= stride or hi < a[4] or a[5] < lo):
                a[1].append(b)
                a[2], a[3] = min(a[2], lo + b - a[0]), max(a[3], hi + b - a[0])
                a[4], a[5] = min(a[4], lo), max(a[5], hi)
            else:
                out.append([b, [b], lo, hi, lo, hi])
        return out

    def values(self, k, flow=False):
        """The index values site ``k`` may take, ascending, with the runs': the code's range
        (:meth:`code_ranges`; every byte where the code gives none), or with ``flow`` those
        the certified runs take at every copy of its instruction (``flow.graph.copies``),
        which the code's range only checks (:attr:`contradicted`)."""
        got = set(self.site[k]["ix"])
        if flow:
            for q in self.copies.get(k, [k]):
                got |= self.site[q]["ix"]
            return sorted(got)
        r = self.code.get(k[0])
        got |= set(range(256)) if r is None or not r.values else set(r.values)
        return sorted(got)

    def _start(self):
        """Start each table at the least byte its sites' code ranges reach from their bases
        (``base``, or ``range`` above the lowest base), past executed bytes below its first
        access (``executed``)."""
        P = self.P
        for t in self.tables:
            low = {k: self.site[k]["base"] + self.values(k)[0] for k in t.sites}
            k = min(low, key=low.get)
            s, first = low[k], min(min(a) for a in t.at.values())
            kind_ = "base" if s == t.base else "range"
            why = f"{label(*k)} indexes from ${s:04X}"
            while s < first and s in P.fixed:
                s, kind_ = s + 1, "executed"
                why = f"${s - 1:04X} is an executed opcode or constant operand"
            t.start, t.begin = s, {"kind": kind_, "at": s, "detail": why}
        self._order()

    def _families(self):
        """``fams``: per index family of arrays at two or more starts, its arrays' tables in
        start order and the shortest gap between the bases of consecutive arrays no other
        table starts between and no store of the first crosses (None: none), the entries each
        array holds; ``partner`` per table the tables another array of one of its families
        holds, ``same`` those an array holding it holds; ``spans`` the starts of the
        one-byte-stride families' arrays."""
        fams = [(self.arrays(rng, ks), ks) for _, rng, ks in self.families()]
        uf, items = UnionFind(), {}

        def find(b):
            return uf.find(b)[0]

        for arrs, _ in fams:
            for a in arrs:
                for b in a[1]:
                    items[b] = uf.union(a[1][0], b)
        start = collections.defaultdict(lambda: 1 << 17)
        for b in items:
            for k in self.bybase[b]:
                if k not in self.block:
                    start[find(b)] = min(start[find(b)], self.tables[self.owner[k]].start)
        self.fams, self.partner, self.spans = [], collections.defaultdict(set), []
        self.same = collections.defaultdict(set)
        for arrs, ks in fams:
            roots = sorted({find(a[1][0]) for a in arrs}, key=lambda r: start[r])
            tabs = [{self.owner[k] for k in ks if find(self.site[k]["base"]) == r} for r in roots]
            for ts in tabs:
                for j in ts:
                    self.same[j] |= ts
            starts = [start[r] for r in roots]
            if len(set(starts)) < 2:
                continue
            mine = {self.tables[j].start for ts in tabs for j in ts}
            others = sorted(set(self.starts) - mine)
            gaps = [
                y - x
                for (a, x), (b, y), ts in zip(zip(starts, roots), zip(starts[1:], roots[1:]), tabs)
                if not any(a < s < b for s in others)
                and b > a
                and y > x
                and all(self.tables[j].stored <= y for j in ts)
            ]
            self.fams.append(
                {"starts": starts, "tables": tabs, "sites": ks, "gap": min(gaps, default=None)}
            )
            for i, ts in enumerate(tabs):
                for j in ts:
                    self.partner[j] |= {x for o, us in enumerate(tabs) if o != i for x in us} - {j}
            if all(self.tables[self.owner[k]].stride == 1 for k in ks):
                self.spans.append((sorted(set(starts)), ks))

    def _reaches(self):
        """The ``(lo, hi, table, why)`` byte ranges each table claims at the starts so far:
        its index families' domains from its array's start and its sites' value flow inside
        them."""
        dom = collections.defaultdict(lambda: 0x10000)
        claims = []
        for fam in self.fams:
            for ts in fam["tables"] if fam["gap"] else ():
                s = min(self.tables[j].start for j in ts)
                for j in ts:
                    dom[j] = min(dom[j], s + fam["gap"])
                    claims.append((s, s + fam["gap"], j, "its index family's domain ends"))
        for j, t in enumerate(self.tables):
            for k in t.sites:
                v = self.values(k, flow=True)
                if len(v) < 256:
                    b = self.site[k]["base"]
                    claims.append(
                        (b + v[0], min(b + v[-1] + 1, dom[j]), j, f"{label(*k)} reads to")
                    )
        return claims

    def _claimed(self):
        """Move a table's start up past the bytes a lower table claims (:meth:`_reaches`)
        where its own sites' value flow reads none of them (``claimed``), but a start the
        code gives above its base; its families' other arrays above it move as many entries
        where theirs read none either."""
        own = {
            j: min(self.site[k]["base"] + self.values(k, flow=True)[0] for k in t.sites)
            for j, t in enumerate(self.tables)
        }
        changed = True
        while changed:
            changed = False
            claims = self._reaches()
            for u, t in enumerate(self.tables):
                if own[u] <= t.start or t.begin["kind"] == "range":
                    continue
                got = max(
                    (
                        (hi, j, why)
                        for lo, hi, j, why in claims
                        if j != u
                        and j not in self.same[u]
                        and self.tables[j].start < t.start
                        and lo <= t.start < hi
                    ),
                    default=None,
                    key=lambda c: c[0],
                )
                if got is None:
                    continue
                hi, j, why = got
                new = min(hi, own[u])
                d = new - t.start
                t.start = new
                t.begin = {
                    "kind": "claimed",
                    "at": new,
                    "detail": f"the table at ${self.tables[j].start:04X}: {why} ${hi - 1:04X}",
                }
                for i in self.partner[u] - self.same[u]:
                    ti = self.tables[i]
                    if ti.start > new and ti.begin["kind"] != "range" and own[i] >= ti.start + d:
                        ti.start += d
                        ti.begin = {**t.begin, "at": ti.start}
                changed = True
        self._order()

    def _cuts(self):
        """``(cuts, written)``: the sorted ``(address, kind, detail)`` no table runs across, a
        volatile byte, the stack page or a pointer's base; ``written`` per address the tables
        an indexed store of which writes it."""
        P, out = self.P, []
        for lo, _ in sorted(P.volatile):
            out.append((lo, "volatile", f"${lo:04X} is volatile"))
        out.append((0x100, "volatile", "$0100 is the stack page"))
        out.append((0x10000, "range", "the end of memory"))
        for (pc, _, _), pairs in P.bases.items():
            if pc in P.insn and P.insn[pc][0]["mode"] == "indy":
                out += [(b, "anchor", f"{label(pc, False)} points at ${b:04X}") for b, _ in pairs]
        written = collections.defaultdict(set)
        for j, t in enumerate(self.tables):
            for k in t.sites:
                if k[1]:
                    for a in t.at[k]:
                        written[a].add(j)
        return sorted(out), written

    def _merge(self, cuts, written):
        """``groups``: the tables of each object, a table holding each table starting at its
        start, each inside the bytes its stores write, or each inside the bytes its sites'
        value flow reaches before a cut (but, unless an array of its own holds it, a table the
        code starts above its base, or an array of an index family whose starts nothing lies
        between that the flow does not read through into a further table), unless the two share
        an index family as other arrays. A table it does not hold cuts the bytes it reaches, so
        an object's tables are consecutive."""
        n = len(self.tables)
        uf = UnionFind()
        members = {j: {j} for j in range(n)}

        self.joined = {}
        clean = set()
        for fam in self.fams:
            if fam["gap"]:
                clean.update(j for ts in fam["tables"] for j in ts)
        for j in sorted(range(n), key=lambda j: self.tables[j].start):
            t = self.tables[j]
            low = max(t.start + 1, t.stored)
            reach, why = low, None
            for k in t.sites:
                v = self.values(k, flow=True)
                b = self.site[k]["base"]
                if len(v) < 256 and b + v[-1] + 1 > reach:
                    reach, why = b + v[-1] + 1, k
            reach = min([reach] + [c for c, _, _ in cuts if c >= low])
            if t.stride == 1:
                reach = next((a for a in range(low, reach) if a in self.P.fixed), reach)
            views = {u for u, tu in enumerate(self.tables) if t.start < tu.start < t.stored}
            reach = min(
                [reach]
                + [
                    self.tables[i].start
                    for i in self.partner[j] - views
                    if self.tables[i].start > t.start
                ]
            )
            anchored = (
                clean | {u for u, tu in enumerate(self.tables) if tu.begin["kind"] == "range"}
            ) - (self.same[j] | views)
            if not any(k[1] for k in t.sites):
                reach = min([reach] + [a for a, w in written.items() if t.start < a and w - {j}])
            for u in sorted(range(n), key=lambda u: self.tables[u].start):
                tu = self.tables[u]
                same = tu.start == t.start
                inside = t.start < tu.start < reach
                a, b = uf.find(j)[0], uf.find(u)[0]
                if a == b or not (same or inside):
                    continue
                held = any(tu.start < x.start < reach for x in self.tables)
                if (inside and u in anchored and not (u in clean and held)) or (
                    u not in views
                    and any(x in self.partner[y] for x in members[a] for y in members[b])
                ):
                    if inside:
                        reach = tu.start
                    continue
                uf.union(a, b)
                members[a] |= members.pop(b)
                if inside and why is not None:
                    self.joined[u] = {
                        "kind": "flow",
                        "at": tu.start,
                        "detail": f"{label(*why)} reads across ${tu.start:04X}",
                    }
        return sorted(
            (sorted(ms, key=lambda j: self.tables[j].start) for ms in members.values()),
            key=lambda ms: self.tables[ms[0]].start,
        )

    def _bound(self, s, st, sites, flow, low):
        """``(end, open)``: the end of the bytes ``sites`` of a table starting at ``s`` of
        ``st``-byte records reach by their code ranges (or with ``flow`` their value flow),
        whole records for ``st`` above one, from the sites the code bounds where any is
        (records share their index), and no less than ``low``; ``open`` where the code bounds
        some site's index on neither side."""
        tops, bounded, open_ = [], [], False
        for k in sites:
            b, v = self.site[k]["base"], self.values(k, flow)
            open_ |= len(self.values(k)) == 256
            tops.append(b + v[-1])
            if len(v) < 256:
                bounded.append(b + v[-1])
        if st == 1:
            return min(max(*tops, low - 1) + 1, 0x10000), open_
        r = (max(*(bounded or tops), low - 1) - s) // st
        return min(s + (r + 1) * st, 0x10000), open_

    def _own_end(self, ms, cuts, written, starts):  # pylint: disable=too-many-locals
        """``(end, proof)``: where the object of tables ``ms`` ends but for its index families:
        past the last byte its stores write, the first of the next object's start or a
        pointer's base (``anchor``), a volatile byte, an executed byte or (where its sites store
        none) another table's stored byte at one of its fields or past its last record's last
        field, and its sites' code ranges (``range``, whole records); else, where that ends it or
        the code bounds some site's index on neither side, their value flow (``flow``)."""
        P = self.P
        s = min(self.tables[j].start for j in ms)
        low = max(s + 1, *(self.tables[j].stored for j in ms))
        st = {self.tables[j].stride for j in ms}
        st = st.pop() if len(st) == 1 else 1
        sites = [k for j in ms for k in self.tables[j].sites]
        fields = {(self.site[k]["base"] - s) % st for k in sites}
        out = [next((c for c in cuts if c[0] >= low), (0x10000, "range", "the end of memory"))]
        nxt = next((x for x in starts if x >= low), None)
        if nxt is not None:
            out.append((nxt, "anchor", f"the next table starts at ${nxt:04X}"))
        code, open_ = self._bound(s, st, sites, False, low)
        out.append((code, "range", "its sites' code index ranges end"))
        tail = code - st + max(fields) + 1
        limit = min(out)[0]
        stores = any(k[1] for k in sites)
        mine = set(ms)
        for a in range(low, limit + 1):
            if a >= tail or (a - s) % st in fields:
                hit = None
                if a in P.fixed:
                    hit = ("executed", f"${a:04X} is an executed opcode or constant operand")
                elif not stores and written.get(a, set()) - mine:
                    hit = ("written", f"${a:04X} is a store of another table")
                if hit is not None:
                    at = min(a, max(tail, low))
                    out.append((at, hit[0], hit[1] + (" past its last field" if at < a else "")))
                    break
        end, kind_, why = min(out, key=lambda c: (c[0], c[1] == "range"))
        reach, _ = self._bound(s, st, sites, True, low)
        if (open_ or kind_ == "range") and reach < end:
            return reach, {"kind": "flow", "at": reach, "detail": "its sites' value flow ends"}
        return end, {"kind": kind_, "at": end, "detail": why}

    def _bounded_groups(self, cuts, written):
        """Split a proposed merge where its combined fields prove an earlier boundary."""
        pending = collections.deque(self._merge(cuts, written))
        firsts = [self.tables[ms[0]].start for ms in pending]
        while pending:
            ms = pending.popleft()
            end, proof = self._own_end(ms, cuts, written, firsts)
            split = bisect_left(ms, end, key=lambda j: self.tables[j].start)
            if 0 < split < len(ms):
                insort(firsts, self.tables[ms[split]].start)
                self.joined.pop(ms[split], None)
                pending.appendleft(ms[split:])
                pending.appendleft(ms[:split])
            else:
                yield ms, (end, proof)

    def _domain(self, fam, own, dom):
        """Give ``dom`` ``{table: (end, entries)}`` the domain of index family ``fam``'s arrays:
        the least of the gap between consecutive arrays and the members' extents ``own`` another
        thing ends. An end its sites' own indexes give (:data:`SITE_ENDS`) bounds those sites
        only. A table holds the entries its runs store, and those they index past that up to the
        least extent one of the family's sites overruns: none shows those indexes to be past the
        arrays."""
        arrays = [(s, j) for s, ts in zip(fam["starts"], fam["tables"]) for j in ts]
        lens = [own[j][0] - s for s, j in arrays if own[j][1]["kind"] not in SITE_ENDS]
        lens += [fam["gap"]] if fam["gap"] else []
        n = min(lens, default=None)
        if n is None or any(self.tables[j].start >= s + n for s, j in arrays):
            return
        sites = set(fam["sites"])
        top = {k: self.site[k]["base"] + self.values(k, flow=True)[-1] + 1 for k in self.owner}
        past = [
            own[j][0] - s
            for s, j in arrays
            if any(top[k] > own[j][0] for k in sites.intersection(self.tables[j].sites))
        ]
        for s, j in arrays:
            took = max(top[k] for k in self.tables[j].sites) - s
            m = max(n, min([took, *past]), self.tables[j].stored - s)
            if j not in dom or s + m > dom[j][0]:
                dom[j] = (s + m, m)

    def _objects(self):
        """``objects``: the groups of tables (:meth:`_merge`) in address order, each ending at
        the last of its tables' ends: its own (:meth:`_own_end`), or earlier where an index
        family's domain ends it (``parallel``), with its overruns."""
        cuts, written = self._cuts()
        groups, own = [], {}
        for ms, bound in self._bounded_groups(cuts, written):
            groups.append(ms)
            own.update(dict.fromkeys(ms, bound))
        dom = {}
        for fam in self.fams:
            if any(self.tables[j].stride > 1 for ts in fam["tables"] for j in ts):
                continue
            self._domain(fam, own, dom)
        self.objects = []
        for ms in groups:
            for j in ms:
                t = self.tables[j]
                t.end, t.proof = own[j]
                if j in dom and dom[j][0] < t.end:
                    t.end = dom[j][0]
                    t.proof = {
                        "kind": "parallel",
                        "at": t.end,
                        "detail": f"array ${t.start:04X} shares its index family's domain of "
                        f"{dom[j][1]} entries",
                    }
            last = max(ms, key=lambda j, f=ms[0]: (self.tables[j].end, j == f))
            o = {
                "start": min(self.tables[j].start for j in ms),
                "tables": ms,
                "reach": max(self.tables[j].reach for j in ms),
                "end": self.tables[last].end,
                "proof": self.tables[last].proof,
                "begin": self.tables[ms[0]].begin,
                "joined": [self.joined[j] for j in ms if j in self.joined],
            }
            o["overruns"] = self._overruns(o)
            self.objects.append(o)
        self.of_site = {
            k: n
            for n, o in enumerate(self.objects)
            for j in o["tables"]
            for k in self.tables[j].sites
        }
        self._disagreements()

    def _disagreements(self):
        """``disagree``: the sites whose code range ends past their table, as far as the code
        lets them read: a diagnostic of where the facts, not the code, end it."""
        self.disagree = []
        for t in self.tables:
            for k in sorted(t.sites):
                v = self.values(k)
                at = self.site[k]["base"] + v[-1] + 1
                if len(v) < 256 and at > t.end:
                    r = self.code.get(k[0])
                    self.disagree.append(
                        {
                            "site": label(*k),
                            "end": t.end,
                            "proof": t.proof["kind"],
                            "guard": at,
                            "detail": f"{label(*k)}: {'; '.join(r.why) if r else ''}",
                        }
                    )

    def _types(self):
        """``types``: record types stored as structs of arrays: an index family's arrays with
        no other table between them are fields of one type, and families sharing an array one
        type (no other object starting between); ``words`` the low and high byte fields of
        one value of the same records."""
        uf, items = UnionFind(), {}
        domain, objs = {}, [o["start"] for o in self.objects]
        for starts, _ in self.spans:
            n = min(b - a for a, b in zip(starts, starts[1:]))
            for s0, s1 in zip(starts, starts[1:]):
                if not any(s0 < s < s1 for s in objs):
                    uf.union(s0, s1)
                    items.update(dict.fromkeys((s0, s1)))
                    domain[s0] = min(domain.get(s0, n), n)
                    domain[s1] = min(domain.get(s1, n), n)
        groups = collections.defaultdict(list)
        for s in items:
            groups[uf.find(s)[0]].append(s)
        self.types = []
        for fields in sorted(sorted(g) for g in groups.values() if len(g) > 1):
            out = []
            for s, nxt in zip(fields, [*fields[1:], None]):
                o = next(o for o in self.objects if o["start"] <= s < o["end"])
                end = o["end"] if nxt is None else min(nxt, o["end"])
                tags = self._field_tags(s, end)
                out.append({"start": s, "end": end, "tags": sorted(tags), "sinks": tags})
            n = min(min(domain[f["start"]] for f in out), max(f["end"] - f["start"] for f in out))
            unequal = [f["start"] for f in out if f["end"] - f["start"] != n]
            self.types.append(
                {"fields": out, "records": n, "words": words(out), "unequal": unequal}
            )

    def _field_tags(self, start, end):
        """``{tag: {sink}}``: the value tags of the indexed sites' accesses in ``[start, end)``,
        each with the instructions taking the values so."""
        out = collections.defaultdict(set)
        for a in range(start, end):
            for c in self.claims.get(a, ()):
                if c["site"] in self.site:
                    for t in c["tags"]:
                        out[t].add(c["why"].get(t))
        return out

    def view(self, k, o):
        """``(start, end)`` of the bytes site ``k`` of object ``o`` indexes: the object's, its
        table's end where an index family's domain ends the table first."""
        t = self.tables[self.owner[k]]
        return o["start"], min(o["end"], t.end if t.end is not None else o["end"])

    def reach(self, k):
        """Past the last byte site ``k`` may access: its base plus the greatest index its code
        range gives or, where less, its certified runs take at any of its copies (song data,
        :meth:`values`)."""
        return self.site[k]["base"] + min(self.values(k)[-1], self.values(k, flow=True)[-1]) + 1

    def kind(self, a):
        """The :data:`ENTRIES` kind of byte ``a`` by the run facts: volatile (or the stack
        page), self-modified code (executed and written), a variable (written), unchanging
        code (executed), song data (awhbitahl's ``song_data``), else unread."""
        P = self.P
        if P.device(a) or P.stack(a):
            return "volatile"
        w, x = a in P.stored, a in P.code
        if w or x:
            return "smc" if w and x else "variable" if w else "code"
        return "data" if P.song[a] else "unread"

    def entries(self, o):
        """``[[lo, hi, kind]]`` (``hi`` inclusive): object ``o``'s overrun entries, from its
        end to the furthest byte its read sites' proven ranges reach (:meth:`reach`; a store
        outside it does nothing), in runs of one :data:`ENTRIES` kind."""
        ks = [
            k for j in o["tables"] for k in self.tables[j].sites if not k[1] and k not in self.block
        ]
        top = min(max((self.reach(k) for k in ks), default=0), 0x10000)
        out = []
        for a in range(o["end"], top):
            kind_ = self.kind(a)
            if out and out[-1][2] == kind_:
                out[-1][1] = a
            else:
                out.append([a, a, kind_])
        return out

    def _overruns(self, o):
        """The accesses of object ``o``'s tables outside the bytes each indexes."""
        out = []
        for j in o["tables"]:
            t = self.tables[j]
            for k in t.sites:
                start, end = self.view(k, o)
                past = sorted(a for a in t.at[k] if not start <= a < end)
                if past:
                    b = self.site[k]["base"]
                    reach = max(self.reach(k), past[-1] + 1)
                    out.append(Overrun(k[0], k[1], b, past, reach, start, end))
        o["entries"] = self.entries(o)
        return out

    def overruns(self):
        """Every overrun, by instruction."""
        return sorted(
            (r for o in self.objects for r in o["overruns"]), key=lambda r: (r.pc, r.store)
        )

    def extent(self, pc, store):
        """``(start, end, stride, reach, base)`` of the bytes site ``(pc, store)`` indexes
        (:meth:`view`; ``end`` exclusive, ``reach`` past the last byte it may access and at
        least ``end``, :meth:`reach`), None where it is no site of an object."""
        k = (pc, store)
        n = self.of_site.get(k)
        if n is None:
            return None
        o = self.objects[n]
        start, end = self.view(k, o)
        return (
            start,
            end,
            self.tables[self.owner[k]].stride,
            max(end, self.reach(k)),
            self.site[k]["base"],
        )

    def pointers(self):
        """``[{pc, store, pointer, targets, index}]`` of each ``(zp),Y`` or ``(zp,X)`` access:
        the bytes its pointer is read from, the pointer values its certified runs take and
        the least and greatest index added to them (none to a ``(zp,X)`` pointer, whose fact
        pairs are its own address and value)."""
        out = []
        for (pc, store, i), pairs in sorted(self.P.bases.items()):
            forms = self.P.insn.get(pc)
            if not forms or forms[0]["mode"] not in ("indx", "indy") or not pairs:
                continue
            if forms[0]["mode"] == "indx":
                pairs = {(p, 0) for _, p in pairs}
            slots = self.P.slots.get(pc, [])
            held = sorted({a for j, s, at in slots if not s and j < i for a in at})
            ix = sorted({x for _, x in pairs})
            out.append(
                {
                    "pc": pc,
                    "store": store,
                    "pointer": held,
                    "targets": sorted({b for b, _ in pairs}),
                    "index": [ix[0], ix[-1]],
                }
            )
        return out

    def address_tables(self):
        """``[{pointer, lo, hi, entries}]``: each ``(zp),Y`` pointer pair whose bytes stores
        take from two indexed loads of one index (split tables of low and high bytes), the
        index values the certified runs take at the low table's load."""
        P, out = self.P, {}
        by = collections.defaultdict(list)
        for (pc, store), at in P.f.accesses.items():
            if store and len(at) == 1 and pc in P.insn:
                by[next(iter(at))].append(pc)
        for p in sorted({r["pointer"][0] for r in self.pointers() if r["pointer"]}):
            got = [self._table_loads(by.get(p + h, ())) for h in (0, 1)]
            for lo_k in got[0]:
                for hi_k in got[1]:
                    if P.index_defs(lo_k[0]) != P.index_defs(hi_k[0]):
                        continue
                    lo, hi = self.site[lo_k]["base"], self.site[hi_k]["base"]
                    entries = sorted(self.site[lo_k]["ix"])
                    out[(p, lo, hi)] = {"pointer": p, "lo": lo, "hi": hi, "entries": entries}
        return list(out.values())

    def dispatch(self):
        """``[{pc, operands, loads, entries, targets}]``: each executed ``JMP``, ``JSR`` or
        branch whose patched operand bytes (``operands``) stores take from indexed loads of one
        index definition (``loads`` per operand byte ``(pc, base, start, end)``, its object's
        extent), the index values all of them hold within their extents and code index ranges
        (``entries``) and the targets those entries give in each start state, ascending."""
        P, out = self.P, []
        by = collections.defaultdict(list)
        for (pc, store), at in P.f.accesses.items():
            if store and len(at) == 1 and pc in P.insn:
                by[next(iter(at))].append(pc)
        for pc in sorted(P.insn):
            v = P.insn[pc][0]
            rel = v["mode"] == "rel"
            if not rel and (v["mn"], v["mode"]) not in (("JMP", "abs"), ("JSR", "abs")):
                continue
            ops = [pc + k for k in range(1, 2 if rel else 3) if pc + k in P.stored]
            if not ops:
                continue
            got = self._dispatch_loads(ops, by)
            if got is None:
                continue
            loads, entries = got
            targets = set()
            for mem in P.memories:
                for i in entries:
                    opd = [mem[pc + k] for k in range(1, 2 if rel else 3)]
                    for a, (_, base, _, _) in zip(ops, loads):
                        opd[a - pc - 1] = mem[(base + i) & 0xFFFF]
                    targets.add(branch_target(pc, opd[0]) if rel else opd[0] | opd[1] << 8)
            out.append(
                {
                    "pc": pc,
                    "operands": ops,
                    "loads": loads,
                    "entries": entries,
                    "targets": sorted(targets),
                }
            )
        return out

    def _dispatch_loads(self, ops, by):
        """``(loads, entries)`` of the patched operand bytes ``ops`` (:meth:`dispatch`), every
        byte stored from one indexed load of an object, all of one index definition, the
        entries those of each load's stride and phase its code index range (or its runs) allows;
        else None."""
        P, loads, entries = self.P, [], None
        for a in ops:
            ks = self._table_loads(by.get(a, ()))
            if len(ks) != 1 or P.insn[ks[0][0]][0]["mode"] not in ("absx", "absy"):
                return None
            ext = self.extent(*ks[0])
            if ext is None:
                return None
            loads.append((ks[0][0], ext[4], ext[0], ext[1]))
            ix = min(self.site[ks[0]]["ix"])
            mine = {
                i
                for i in ((a - ext[4]) & 0xFFFF for a in range(ext[0], ext[1]))
                if (i - ix) % ext[2] == 0
            }
            if ks[0] in self.index:
                mine &= set(self.index[ks[0]].values) | set(self.site[ks[0]]["ix"])
            entries = mine if entries is None else entries & mine
        if len({P.index_defs(q) for q, _, _, _ in loads}) != 1:
            return None
        entries = sorted(i for i in entries if i < 0x100)
        return (loads, entries) if entries else None

    def _table_loads(self, stores):
        """The indexed load sites whose values the stores at ``stores`` write."""
        P, out = self.P, set()
        for pc in stores:
            reg = {"STA": "A", "STX": "X", "STY": "Y"}.get(P.insn[pc][0]["mn"])
            for d in P.sources(pc, reg) if reg else ():
                q = P.defs[d][0]
                if isinstance(q, int) and (q, False) in self.site:
                    out.add((q, False))
        return sorted(out)

    def patched(self, pc):
        """Whether a store of the runs may write an operand byte of the instruction at ``pc``."""
        n = max(v["len"] for v in self.P.insn[pc]) if pc in self.P.insn else 1
        return any(pc + k in self.P.stored for k in range(1, n))

    def code_ranges(self, got):
        """Take ``got``, the lift's index ranges (:func:`ranges.index_ranges`), the one code
        range of each instruction: ``code`` them, ``index`` each site's, ``contradicted`` the
        sites a run's index lies outside of (:func:`.flow.memory.check`)."""
        self.code = dict(got)
        self.index = {k: got[k[0]] for k in sorted(self.site) if k[0] in got}
        indices = {k: s["ix"] for k, s in self.site.items()}
        self.contradicted = [
            {"site": label(*k), "outside": out} for k, out in memory.check(got, indices)
        ]

    def range_counts(self):
        """``ranged``: the sites whose code limits their index; ``contradicted``: those a
        run's index lies outside of (:meth:`code_ranges`)."""
        return {
            "ranged": sum(r.bounded for r in self.index.values()),
            "contradicted": len(self.contradicted),
        }

    def range_json(self):
        """Per site its code's index range (:class:`ranges.Range`), and the contradictions."""
        return [
            {"site": label(*k), "pc": k[0], "store": k[1], **r.json()}
            for k, r in sorted(self.index.items())
        ]

    def counts(self):
        """``{proof kind: objects}`` of their ends, ``begin_<kind>`` of their starts and
        ``joined`` the tables the value flow joins to another's object, with ``overruns``,
        ``blocks`` and the index ranges'."""
        out = dict.fromkeys(PROOFS, 0) | {f"begin_{b}": 0 for b in BEGINS}
        for o in self.objects:
            out[o["proof"]["kind"]] += 1
            if o.get("begin"):
                out[f"begin_{o['begin']['kind']}"] += 1
        out["joined"] = sum(len(o.get("joined", ())) for o in self.objects)
        out["overruns"] = len(self.overruns())
        out |= self.entry_counts()
        out["blocks"] = len(self.block)
        out["disagreements"] = len(self.disagree)
        return out | self.range_counts()

    def entry_counts(self):
        """``entries_<kind>``: the overrun entries of each :data:`ENTRIES` kind, and
        ``volatile_entries`` the objects some of whose entries are volatile (a diagnostic)."""
        out = {f"entries_{k}": 0 for k in ENTRIES}
        for o in self.objects:
            for lo, hi, k in o.get("entries", ()):
                out[f"entries_{k}"] += hi - lo + 1
        out["volatile_entries"] = len(self.volatile_entries())
        return out

    def volatile_entries(self):
        """The objects whose overrun entries hold a volatile or stack byte: a site's proven
        index reaching I/O is likely a wrong fact (``{"start", "end", "entries"}``)."""
        return [
            {
                "start": o["start"],
                "end": o["end"],
                "entries": [e for e in o["entries"] if e[2] == "volatile"],
            }
            for o in self.objects
            if any(e[2] == "volatile" for e in o.get("entries", ()))
        ]

    def splits(self):
        """``[(low start, high start, entries)]``: the low and high byte arrays of one value,
        from the record types' words and the address tables, each byte in one pair."""
        out, used = [], set()
        pairs = [(lo, hi) for t in self.types for lo, hi in t["words"]]
        pairs += [(t["lo"], t["hi"]) for t in self.address_tables()]
        for lo, hi in sorted(set(pairs)):
            ends = [self._span_end(a) for a in (lo, hi)]
            if None in ends:
                continue
            n = min(ends[0] - lo, ends[1] - hi)
            cells = set(range(lo, lo + n)) | set(range(hi, hi + n))
            if n > 0 and not cells & used:
                used |= cells
                out.append((lo, hi, n))
        return out

    def _span_end(self, a):
        """The end of the type field starting at ``a``, else of the object holding ``a``."""
        for t in self.types:
            for f in t["fields"]:
                if f["start"] == a:
                    return f["end"]
        return next((o["end"] for o in self.objects if o["start"] <= a < o["end"]), None)

    def extents(self):
        """The objects as presentation extents, dejennings ``Extent`` fields as plain data
        (``start``, ``end``, ``stride``, ``kind``, ``high``): the :meth:`splits` a
        :meth:`dispatch` jumps through as ``split``, the rest of each object as ``bytes`` rows
        of its tables' stride where they share one, and of an object with executed code between
        its cells the bytes :func:`observed` alone."""
        if self.mapped:
            return list(mapped.presentation(self.mapped, self.mapped_fetches))
        out, taken = [], set()
        jumps = {tuple(base for _, base, _, _ in d["loads"]) for d in self.dispatch()}
        image = self.P.mem
        code = footprint(self.P.f, image)[2]
        touched = observed(self.P.f, image, self.P.volatile)
        for lo, hi, n in self.splits():
            if (lo, hi) not in jumps:
                continue
            out.append({"start": lo, "end": lo + n, "stride": 1, "kind": "split", "high": hi})
            taken |= set(range(lo, lo + n)) | set(range(hi, hi + n))
        for o in self.objects:
            if code[o["start"] : o["end"]].any():
                for e in touched:
                    lo, hi = max(e["start"], o["start"]), min(e["end"], o["end"])
                    if lo < hi:
                        out.append({**e, "start": lo, "end": hi})
                continue
            strides = {self.tables[j].stride for j in o["tables"]}
            whole = not taken & set(range(o["start"], o["end"]))
            stride = strides.pop() if whole and len(strides) == 1 else 1
            a = o["start"]
            while a < o["end"]:
                if a in taken:
                    a += 1
                    continue
                b = a
                while b < o["end"] and b not in taken:
                    b += 1
                out.append({"start": a, "end": b, "stride": stride, "kind": "bytes", "high": None})
                a = b
        return sorted(out, key=lambda e: e["start"])

    def json(self):
        """The layout as JSON-ready data: objects with their proofs, overruns and overrun
        entries, blocks."""
        objs = []
        for o in self.objects:
            tables = [
                {
                    "base": self.tables[j].base,
                    "start": self.tables[j].start,
                    "end": self.tables[j].end,
                    "stride": self.tables[j].stride,
                    "fields": self.tables[j].fields,
                    "sites": [label(*k) for k in sorted(self.tables[j].sites)],
                }
                for j in o["tables"]
            ]
            objs.append(
                {
                    "start": o["start"],
                    "end": o["end"],
                    "proof": o["proof"],
                    "begin": o.get("begin"),
                    "joined": o.get("joined", []),
                    "tables": tables,
                    "overruns": [r.json() for r in o["overruns"]],
                    "entries": o.get("entries", []),
                }
            )
        blocks = []
        for k in sorted(self.block):
            at = sorted(self.site[k]["base"] + x for x in self.site[k]["ix"])
            blocks.append({"pc": k[0], "store": k[1], "first": at[0], "last": at[-1]})
        types = [
            {
                "fields": [[f["start"], f["end"] - 1, f["tags"]] for f in t["fields"]],
                "address_sinks": _address_sinks(t["fields"]),
                "records": t["records"],
                "words": t["words"],
                "unequal": t["unequal"],
            }
            for t in self.types
        ]
        return {
            "objects": objs,
            **({"mapped": list(self.mapped)} if self.mapped else {}),
            "blocks": blocks,
            "types": types,
            "pointers": self.pointers(),
            "address_tables": self.address_tables(),
            "disagreements": self.disagree,
            "volatile_entries": self.volatile_entries(),
            "ranges": self.range_json(),
            "contradicted": self.contradicted,
            "counts": self.counts(),
        }


def stem(tag):
    """``(stem, half)`` of a word half's tag (``0`` low, ``1`` high), else None."""
    if tag in ("alo", "ahi"):
        return "address", int(tag == "ahi")
    for half, suffix in enumerate(("_LO", "_HI")):
        if tag.endswith(suffix):
            return tag[: -len(suffix)], half
    return None


def _halves(f):
    """``{(stem, half)}`` of field ``f``'s tags; an address half with each instruction taking
    it, so only the bytes of one pointer or operand pair."""
    out = set()
    for t in f["tags"]:
        h = stem(t)
        if h is not None and h[0] == "address":
            out |= {(("address", q), h[1]) for q in f.get("sinks", {}).get(t, {None})}
        elif h is not None:
            out.add(h)
    return out


def _address_sinks(fields):
    """Keep the instruction identity needed to distinguish pointer halves in JSON."""
    return {
        str(f["start"]): {
            tag: sorted(f["sinks"][tag], key=lambda pc: -1 if pc is None else pc) for tag in tags
        }
        for f in fields
        if (tags := [tag for tag in f["tags"] if tag in ("alo", "ahi")])
    }


def _lows(halves):
    return {x for x, half in halves if not half and (x, 1) not in halves}


def word_reason(record, low, high):
    """Explain an ordered pair of field starts in one serialized layout type."""
    tags = {start: names for start, _, names in record["fields"]}
    if low == high or low not in tags or high not in tags:
        return "no-shared-record"
    if [low, high] in record["words"]:
        return "paired"
    if any(low in pair or high in pair for pair in record["words"]):
        return "different-word-pair"
    return _rejection(tags[low], tags[high], record.get("address_sinks", {}), low, high)


def _rejection(lo, hi, sinks, low, high):
    left = _halves({"tags": lo, "sinks": sinks.get(str(low), {})})
    right = _halves({"tags": hi, "sinks": sinks.get(str(high), {})})
    shared = {x for x, half in left if not half and (x, 1) in right}
    if shared:
        if not shared.intersection(_lows(left)):
            return "ambiguous-low-half"
        return "unresolved-sink-pair"
    if "alo" in lo and "ahi" in hi:
        return "different-address-sinks"
    return "no-common-half-tags"


def words(fields):
    """``[[low start, high start]]``: field pairs of a type, one taken as the low half of the
    values the other is the high half of at the same sink and never as their high half; pairs
    of fields taken as one half only first, then the nearest, each field in one pair."""
    halves = [_halves(f) for f in fields]
    cands = []
    for i, h in enumerate(halves):
        lows = _lows(h)
        for j, g in enumerate(halves):
            if j != i and any((x, 1) in g for x in lows):
                cands.append((any((x, 0) in g for x in lows), abs(j - i), i, j))
    out, used = [], set()
    for _, _, i, j in sorted(cands):
        if i not in used and j not in used:
            used |= {i, j}
            out.append([fields[i]["start"], fields[j]["start"]])
    return sorted(out)


def code_ranges(P):
    """Per indexed instruction of ``P`` (a :class:`Program`) the code's index range over its
    certified graph, the bytes of its instructions no store writes its only memory."""
    if P.f.slots is None:
        return {}
    mem = P.mem
    consts = {a: mem[a] for a in P.code if a not in P.stored}
    return ranges.index_ranges(ranges.Code(P.graph.called(), memory.CodeOnly(consts, P.volatile)))


def layout(facts, images, entries, volatile, names, code=None, *, machine=None):
    """The :class:`Layout` of run ``facts`` of ``entries`` from the start ``images``,
    ``volatile`` the device ranges, ``names`` the device register at an address and ``code``
    the lift's index ranges (:func:`ranges.index_ranges`), by default :func:`code_ranges`."""
    P = Program(facts, images, entries, volatile, names)
    result = Layout(P, code_ranges(P) if code is None else code)
    if machine is not None and facts.banks is not None:
        result.mapped = tuple(mapped.indexed(facts, machine))
        result.mapped_fetches = {addr for addr, _ in facts.bank_fetches}
    return result


#: A lift's ``tables`` for no table detection: the lift uses no extent objects.
NONE = "none"


@dataclass(frozen=True)
class Span:
    """A declared table or view: ``[start, end)`` of ``stride``-byte records, its fields
    ``((offset, name), ...)`` and its views (spans inside it, each its own extent)."""

    start: int
    end: int
    stride: int = 1
    name: str | None = None
    fields: tuple = ()
    views: tuple = ()

    @classmethod
    def from_json(cls, d, stride=None):
        """The span of JSON record ``d``; ``stride`` the default (a view's: its table's)."""
        s = cls(
            start=int(d["start"]),
            end=int(d["end"]),
            stride=int(d.get("stride", stride or 1)),
            name=d.get("name"),
            fields=tuple((int(f["offset"]), f.get("name")) for f in d.get("fields", ())),
        )
        if not 0 <= s.start < s.end <= 0x10000 or s.stride < 1:
            raise ValueError(f"declared table {d}: needs 0 <= start < end <= $10000, stride >= 1")
        views = tuple(cls.from_json(v, s.stride) for v in d.get("views", ()))
        for v in views:
            if not s.start <= v.start < v.end <= s.end:
                raise ValueError(f"view ${v.start:04X}..${v.end - 1:04X} outside its table")
        return cls(**{**vars(s), "views": views})

    def json(self):
        """JSON-ready record."""
        out = {"start": self.start, "end": self.end, "stride": self.stride}
        if self.name is not None:
            out["name"] = self.name
        if self.fields:
            out["fields"] = [{"offset": o, "name": n} for o, n in self.fields]
        if self.views:
            out["views"] = [v.json() for v in self.views]
        return out


@dataclass
class Declaration:
    """An externally given table layout: ``tables`` (:class:`Span`), ``blocks`` ``[(start,
    end)]`` (a site inside one but in no one table is a block operation), and ``overruns`` ``{(pc,
    store): table start}`` the sites declared to overrun that table (None: none declared)."""

    tables: list
    blocks: list = field(default_factory=list)
    overruns: dict | None = None

    @classmethod
    def from_json(cls, d):
        """The declaration of its JSON form (docs/extents.md, *Declared tables*)."""
        over = d.get("overruns")
        return cls(
            tables=sorted((Span.from_json(t) for t in d.get("tables", ())), key=lambda t: t.start),
            blocks=sorted((int(b["start"]), int(b["end"])) for b in d.get("blocks", ())),
            overruns=(
                None
                if over is None
                else {(int(r["pc"]), bool(r["store"])): int(r["table"]) for r in over}
            ),
        )

    def json(self):
        """The JSON form."""
        out = {
            "tables": [t.json() for t in self.tables],
            "blocks": [{"start": a, "end": b} for a, b in self.blocks],
        }
        if self.overruns is not None:
            out["overruns"] = [
                {"pc": pc, "store": store, "table": t}
                for (pc, store), t in sorted(self.overruns.items())
            ]
        return out

    def spans(self):
        """Every table and view, tables first by start."""
        return [*self.tables, *(v for t in self.tables for v in t.views)]


def declaration(lay):
    """The :class:`Declaration` of layout ``lay``: each object a table of its first table's
    stride, its overrunning sites declared, its block operations' ranges blocks."""
    blocks = sorted(
        {
            (s["base"] + min(s["ix"]), s["base"] + max(s["ix"]) + 1)
            for s in (lay.site[k] for k in lay.block)
        }
    )
    return Declaration(
        tables=[Span(o["start"], o["end"], lay.tables[o["tables"][0]].stride) for o in lay.objects],
        blocks=blocks,
        overruns={(r.pc, r.store): r.start for r in lay.overruns()},
    )


class Declared(Layout):
    """The :class:`Layout` of the certified runs ``P`` over the declared tables ``decl``
    (:class:`Declaration`): each site in the table holding its lowest access (else its base),
    in the narrowest view of it holding its base (else that access); its accesses past the
    table's end its overruns; ``diagnostics`` the sites and declarations the facts contradict."""

    # pylint: disable=super-init-not-called
    def __init__(self, P, decl, code):
        self.P, self.decl = P, decl
        self._sites()
        self.code_ranges(code)
        self.loops, self.disagree, self.types, self.spans, self.diagnostics = {}, [], [], [], []
        self.copies = copies(P.graph, P.mem, self.site)
        self.block = {k for k in self.site if self._sweeps(self.addresses(k))}
        homes = collections.defaultdict(list)
        for k in sorted(self.site):
            if k not in self.block:
                home = self._home(k)
                if home is not None:
                    homes[home].append(k)
        self.homes = sorted(homes, key=lambda s: (s.start, -s.end))
        self.tables = []
        for s in self.homes:
            ks = homes[s]
            at = {k: set(self.addresses(k)) for k in ks}
            self.tables.append(
                Table(
                    base=s.start,
                    stride=s.stride,
                    sites=ks,
                    at=at,
                    fields=[o for o, _ in s.fields],
                    start=s.start,
                    reach=max(max(a) for a in at.values()) + 1,
                    end=s.end,
                    proof={
                        "kind": "declared",
                        "at": s.end,
                        "detail": f"declared {s.name or 'table'} ${s.start:04X}..${s.end - 1:04X}",
                    },
                )
            )
        self._order()
        self.objects = []
        for j, t in enumerate(self.tables):
            o = {"start": t.start, "end": t.end, "tables": [j], "reach": t.reach}
            o["proof"] = t.proof
            o["overruns"] = self._overruns(o)
            self.objects.append(o)
        self.of_site = {k: j for j, t in enumerate(self.tables) for k in t.sites}
        self._declared_overruns()

    def addresses(self, k):
        """The sorted addresses site ``k`` accesses."""
        s = self.site[k]
        return sorted(s["base"] + x for x in s["ix"])

    def _sweeps(self, at):
        """Whether accesses ``at`` lie in a declared block and in no one declared table."""
        return any(a <= at[0] and at[-1] < b for a, b in self.decl.blocks) and not any(
            t.start <= at[0] and at[-1] < t.end for t in self.decl.tables
        )

    def _diagnose(self, kind_, k, detail):
        self.diagnostics.append({"kind": kind_, "site": label(*k), "detail": detail})

    def _span_at(self, a):
        """The declared table holding address ``a``, None if none."""
        return next((t for t in self.decl.tables if t.start <= a < t.end), None)

    def _home(self, k):
        """The declared table or view site ``k`` indexes, None (a diagnostic) where none
        holds it: a declared overrun's table where the site's accesses start in it and pass
        its end."""
        at, base = self.addresses(k), self.site[k]["base"]
        want = None if self.decl.overruns is None else self.decl.overruns.get(k)
        got = [s for s in self.decl.spans() if s.start == want]
        if got and got[0].start <= at[0] < got[0].end <= at[-1]:
            return got[0]
        table = self._span_at(at[0]) or self._span_at(base)
        if table is None:
            self._diagnose(
                "unplaced", k, f"base ${base:04X} and ${at[0]:04X} lie in no declared table"
            )
            return None
        p = base if table.start <= base < table.end else at[0]
        held = [v for v in table.views if v.start <= p < v.end]
        return min(held, key=lambda v: v.end - v.start, default=table)

    def _declared_overruns(self):
        """Diagnose each declared overrun the facts contradict (no site, a block operation,
        no access past its table) and, where overruns are declared, each undeclared one."""
        if self.decl.overruns is None:
            return
        over = {(r.pc, r.store): r for r in self.overruns()}
        for k, t in sorted(self.decl.overruns.items()):
            if k not in self.site:
                why = "no indexed site of the run facts"
            elif k in self.block:
                why = "a block operation"
            elif all(s.start != t for s in self.decl.spans()):
                why = f"declared table ${t:04X} is no table"
            elif k not in over:
                why = f"no access past its table (declared ${t:04X})"
            elif over[k].start != t:
                why = f"overruns ${over[k].start:04X}, not the declared ${t:04X}"
            else:
                continue
            self._diagnose("contradicted", k, why)
        for k in sorted(set(over) - set(self.decl.overruns)):
            r = over[k]
            self._diagnose("undeclared", k, f"accesses past ${r.start:04X}..${r.end - 1:04X}")

    def counts(self):
        """``{proof kind: objects}`` (all ``declared``), with ``overruns``, ``blocks`` and
        ``diagnostics``."""
        return (
            {
                **dict.fromkeys(PROOFS, 0),
                "declared": len(self.objects),
                "overruns": len(self.overruns()),
                "blocks": len(self.block),
                "disagreements": 0,
                "diagnostics": len(self.diagnostics),
            }
            | self.entry_counts()
            | self.range_counts()
        )

    def json(self):
        """:meth:`Layout.json` with each object's name and the ``diagnostics``."""
        out = super().json()
        for o, s in zip(out["objects"], self.homes):
            if s.name is not None:
                o["name"] = s.name
        out["diagnostics"] = self.diagnostics
        return out


def declared(facts, images, entries, volatile, names, code, tables):
    """The :class:`Declared` layout of run ``facts`` (as :func:`layout`, ``code`` the lift's
    index ranges) over ``tables``, a :class:`Declaration` or its JSON form."""
    decl = tables if isinstance(tables, Declaration) else Declaration.from_json(tables)
    return Declared(Program(facts, images, entries, volatile, names), decl, code)


def observed(facts, image, volatile=()):
    """Presentation extents for an observation, without inferring object bounds.

    Join adjacent data bytes only where a single access site touched both. Omit
    instruction bytes, the hardware stack and caller-supplied volatile ranges.
    """
    loaded, stored, code = footprint(facts, image)
    data = (loaded | stored) & ~code
    data[0x100:0x200] = False
    for lo, hi in volatile:
        data[lo:hi] = False
    joins = set()
    for addresses in facts.accesses.values():
        at = frozenset(addresses)
        joins.update(a for a in at if a and a - 1 in at)
    out = []
    for a in data.nonzero()[0].tolist():
        if a in joins and data[a - 1]:
            out[-1]["end"] = a + 1
        else:
            out.append({"start": a, "end": a + 1, "stride": 1, "kind": "bytes", "high": None})
    return out
