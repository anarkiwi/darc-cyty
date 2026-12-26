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


def test_a_pointer_only_jumped_through_is_read():
    """A ``JMP (ind)`` reads the pointer bytes play stores: cells, never unread."""
    lay, lb = layout_of(S.VECTOR)
    got = C.cells(lay)
    assert {lb["vec"], lb["vec"] + 1} <= got.at.keys() and not got.unread


def test_a_patched_operand_of_each_voice_copy_is_one_field():
    """Per-voice copies of a routine, each counting its own patched operand down in a run of
    two instructions: the operands are one field over three records."""
    lay, lb = layout_of(S.VOICES)
    got = C.cells(lay)
    ops = [lb[f"v{k}"] + 1 for k in range(3)]
    assert got.field_of(ops) is not None and not set(ops) & set(got.scalars)


def test_dispatch_tables_give_each_patched_jump_s_targets_within_their_extents():
    """The ``JMP`` whose operand the split tables patch dispatches over every entry of their
    extents: the handler the runs never take among its targets."""
    lay, lb = layout_of(S.DISPATCH)
    d = only(lay.dispatch())
    assert d["pc"] == lb["go"] and d["operands"] == [lb["go"] + 1, lb["go"] + 2]
    assert [(q, b) for q, b, _, _ in d["loads"]] == [
        (lb["ld"], lb["lo"]),
        (lb["lh"], lb["hi"]),
    ]
    assert [(s, e) for _, _, s, e in d["loads"]] == [
        (lb["lo"], lb["lo"] + 4),
        (lb["hi"], lb["hi"] + 4),
    ]
    assert d["entries"] == [0, 1, 2, 3]
    assert d["targets"] == [lb["hd0"], lb["hd1"], lb["hd2"], lb["hd3"]]
    assert not only(layout_of(S.POINTERS)[0].address_tables())["entries"] == []
    assert not layout_of(S.POINTERS)[0].dispatch()


def test_dispatches_sharing_a_table_take_the_entries_their_own_index_ranges_allow():
    """Two dispatches through one table: the unguarded one over every entry, the one past a
    ``CPY #2`` / ``BCC`` guard only over entries 2 and up, never the handlers below."""
    lay, lb = layout_of(S.SHARED_DISPATCH)
    got = {d["pc"]: d for d in lay.dispatch()}
    assert sorted(got) == [lb["ja"], lb["jg"]]
    assert {q for d in got.values() for q, _, _, _ in d["loads"]} == {lb["la"], lb["lg"]}
    assert {(s, e) for d in got.values() for _, _, s, e in d["loads"]} == {
        (lb["tab"], lb["tab"] + 4)
    }
    assert got[lb["ja"]]["entries"] == [0, 1, 2, 3]
    assert got[lb["ja"]]["targets"] == [lb[f"h{k}"] for k in range(4)]
    assert got[lb["jg"]]["entries"] == [2, 3]
    assert got[lb["jg"]]["targets"] == [lb["h2"], lb["h3"]]


def test_the_immediates_one_copy_patches_are_one_field_and_synth_s_object():
    """The copies' immediate operands one copy's store patches are one field over the copies
    though the others are never stored, and one of synth's objects, as each table's extent
    is."""
    lay, lb = layout_of(S.VOICE2)
    ops = [lb[f"v{k}"] + 1 for k in range(3)]
    assert lb["v0"] + 1 not in lay.P.stored and lb["v2"] + 1 in lay.P.stored
    assert ops in [sorted(o) for o in C.objects(lay)]
    assert C.cells(lay, masks.mask(at=ops)).field_of(ops) is not None
    assert C.cells(lay).field_of(ops) is None
    lay, lb = layout_of(S.DISPATCH)
    assert range(lb["lo"], lb["lo"] + 4) in C.objects(lay)


def test_synth_bounds_are_the_layout_s_objects_dispatch_tables_and_tables():
    """:func:`cells.synth_bounds` takes a layout and gives synth's keyword arguments."""
    lay, lb = layout_of(S.DISPATCH)
    got = C.synth_bounds(lay)
    assert got == {"objects": C.objects(lay), "dispatch": lay.dispatch(), "tables": C.tables(lay)}
    assert only(got["dispatch"])["pc"] == lb["go"]


def test_a_load_s_table_is_every_entry_of_its_extent():
    """The run reads one entry of a table the code indexes four of: a load's table bytes
    are its extent's four, not the one entry the run reads."""
    lay, lb = layout_of(S.REACH)
    assert dict(C.tables(lay))[lb["rd"]] == list(range(lb["tab"], lb["pad"]))


def test_each_load_of_parallel_arrays_has_its_own_array():
    """Loads of parallel arrays, one past their entries, each have their own array's
    bytes, not the next array's they overrun into."""
    lay, lb = layout_of(S.PARALLEL)
    got = dict(C.tables(lay))
    assert got[lb["lo"]] == list(range(lb["alo"], lb["ahi"]))
    assert got[lb["hi"]] == list(range(lb["ahi"], lb["pad"]))
