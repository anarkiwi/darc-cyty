"""Why a byte is what the memory model makes it (docs/because.md)."""

import json

import programs as S
from certified import layout_of
from darc_cyty import cells as C
from darc_cyty.because import because, cell_because, layout_because


def test_an_array_ends_at_the_next_and_names_the_sites_of_both():
    """The first array ends at the second's start: its end names the second's sites at that
    byte, and the byte read past the first array is an overrun entry of it."""
    lay, lb = layout_of(S.PARALLEL)
    rec = layout_because(lay, lb["alo"])
    assert rec["object"] == [lb["alo"], lb["ahi"]]
    assert rec["end"]["kind"] == "anchor" and rec["end"]["at"] == lb["ahi"]
    assert {"pc": lb["hi"], "store": False, "addrs": [lb["ahi"]], "role": "index"} in rec["end"][
        "by"
    ]
    assert {"pc": lb["lo"], "store": False, "addrs": [lb["alo"]], "role": "index"} in rec["by"]
    past = layout_because(lay, lb["pad"])
    assert past["entry"]["kind"] == "data"
    assert {"pc": lb["hi"], "store": False, "addrs": [lb["pad"]], "role": "index"} in past["by"]
    json.dumps(rec)


def test_the_parallel_array_ends_with_its_family_s_sites():
    """The second array's end is its index family's domain: the sites indexing it decide."""
    lay, lb = layout_of(S.PARALLEL)
    end = layout_because(lay, lb["ahi"])["end"]
    assert end["kind"] == "parallel"
    assert [k["pc"] for k in end["by"]] == [lb["hi"]]


def test_cells_name_their_class_and_the_accesses_that_decide():
    """A counter is a scalar its accesses reach; a copy's byte a field; a table byte a view;
    a byte stored and never read unread; the patched operand's store mirrored."""
    lay, lb = layout_of(S.CELLS)
    got = C.cells(lay)
    cnt = because(lay, got, lb["cnt"])
    assert cnt["class"] == "scalar" and cnt["kind"] == "variable"
    assert {"pc": lb["play"], "store": True, "addrs": [lb["cnt"]], "role": "store"} in cnt["by"]
    assert because(lay, got, lb["v1"] + 1)["class"] == "field"
    tab = because(lay, got, lb["tab"])
    assert (tab["class"], tab["why"]) == ("view", "indexed")
    assert any(k["pc"] == lb["rd"] for k in tab["by"])
    assert cell_because(got, lb["gone"])["class"] == "unread"
    (m,) = because(lay, got, lb["op"] + 1)["mirror"]
    assert (m["pc"], m["load"]) == (lb["pat"], lb["rd"])
    json.dumps(cnt)


def test_a_table_ending_at_code_names_the_instruction_fetched_there():
    """A table read up to a subroutine that runs ends there: its end is that instruction."""
    lay, lb = layout_of(S.INTO_CODE)
    end = layout_because(lay, lb["tab"])["end"]
    assert (end["kind"], end["at"]) == ("executed", lb["sub"])
    assert end["by"] == [{"pc": lb["sub"], "store": False, "addrs": [lb["sub"]], "role": "fetch"}]
