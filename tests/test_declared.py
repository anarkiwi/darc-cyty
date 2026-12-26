"""Declared tables (``docs/extents.md``, *Declared tables*): a layout given from outside in
place of the detected one, its sites placed and its overruns computed from the run facts, its
disagreements with them diagnostics."""

import json

import pytest

import programs as S
from certified import declared_of, layout_of
from darc_cyty import extents


def table(start, end, **kw):
    """A declared table's JSON."""
    return {"start": start, "end": end, **kw}


def stores_tables(lb):
    """STORES' two arrays as detection finds them, with their overrunning sites."""
    return {
        "tables": [table(lb["src"], lb["dst"]), table(lb["dst"], lb["after"] + 1)],
        "overruns": [{"pc": lb["rd"], "store": False, "table": lb["src"]}],
    }


def parallel_tables(lb):
    """PARALLEL's two arrays as detection finds them."""
    return {"tables": [table(lb["alo"], lb["ahi"]), table(lb["ahi"], lb["ahi"] + 3)]}


@pytest.mark.parametrize("src,tables", [(S.STORES, stores_tables), (S.PARALLEL, parallel_tables)])
def test_declaring_the_detected_tables_gives_the_detected_objects(src, tables):
    """Tables declared as detection finds them give the detected objects and overruns, the
    objects ``declared``."""
    got, _ = declared_of(src, tables)
    want, _ = layout_of(src)
    assert {o["proof"]["kind"] for o in got.objects} == {"declared"}
    assert [(o["start"], o["end"]) for o in got.objects] == [
        (o["start"], o["end"]) for o in want.objects
    ]
    assert [o["overruns"] for o in got.objects] == [o["overruns"] for o in want.objects]
    assert [o["entries"] for o in got.objects] == [o["entries"] for o in want.objects]
    assert not got.diagnostics and got.counts()["declared"] == len(want.objects)


def test_a_detected_layout_declares_itself():
    """A detected layout's declaration (its objects, overruns and blocks) round-trips through
    its JSON form and places every site as detection does."""
    lay, lb = layout_of(S.SWEEP)
    decl = extents.declaration(lay)
    assert extents.Declaration.from_json(json.loads(json.dumps(decl.json()))) == decl
    assert decl.blocks == [(lb["buf"], lb["buf"] + 6)]
    again, _ = declared_of(S.SWEEP, lambda _: decl)
    assert again.block == lay.block and again.of_site.keys() == lay.of_site.keys()
    assert not again.overruns() and not again.diagnostics


def test_a_shorter_declared_table_reads_on_into_its_overrun_entries():
    """A first array declared one entry short has its read past it reach song data up to the
    second, and a second declared one entry long none."""
    lay, lb = declared_of(
        S.PARALLEL,
        lambda lb: {"tables": [table(lb["alo"], lb["alo"] + 2), table(lb["ahi"], lb["ahi"] + 4)]},
    )
    lo, ahi = lb["alo"], lb["ahi"]
    assert [(o["start"], o["end"]) for o in lay.objects] == [(lo, lo + 2), (ahi, ahi + 4)]
    assert lay.objects[0]["entries"] == [[lo + 2, ahi, "data"]]
    [r] = lay.overruns()
    assert (r.pc, r.past, r.reach) == (lb["lo"], [lo + 2, ahi], ahi + 1)


def test_a_store_past_a_shorter_declared_table_overruns_it():
    """A declared end stands where the runs store past it: the store is an overrun, a
    diagnostic where overruns are declared and it is not."""
    lay, lb = declared_of(
        S.STORES,
        lambda lb: {
            "tables": [table(lb["src"], lb["dst"]), table(lb["dst"], lb["after"])],
            "overruns": [{"pc": lb["rd"], "store": False, "table": lb["src"]}],
        },
    )
    [r] = [r for r in lay.overruns() if r.store]
    assert (r.pc, r.past, r.end) == (lb["wr"], [lb["after"]], lb["after"])
    assert [(d["kind"], d["site"]) for d in lay.diagnostics] == [
        ("undeclared", extents.label(lb["wr"], True))
    ]


def test_a_record_table_reads_on_past_its_last_record():
    """A table of two-byte records read past its end reaches the byte its index reaches past
    the last record, its overrun entry song data."""
    lay, lb = declared_of(S.TYPED, lambda lb: {"tables": [table(lb["cnt"], lb["hi"], stride=2)]})
    [r] = lay.overruns()
    assert (r.pc, r.past, r.start, r.end) == (lb["rd"], [lb["hi"]], lb["cnt"], lb["hi"])
    assert r.reach == lb["hi"] + 1 and lay.extent(lb["rd"], False)[2] == 2
    assert lay.json()["objects"][0]["entries"] == [[lb["hi"], lb["hi"], "data"]]


def test_a_site_takes_the_narrowest_view_holding_its_base():
    """A site based in a view of a table overruns the view, not the table; with the table
    alone nothing overruns."""
    lay, lb = declared_of(
        S.TYPED,
        lambda lb: {
            "tables": [
                table(
                    lb["lo"],
                    lb["end"],
                    name="lohi",
                    views=[
                        table(lb["lo"], lb["hi"] + 1, name="wide"),
                        table(lb["lo"], lb["hi"], name="lo"),
                    ],
                )
            ]
        },
    )
    [r] = lay.overruns()
    assert (r.start, r.end, r.reach) == (lb["lo"], lb["hi"], lb["hi"] + 1)
    assert lay.json()["objects"][0]["name"] == "lo"
    flat, _ = declared_of(S.TYPED, lambda lb: {"tables": [table(lb["lo"], lb["end"])]})
    assert not flat.overruns() and flat.counts()["declared"] == 1


def test_contradicted_unplaced_and_undeclared_sites_are_diagnostics():
    """A declared overrun of a site that stays inside its table, of no site, or of another
    table than the one it overruns, an overrun not declared, and a site no declared table
    holds are each a diagnostic, not dropped."""
    lay, lb = declared_of(
        S.STORES,
        lambda lb: {
            "tables": [table(lb["src"], lb["dst"])],
            "overruns": [
                {"pc": lb["play"], "store": False, "table": lb["src"]},
                {"pc": lb["rd"], "store": False, "table": lb["dst"]},
            ],
        },
    )
    got = {(d["kind"], d["site"]) for d in lay.diagnostics}
    assert got == {
        ("contradicted", extents.label(lb["play"], False)),
        ("contradicted", extents.label(lb["rd"], False)),
        ("unplaced", extents.label(lb["wr"], True)),
    }
    assert lay.counts()["diagnostics"] == 3 and lay.json()["diagnostics"] == lay.diagnostics
    assert lay.extent(lb["wr"], True) is None
    lay, lb = declared_of(
        S.STORES,
        lambda lb: {
            "tables": [table(lb["src"], lb["after"] + 1)],
            "overruns": [{"pc": lb["rd"], "store": False, "table": lb["src"]}],
            "blocks": [],
        },
    )
    assert [(d["kind"], d["site"]) for d in lay.diagnostics] == [
        ("contradicted", extents.label(lb["rd"], False))
    ]
    lay, lb = declared_of(
        S.STORES,
        lambda lb: {
            "tables": [table(lb["src"], lb["dst"]), table(lb["dst"], lb["after"])],
            "overruns": [
                {"pc": lb["rd"], "store": False, "table": 0x10},
                {"pc": lb["wr"], "store": True, "table": lb["src"]},
            ],
        },
    )
    kinds = sorted((d["kind"], d["site"], d["detail"]) for d in lay.diagnostics)
    assert kinds == [
        ("contradicted", extents.label(lb["rd"], False), "declared table $0010 is no table"),
        (
            "contradicted",
            extents.label(lb["wr"], True),
            f"overruns ${lb['dst']:04X}, not the declared ${lb['src']:04X}",
        ),
    ]
    lay, lb = declared_of(
        S.STORES,
        lambda lb: {"tables": [table(lb["src"], lb["dst"]), table(lb["dst"], lb["after"])]},
    )
    assert not lay.diagnostics and len(lay.overruns()) == 2
    lay, lb = declared_of(
        S.STORES,
        lambda lb: {
            "tables": [table(lb["src"], lb["dst"]), table(lb["dst"], lb["after"])],
            "overruns": [{"pc": lb["wr"], "store": True, "table": lb["dst"]}],
        },
    )
    assert [(d["kind"], d["site"], d["detail"]) for d in lay.diagnostics] == [
        (
            "undeclared",
            extents.label(lb["rd"], False),
            f"accesses past ${lb['src']:04X}..${lb['dst'] - 1:04X}",
        )
    ]


def test_a_declared_block_is_no_table_access():
    """A site sweeping a declared block across a table's end is a block operation: no
    table's, no overrun; a declared overrun of it is a diagnostic."""
    clr = layout_of(S.SWEEP)[0].block
    lay, lb = declared_of(
        S.SWEEP,
        lambda lb: {
            "tables": [table(lb["buf"], lb["tab"]), table(lb["tab"], lb["end"])],
            "blocks": [{"start": lb["buf"], "end": lb["end"]}],
            "overruns": [{"pc": k[0], "store": k[1], "table": lb["buf"]} for k in clr],
        },
    )
    assert lay.block == set(clr) and not lay.overruns() and lay.counts()["blocks"] == 1
    assert [o["start"] for o in lay.objects] == [lb["tab"]]
    assert [d["detail"] for d in lay.diagnostics] == ["a block operation"]


@pytest.mark.parametrize(
    "bad",
    [
        {"tables": [{"start": 5, "end": 5}]},
        {"tables": [{"start": 0, "end": 4, "stride": 0}]},
        {"tables": [{"start": 0, "end": 4, "views": [{"start": 2, "end": 6}]}]},
    ],
)
def test_a_malformed_declaration_is_refused(bad):
    """An empty or reversed range, a stride below one or a view outside its table."""
    with pytest.raises(ValueError):
        extents.Declaration.from_json(bad)


def test_the_json_form_round_trips_names_fields_and_views():
    """A declaration's JSON form keeps its names, fields, views (their stride their table's
    unless given) and overruns."""
    d = {
        "tables": [
            {
                "start": 16,
                "end": 28,
                "stride": 3,
                "name": "voice",
                "fields": [{"offset": 0, "name": "lo"}, {"offset": 2, "name": "ctl"}],
                "views": [{"start": 19, "end": 28, "stride": 3, "name": "rest"}],
            }
        ],
        "blocks": [{"start": 16, "end": 40}],
        "overruns": [{"pc": 4096, "store": True, "table": 16}],
    }
    decl = extents.Declaration.from_json(d)
    assert decl.json() == d and decl.tables[0].views[0].stride == 3
    assert decl.overruns == {(4096, True): 16}
    assert extents.Declaration.from_json({}).json() == {"tables": [], "blocks": []}


def partial_tables(lb):
    """PARTIAL's records declared up to the end of the partial third one, and the table after
    them."""
    return {
        "tables": [
            table(lb["voice"], lb["after"], stride=3, name="voice"),
            table(lb["after"], lb["end"], stride=3),
        ]
    }


def test_a_field_past_a_partial_last_record_reaches_the_next_table():
    """A field the partial last record holds reads inside it; a field past its end, and the
    next record's field read from its base, reach the next table's bytes, the records' overrun
    entries song data where a run reads them, unread between."""
    lay, lb = declared_of(S.PARTIAL, partial_tables)
    v = lb["voice"]
    assert [lay.extent(lb[k], False)[3] for k in ("in", "past", "nxt")] == [v + 8, v + 9, v + 11]
    assert [(r.pc, r.past, r.reach) for r in lay.overruns()] == [
        (lb["past"], [v + 8], v + 9),
        (lb["nxt"], [v + 10], v + 11),
    ]
    assert lay.json()["objects"][0]["entries"] == [
        [v + 8, v + 8, "data"],
        [v + 9, v + 9, "unread"],
        [v + 10, v + 10, "data"],
    ]


def test_a_detected_partial_last_record_declares_itself():
    """Detection ends PARTIAL's records at the partial third one, each field reaching on past
    it; its declaration keeps that end and the same reaches."""
    lay, lb = layout_of(S.PARTIAL)
    v = lb["voice"]
    decl = extents.declaration(lay)
    assert (decl.tables[0].start, decl.tables[0].end, decl.tables[0].stride) == (v, v + 8, 3)
    again, _ = declared_of(S.PARTIAL, lambda _: decl)
    for k in ("in", "past", "nxt"):
        assert again.extent(lb[k], False) == lay.extent(lb[k], False)
    assert [lay.extent(lb[k], False)[3] for k in ("in", "past", "nxt")] == [v + 8, v + 9, v + 11]
