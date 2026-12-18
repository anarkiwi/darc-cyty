"""Why a byte is what the memory model makes it (docs/because.md): its object and the facts that
end it, its cell class, its overrun entry and its mirror, each with the fact keys that decided."""

from .cells import INDEXED, POINTER, WHY

__all__ = ["because", "cell_because", "layout_because"]


def _key(pc, store, addrs, role):
    return {
        "pc": int(pc),
        "store": bool(store),
        "addrs": sorted(int(a) for a in addrs),
        "role": role,
    }


def _object(lay, addr):
    return next((o for o in lay.objects if o["start"] <= addr < o["end"]), None)


def _sites(lay, o):
    """``[(table, site)]`` of object ``o``."""
    return [(lay.tables[j], k) for j in o["tables"] for k in lay.tables[j].sites]


def _covering(lay, a):
    """The executed instruction whose bytes hold ``a``."""
    return next(
        (
            pc
            for pc in range(a, a - 3, -1)
            if pc in lay.P.insn and pc + lay.P.insn[pc][0]["len"] > a
        ),
        a,
    )


def _end_by(lay, o):
    """The fact keys that set object ``o``'s end, by its proof's kind."""
    proof = o["proof"] or {}
    kind, at = proof.get("kind"), proof.get("at")
    if kind == "anchor":
        got = [
            _key(k[0], k[1], [a for a in t.at[k] if a == at] or [at], "index")
            for t in lay.tables
            if t.start == at
            for k in sorted(t.sites)
        ]
        for (pc, store, _), pairs in sorted(lay.P.f.bases.items()):
            if any(b == at for b, _ in pairs) and pc in lay.P.insn:
                if lay.P.insn[pc][0]["mode"] in ("indy", "indx"):
                    got.append(_key(pc, store, [at], "base"))
        return got
    if kind == "executed":
        return [_key(_covering(lay, at), False, [at], "fetch")]
    if kind == "written":
        return [
            _key(k[0], True, [at], "store")
            for t in lay.tables
            for k in sorted(t.sites)
            if k[1] and at in t.at[k]
        ]
    if kind == "volatile":
        return []
    return [
        _key(k[0], k[1], sorted(t.at[k]), "index")
        for t, k in sorted(_sites(lay, o), key=lambda e: e[1])
    ]


def layout_because(lay, addr):
    """``{"addr", "object", "by", "end", "entry"}`` of byte ``addr`` in the layout ``lay``: the
    object holding it (``[start, end)``, None outside one), the indexed sites reaching it, the
    proof that ends its object with the fact keys behind it, and the overrun entry it is."""
    by = [
        _key(k[0], k[1], [addr], "store" if k[1] else "index")
        for t in lay.tables
        for k in sorted(t.sites)
        if addr in t.at[k]
    ]
    o = _object(lay, addr)
    end = None
    if o is not None:
        end = {**(o["proof"] or {}), "by": _end_by(lay, o)}
    entry = next(
        (
            {"lo": lo, "hi": hi, "kind": kind, "object": [ob["start"], ob["end"]]}
            for ob in lay.objects
            for lo, hi, kind in ob.get("entries", ())
            if lo <= addr <= hi
        ),
        None,
    )
    return {
        "addr": addr,
        "object": None if o is None else [o["start"], o["end"]],
        "by": by,
        "end": end,
        "entry": entry,
    }


def cell_because(got, addr):
    """``{"addr", "class", "why", "mirror"}`` of byte ``addr`` in the cell decisions ``got``
    (:class:`darc_cyty.cells.Cells`): scalar, field, unread, view or byte, the :data:`WHY` of a
    byte, and the mirrored stores that write it."""
    why = WHY[int(got.why[addr])]
    if addr in got.at:
        cls = "scalar" if got.at[addr] is None else "field"
    elif addr in got.unread:
        cls = "unread"
    elif got.why[addr] in (INDEXED, POINTER):
        cls = "view"
    else:
        cls = "byte"
    mirror = [m.json() for m in got.mirrors if m.lo <= addr <= m.hi]
    return {"addr": addr, "class": cls, "why": why, "mirror": mirror}


def because(lay, got, addr):
    """The record of byte ``addr`` (docs/because.md): :func:`layout_because` and
    :func:`cell_because` as one, the accesses of the facts reaching it in ``by`` where no
    indexed site does, and its byte kind (``Layout.kind``) where it is no cell."""
    rec = {**layout_because(lay, addr), **cell_because(got, addr)}
    if not rec["by"]:
        rec["by"] = [
            _key(pc, store, [addr], "store" if store else "load")
            for (pc, store), at in sorted(lay.P.f.accesses.items())
            if addr in at
        ]
    if rec["entry"] is not None and rec["class"] in ("byte", "view"):
        rec["class"] = "overrun entry"
    rec["kind"] = lay.kind(addr)
    return rec
