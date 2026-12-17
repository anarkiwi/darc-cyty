"""Memory cells (``docs/cells.md``): scalars, record fields over code copies, view bytes, unread
cells, and the mirrors of cell stores a view read sees; pointers and address tables."""

import numpy as np
from cloudchaymber import masks

import programs as S
from certified import layout_of, only
from darc_cyty import cells as C


def test_scalars_fields_views_and_unread():
    """A counter is a scalar; the copies' bytes are one field over three records; the table's
    bytes are view bytes; a byte stored and never read is unread."""
    lay, lb = layout_of(S.CELLS)
    got = C.cells(lay)
    assert lb["cnt"] in got.scalars
    ((bases, fields),) = got.structs
    assert bases.tolist() == [lb["v0"] + 1, lb["v1"] + 1, lb["v2"] + 1] and fields == [0]
    assert got.at[lb["v1"] + 1] == (0, 1, 0)
    assert got.field_of([lb["v0"] + 1, lb["v2"] + 1])[:2] == (0, 0)
    assert got.field_of([lb["v0"] + 1, lb["cnt"]]) is None
    assert got.unread == [lb["gone"]]
    assert got.why[lb["tab"]] == C.INDEXED and lb["tab"] not in got.at
    counts = got.counts(np.ones(0x10000, bool))
    assert counts["scalars"] == len(got.scalars) and counts["fields"] == 3
    assert counts["unread"] == 1


def test_a_cell_store_a_view_read_sees_is_mirrored():
    """The table's load reads past its end into the patched operand: the store of that cell
    is mirrored into the table's view, always inside its span; the json lists it."""
    lay, lb = layout_of(S.CELLS)
    got = C.cells(lay)
    m = only(got.mirrors_of(lb["pat"]))
    assert (m.lo, m.hi, m.load, m.base) == (lb["op"] + 1, lb["op"] + 1, lb["rd"], lb["tab"])
    assert m.always and m.span[0] == lb["tab"] and m.span[1] >= lb["op"] + 1
    assert m.first == lb["tab"]
    assert got.json()["mirrors"] == [m.json()]
    assert not got.unmirrorable


def test_overrun_entries_by_kind():
    """The table's overrun entries are code and self-modified code, never song data."""
    lay, lb = layout_of(S.CELLS)
    o = only([o for o in lay.objects if o["start"] == lb["tab"]])
    kinds = {k for _, _, k in o["entries"]}
    assert "smc" in kinds and "data" not in kinds


def test_pointers_and_address_tables():
    """A ``(zp),Y`` load's pointer, from the split tables its pair is stored from: its
    targets are the values the runs take, the tables their low and high bytes."""
    lay, lb = layout_of(S.POINTERS)
    p = only(lay.pointers())
    assert p["pc"] == lb["rd"] and p["pointer"] == [0xFB, 0xFC]
    assert p["targets"] == [lb["d0"], lb["d1"]] and p["index"] == [0, 0]
    t = only(lay.address_tables())
    assert (t["pointer"], t["lo"], t["hi"], t["entries"]) == (0xFB, lb["lo"], lb["hi"], [0, 1])
    assert lay.json()["address_tables"] == [t]


def test_an_access_reaching_one_address_per_record_is_a_field():
    """One routine's access at a record offset in ``X``, its addresses seven apart, is a field
    of the records; an access whose addresses are adjacent is a view's."""
    lay, lb = layout_of(S.RECORDS)
    got = C.cells(lay, masks.mask(at=range(lb["recs"], lb["recs"] + 21)))
    ((bases, fields),) = got.structs
    assert bases.tolist() == [lb["recs"] + 1, lb["recs"] + 8, lb["recs"] + 15] and fields == [0]
    assert got.field_of([lb["recs"] + 1, lb["recs"] + 8, lb["recs"] + 15])[:2] == (0, 0)


def test_a_patched_operand_fetched_as_code_is_read():
    """An operand play stores and its instruction fetches is a cell, never unread."""
    lay, lb = layout_of(S.PATCHED)
    got = C.cells(lay)
    assert lb["op"] + 1 in got.at and lb["op"] + 1 not in got.unread


def test_a_patched_operand_of_each_voice_copy_is_one_field():
    """Per-voice copies of a routine, each counting its own patched operand down in a run of
    two instructions: the operands are one field over three records."""
    lay, lb = layout_of(S.VOICES)
    got = C.cells(lay)
    ops = [lb[f"v{k}"] + 1 for k in range(3)]
    assert got.field_of(ops) is not None and not set(ops) & set(got.scalars)
