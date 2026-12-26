"""Table extents (``docs/extents.md``): each indexed table's start and end from the code's
dataflow over certified run facts (anchors, code index ranges, value flow, parallel arrays of an
index family, records), block sweeps and overrun entries by kind."""

import subprocess
import sys
from dataclasses import replace

import pytest

import programs as S
from certified import IO, assemble, certify, inputs, layout_of, names, object_at, only
from darc_cyty import extents


def test_parallel_arrays_end_at_the_next_and_share_its_domain():
    """Two arrays one counter indexes are parallel: the first ends at the second's start, its
    anchor, the second after as many entries; a read past either reaches as far as the
    counter's code range, its overrun entries song data."""
    lay, lb = layout_of(S.PARALLEL)
    lo, hi = object_at(lay, lb["alo"]), object_at(lay, lb["ahi"])
    assert (lo["end"], hi["end"]) == (lb["ahi"], lb["ahi"] + 3)
    assert (lo["proof"]["kind"], hi["proof"]["kind"]) == ("anchor", "parallel")
    over = {(r.pc, r.store): (r.past, r.reach) for r in lay.overruns()}
    assert over == {
        (lb["lo"], False): ([lb["ahi"]], lb["ahi"] + 1),
        (lb["hi"], False): ([lb["pad"]], lb["pad"] + 1),
    }
    assert lay.extent(lb["lo"], False) == (lb["alo"], lb["ahi"], 1, lb["ahi"] + 1, lb["alo"])
    assert (lo["entries"], hi["entries"]) == (
        [[lb["ahi"]] * 2 + ["data"]],
        [[lb["pad"]] * 2 + ["data"]],
    )
    assert lay.counts()["parallel"] == lay.counts()["anchor"] == 1
    assert lay.counts()["overruns"] == 2 and lay.counts()["entries_data"] == 2
    _, rng, _ = only(lay.families())
    assert rng == {lb["alo"]: (0, 3), lb["ahi"]: (0, 3)}


@pytest.mark.parametrize("gap", ["LDA gap,Y", "LDA gap"])
def test_an_array_read_over_fewer_entries_bounds_no_wider_one_of_its_family(gap):
    """An array its guard reads over three entries, whether a table follows it or not, ends no
    array of its index family the runs index over four: no site overruns, so the last entry
    each stores is its own."""
    lay, lb = layout_of(S.UNEVEN.replace("LDA gap,Y", gap))
    got = {n: object_at(lay, lb[n])["end"] - lb[n] for n in ("level", "wave", "out")}
    assert got == {"level": 3, "wave": 4, "out": 4}
    assert not lay.overruns()


def test_bases_over_disjoint_index_values_are_offset_views_of_one_array():
    """Sites a family applies to bases further apart than a stride over disjoint index values
    view one array: neither bounds the other and nothing overruns."""
    lay, lb = layout_of(S.OFFSET)
    _, rng, ks = only(lay.families())
    assert rng == {lb["tab"]: (0, 1), lb["tab"] + 5: (2, 7)}
    arr = only(lay.arrays(rng, ks))
    assert arr[1] == [lb["tab"], lb["tab"] + 5]
    assert not lay.overruns() and lay.counts()["parallel"] == 0


def test_a_byte_named_only_by_an_absolute_operand_is_no_anchor():
    """A byte the code names only as an absolute operand starts no table: the counter's
    table runs on to where the value flow of its index ends, and nothing overruns."""
    lay, lb = layout_of(S.TYPED)
    o = object_at(lay, lb["lo"])
    assert o["end"] == lb["lo"] + 4 and o["proof"]["kind"] == "flow"
    assert not lay.overruns() and len(lay.objects) == 1


def test_a_loop_sweeping_across_a_table_is_a_block_operation():
    """A loop clearing a buffer through the next table's bytes is a block operation over
    both, not an overrun of the buffer, and the table keeps its extent."""
    lay, lb = layout_of(S.SWEEP)
    clr = next(pc for pc in lay.P.insn if lay.P.insn[pc][0]["mn"] == "STA" and pc < lb["rd"])
    assert lay.block == {(clr, True)} and lay.counts()["blocks"] == 1
    assert not lay.overruns()
    assert object_at(lay, lb["tab"])["end"] == lb["tab"] + 3
    assert lay.json()["blocks"] == [
        {"pc": clr, "store": True, "first": lb["buf"], "last": lb["buf"] + 5}
    ]


@pytest.mark.parametrize("zero", ["LDA #0\n        TAX", "LDA cnt\n        AND #0\n        TAX"])
def test_a_loop_from_a_computed_first_index_is_a_block_operation(zero):
    """A clearing loop whose counter starts from a transferred or masked zero sweeps the table
    after its buffer as one starting from an immediate does: every store is made, no overrun."""
    lay, lb = layout_of(S.SWEEP.replace("LDX #0\n        LDA #0", zero))
    assert lay.block == {(lb["clr"], True)} and not lay.overruns()
    assert object_at(lay, lb["tab"])["end"] == lb["tab"] + 3


def test_a_sweep_the_code_does_not_bound_is_no_block_operation():
    """A counter the code lets past the values the runs take proves no sweep: its store stays
    its buffer's."""
    src = S.SWEEP.replace("CPX #6", "CPX top").replace(
        "cnt:    !byte 0", "cnt: !byte 0\ntop: !byte 6"
    )
    lay, _ = layout_of(src)
    assert not lay.block


def test_kinds_name_a_word_half_or_a_role():
    """A device register's kind is its word half by name, else a control value; address,
    index and code tags are their own."""
    got = [extents.kind(t) for t in ("SID_V_FREQ_LO", "SID_V_FREQ_HI", "SID_V_CTRL")]
    assert got == ["lo", "hi", "ctl"]
    got = [extents.kind(t) for t in ("alo", "ahi", "index", "opcode")]
    assert got == ["lo", "hi", "index", "opcode"]
    assert extents.gcd_stride([4, 10, 22]) == 6 and extents.gcd_stride([3]) == 1


@pytest.mark.parametrize("src", [S.OFFSET, S.SWEEP])
def test_tables_no_access_overruns_have_no_overrun_sites(src):
    """Where nothing overruns, the layout reports no overrun and no unenforced site."""
    lay, _ = layout_of(src)
    assert lay.json()["counts"]["overruns"] == 0


def test_a_pointer_x_selects_ends_no_table_at_the_pointers():
    """``(zp,X)``'s fact pairs give the pointer's own address and its value: the pointers are
    one table play steps, no anchor inside it, and the targets are the values."""
    img, lb = assemble(S.POINTERS_X)
    img = bytearray(img)
    img[0xF0:0xF6] = 0, 0x20, 0, 0x21, 0, 0x22
    img = bytes(img)
    lay = extents.layout(certify(img, lb), [img], [lb["play"]], [IO], names)
    o = object_at(lay, 0xF0)
    assert o["end"] > 0xF4 and not lay.overruns()
    [p] = [p for p in lay.pointers() if p["pc"] == lb["rd"]]
    assert p["pointer"] == list(range(0xF0, 0xF6)) and p["index"] == [0, 0]
    assert p["targets"] == [h << 8 | n for h in (0x20, 0x21, 0x22) for n in range(1, 5)]


def test_an_array_play_stores_is_a_variable_entry_of_the_array_before_it():
    """A read one past an array into the next, which play stores, reaches a variable; the
    store one past the domain the two share is an entry of the second."""
    lay, lb = layout_of(S.STORES)
    over = {(r.pc, r.store): (r.past, r.reach) for r in lay.overruns()}
    assert over == {(lb["rd"], False): ([lb["dst"]], lb["dst"] + 1)}
    assert object_at(lay, lb["dst"])["end"] == lb["after"] + 1
    assert object_at(lay, lb["src"])["entries"] == [[lb["dst"], lb["dst"], "variable"]]
    assert lay.counts()["entries_variable"] == 1 and not lay.counts()["entries_data"]


def test_a_read_past_a_table_into_code_reaches_code_and_self_modified_entries():
    """A table ending where executed code starts reads on into an opcode play never writes,
    then into an operand it stores: a code entry and a self-modified one."""
    lay, lb = layout_of(S.CODE)
    o = object_at(lay, lb["tab"])
    assert (o["end"], o["proof"]["kind"]) == (lb["tail"], "executed")
    assert o["entries"] == [[lb["tail"], lb["tail"], "code"], [lb["tail"] + 1] * 2 + ["smc"]]
    [r] = lay.overruns()
    assert (r.pc, r.past, r.reach) == (lb["rd"], [lb["tail"], lb["tail"] + 1], lb["tail"] + 2)
    assert lay.counts()["entries_code"] == lay.counts()["entries_smc"] == 1


def test_parallel_arrays_are_fields_of_one_record_type_with_its_words():
    """An index family's adjacent arrays are the fields of one record type over its index
    domain; a low and a high byte field of the same values are one word."""
    lay, lb = layout_of(S.PARALLEL)
    t = only(lay.types)
    assert [(f["start"], f["end"]) for f in t["fields"]] == [
        (lb["alo"], lb["ahi"]),
        (lb["ahi"], lb["ahi"] + 3),
    ]
    assert t["records"] == 3 and t["words"] == [[lb["alo"], lb["ahi"]]]
    assert lay.json()["types"][0]["fields"][0] == [lb["alo"], lb["ahi"] - 1, ["V_LO"]]
    assert not layout_of(S.OFFSET)[0].types and not layout_of(S.TYPED)[0].types


def test_a_word_pairs_a_low_field_with_a_high_field_of_its_values():
    """A field taken only as low halves pairs with a field taken as their high halves, one
    never taken as low halves first, each field in one pair; address halves pair only at one
    sink; fields of other values or of no halves pair with none."""
    fields = [
        {"start": 1, "tags": ["X_LO"]},
        {"start": 2, "tags": ["Y_HI"]},
        {"start": 3, "tags": ["X_HI", "X_LO"]},
        {"start": 4, "tags": ["alo"]},
        {"start": 5, "tags": ["ahi", "index"]},
        {"start": 6, "tags": ["X_HI"]},
    ]
    assert extents.words(fields) == [[1, 6], [4, 5]]
    ptrs = [
        {"start": 1, "tags": ["alo"], "sinks": {"alo": {0x10}}},
        {"start": 2, "tags": ["ahi"], "sinks": {"ahi": {0x20}}},
        {"start": 3, "tags": ["ahi"], "sinks": {"ahi": {0x10}}},
    ]
    assert extents.words(ptrs) == [[1, 3]]
    assert extents.stem("SID_V_FREQ_HI") == ("SID_V_FREQ", 1) and extents.stem("index") is None


def test_a_compare_or_mask_limiting_the_index_bounds_a_table():
    """An index the code compares with an immediate before the access, or masks, bounds the
    table it reads: its code index range ends it where no anchor comes first."""
    lay, lb = layout_of(S.GUARDED)
    gd, mk = lay.code[lb["gd"]], lay.code[lb["mk"]]
    assert gd.values[-1] + 1 == 3 and mk.values[-1] + 1 == 2
    assert any("compares X with #$03" in w for w in gd.why)
    assert object_at(lay, lb["tab"])["proof"]["kind"] == "anchor"
    two = object_at(lay, lb["two"])
    assert two["end"] == lb["two"] + 2 and two["proof"]["kind"] == "range"
    assert lay.counts()["range"] == 1 and lay.counts()["disagreements"] == 0


def test_a_code_range_past_where_the_value_flow_ends_a_table_is_a_disagreement():
    """A masked index the code lets past the end its value flow gives is reported, not
    chosen between."""
    src = S.TYPED.replace(
        "rd:     LDA lo,X", "        TXA\n        AND #7\n        TAX\nrd:     LDA lo,X"
    )
    lay, lb = layout_of(src)
    [d] = lay.json()["disagreements"]
    assert (d["proof"], d["end"], d["guard"]) == ("flow", lb["lo"] + 4, lb["lo"] + 8)
    assert lay.counts()["disagreements"] == 1


def test_a_table_the_run_reads_one_entry_of_spans_its_code_range():
    """A selector the song holds masked to two bits: the run reads one entry, the code four,
    and the table holds all four (``range``), the byte after it its own."""
    lay, lb = layout_of(S.REACH)
    o = object_at(lay, lb["tab"])
    assert (o["end"], o["proof"]["kind"]) == (lb["pad"], "range")
    assert lay.site[(lb["rd"], False)]["ix"] == {3} and not lay.overruns()


def test_a_table_starts_at_its_base_where_the_run_reads_it_from_its_second_entry():
    """A counter wrapping from one never reads the first entry the code indexes from: the
    table starts at its base (``base``) and its index's value flow ends it."""
    lay, lb = layout_of(S.LATE)
    o = object_at(lay, lb["tab"])
    assert min(lay.site[(lb["rd"], False)]["ix"]) == 1
    assert (o["begin"]["kind"], o["end"], o["proof"]["kind"]) == ("base", lb["pad"], "flow")


def test_a_read_below_its_base_starts_the_table_where_the_code_range_does():
    """``tab-1,Y`` over one to three starts its table at ``tab`` (``range``), which ends the
    table before it there (``anchor``)."""
    lay, lb = layout_of(S.EARLY)
    prev, tab = object_at(lay, lb["prev"]), object_at(lay, lb["tab"])
    assert (prev["end"], prev["proof"]["kind"]) == (lb["tab"], "anchor")
    assert (tab["begin"]["kind"], tab["end"]) == ("range", lb["pad"])
    assert lay.counts()["begin_range"] == 1 and not lay.overruns()


def test_a_table_the_code_starts_splits_a_neighbour_read_across_it():
    """An index the song loads reads across a neighbour the code starts one above its base:
    the two are objects of their own, the read past the first reading on into the
    neighbour's bytes, as far as the indexes the runs take reach."""
    lay, lb = layout_of(S.SPLIT)
    tab, nxt = object_at(lay, lb["tab"]), object_at(lay, lb["next"])
    assert (tab["end"], tab["proof"]["kind"], nxt["begin"]["kind"]) == (
        lb["next"],
        "anchor",
        "range",
    )
    [r] = lay.overruns()
    assert (r.pc, r.past, r.reach) == (lb["rd"], [lb["next"] + 1], lb["next"] + 2)


def test_records_their_stores_step_across_hold_the_views_of_one_record():
    """Records a routine's stores step over are one object, the second and third record's own
    parallel views held in it: no store overruns the first record."""
    lay, lb = layout_of(S.RECORD_VIEWS)
    o = object_at(lay, lb["recs"])
    assert o["end"] == lb["end"] and not lay.overruns()
    assert lay.of_site[lb["v1"], False] == lay.of_site[lb["v2"], False] == lay.objects.index(o)


def test_interleaved_fields_hold_the_views_of_their_later_records():
    """Two fields one index stores, a record and a voice in it, are records though the voice
    steps by one: the low field does not end at the high one, nor either at a later record's
    own view, so every store is made in the object."""
    lay, lb = layout_of(S.INTERLEAVED)
    o = object_at(lay, lb["lo"])
    assert o["end"] == lb["end"] and not lay.overruns()
    sites = [(lb["wl"], True), (lb["wh"], True), (lb["v1"], False), (lb["v2"], False)]
    assert {lay.of_site[k] for k in sites} == {lay.objects.index(o)}


def test_an_array_stored_across_the_next_holds_it_whatever_the_code_lets_its_index_be():
    """Where the code lets the index onto the next array's bytes, the runs' stores across it
    still show one object."""
    lay, lb = layout_of(S.INTERLEAVED.replace("AND #$FC", "AND #$FE"))
    assert object_at(lay, lb["lo"])["end"] == lb["end"] and not lay.overruns()


@pytest.mark.parametrize(
    "src, last",
    [
        (S.INTO_TABLE, 2),
        (S.INTO_OPERAND, 3),
        (S.INTO_POINTED, 2),
        (S.INTO_DOMAIN, 2),
        (S.INTO_RECORD, 2),
    ],
    ids=["table", "executed", "pointer", "domain", "range"],
)
def test_no_evidence_ends_a_table_before_a_byte_its_runs_store(src, last):
    """The start of another table, an executed byte, a pointer's base, an index family's domain
    and a site's code range each end a table only past the last byte its runs store."""
    lay, lb = layout_of(src)
    site = (lb["wr"], True)
    assert max(lay.site[site]["ix"]) == last
    start, end, *_ = lay.extent(*site)
    assert start == lb["arr"] and end > lb["arr"] + last
    assert not [r for r in lay.overruns() if r.store]


def test_a_store_into_a_volatile_byte_past_a_table_is_not_the_tables():
    """An array ends at a volatile byte its stores reach: the byte is a device's."""
    lay, lb = layout_of(S.STORES.replace("LDA after", "LDA src").replace("dst:", "*=$BFFD\ndst:"))
    o = object_at(lay, lb["dst"])
    assert (o["end"], o["proof"]["kind"]) == (IO[0], "volatile")
    assert [(r.pc, r.past) for r in lay.overruns() if r.store] == [(lb["wr"], [IO[0]])]


def test_an_array_holds_the_view_of_its_later_entries_its_stores_reach():
    """The later entries of an array, stored from a base far below them, are the array's where
    its own stores write them: each array keeps its three entries."""
    lay, lb = layout_of(S.OFFSET_VIEW)
    lo, hi = object_at(lay, lb["lo"]), object_at(lay, lb["hi"])
    assert (lo["end"], hi["end"]) == (lb["hi"], lb["end"])
    assert lay.of_site[lb["va"], True] == lay.objects.index(lo)
    assert not lay.overruns()


def test_an_index_the_song_loads_is_bounded_by_the_indexes_the_runs_take():
    """An index loaded from the song's sequence, every byte to the code, takes at the table read
    the indexes the certified runs take there: they end its table (``flow``). The sequence's
    last entry, loaded on a row that skips the read, bounds nothing."""
    lay, lb = layout_of(S.FLOW)
    k = (lb["rd"], False)
    assert lay.values(k) == list(range(256))
    assert lay.values(k, flow=True) == sorted(lay.site[k]["ix"]) == [0, 1, 2]
    o = object_at(lay, lb["tab"])
    assert (o["end"], o["proof"]["kind"]) == (lb["pad"], "flow")
    assert lay.reach(k) == lb["pad"] and not lay.overruns()
    assert not lay.disagree and lay.counts()["flow"] == 1


def test_a_routine_called_with_its_callers_index_takes_each_callers_runs():
    """A routine reading a table by the index its callers pass takes the indexes the runs
    take at it from every call: the cursor's and, on the one frame that calls it again,
    three past the cursor's value there, not past every value the cursor takes."""
    lay, lb = layout_of(S.CALLED)
    assert lay.values((lb["rd"], False), flow=True) == [0, 1, 2, 3]
    g = lay.P.graph.called()
    assert g.maydef == {lb["get"]: {0}} and lb["get"] + 6 in g.rets
    assert lay.reach((lb["rd"], False)) == lb["pad"]
    o = object_at(lay, lb["tab"])
    assert (o["end"], o["proof"]["kind"]) == (lb["pad"], "flow")


def test_a_return_the_runs_take_elsewhere_keeps_its_edges():
    """A routine whose return the runs take to no return node of its callers (it pushed
    another address) is no call: its call and return stay the runs' edges, so the code's
    range over them never reaches the index its caller would set."""
    lay, lb = layout_of(S.JUMPS)
    g = lay.P.graph.called()
    assert not g.calls and not g.rets and g.succ[lb["tgt"] - 1] == [lb["tgt"]]
    k = (lb["rd"], False)
    assert lay.values(k) == lay.values(k, flow=True) == [2]
    assert not lay.contradicted


def test_a_record_the_next_table_cuts_keeps_its_fields_before_it():
    """Records of three bytes, two fields read, end at the next table's start inside the
    last record, and neither field reads past it."""
    lay, lb = layout_of(S.RECORD)
    o = object_at(lay, lb["rec"])
    assert (o["end"], o["proof"]["kind"]) == (lb["nxt"], "anchor")
    [t] = [lay.tables[j] for j in o["tables"]]
    assert t.stride == 3
    assert not lay.overruns() and not o["entries"]


def test_a_branch_on_a_loaded_entry_keeps_the_indexes_whose_entries_take_it():
    """A branch on an entry loaded by the row cursor sends play to row zero on the negative
    entry: the runs read the table only at rows of positive entries, so the value flow ends
    the table before the row the cursor's code range still reaches."""
    lay, lb = layout_of(S.PATH)
    k = (lb["rd"], False)
    assert lay.values(k, flow=True) == [0, 1]
    assert 2 in lay.values(k)
    o = object_at(lay, lb["tab"])
    assert (o["end"], o["proof"]["kind"]) == (lb["tab"] + 2, "flow")


def test_a_table_past_one_its_object_does_not_hold_is_its_own_object():
    """A table's value flow running through the first of two parallel arrays into the second
    holds the first and stops at the second, its partner: the table past them is no table of
    its object, each object holding its tables' bytes."""
    lay, lb = layout_of(S.ACROSS)
    got = {o["start"]: [lay.tables[j].start for j in o["tables"]] for o in lay.objects}
    assert got == {lb["t"]: [lb["t"], lb["alo"]], lb["ahi"]: [lb["ahi"]], lb["u"]: [lb["u"]]}
    for o in lay.objects:
        assert all(o["start"] <= lay.tables[j].start < o["end"] for j in o["tables"])


@pytest.mark.parametrize("module", ["cloudchaymber.masks", "darc_cyty.extents"])
def test_imports_first(module):
    """Each module imports first in a fresh interpreter: extents and masks form no cycle."""
    subprocess.run([sys.executable, "-c", f"import {module}"], check=True)


def test_an_access_is_named_by_its_direction_and_instruction():
    """A store is W and a load R, before its instruction's address."""
    assert extents.label(0x1234, True) == "W$1234" and extents.label(0x10, False) == "R$0010"


def test_a_layout_without_code_ranges_works_them_out_itself():
    """Given no code ranges, the layout takes the code's own over its certified graph: the
    selector masked to two bits still ends its table at the code's four entries."""
    args, lb = inputs(S.REACH)
    lay = extents.layout(*args[:-1])
    o = object_at(lay, lb["tab"])
    assert (o["end"], o["proof"]["kind"]) == (lb["pad"], "range")
    assert object_at(extents.layout(*args[:-1], {}), lb["tab"])["proof"]["kind"] != "range"


def test_presentation_extents_split_words_and_keep_record_strides():
    """The low and high arrays a jump goes through are one split extent, those of pointers to
    data bytes; a table of records is rows of its stride."""
    lay, lb = layout_of(S.DISPATCH)
    [jump] = [e for e in lay.extents() if e["kind"] == "split"]
    assert (jump["start"], jump["end"], jump["high"]) == (lb["lo"], lb["hi"], lb["hi"])
    lay, lb = layout_of(S.POINTERS)
    assert lay.splits() == [(lb["lo"], lb["hi"], 2)]
    assert {e["kind"] for e in lay.extents()} == {"bytes"}
    assert {lb["lo"], lb["hi"]} <= {a for e in lay.extents() for a in range(e["start"], e["end"])}
    lay, _ = layout_of(S.RECORDS)
    [rec] = lay.extents()
    assert rec["kind"] == "bytes" and rec["stride"] == 7 and rec["end"] - rec["start"] == 21


def test_presentation_extents_leave_the_code_between_a_tables_cells():
    """A counter in each voice block is one table of the blocks' length, over their code: only
    the counters are presented as data, not the code between them, run or not."""
    lay, lb = layout_of(S.THREADED)
    o = object_at(lay, lb["c0"])
    assert o["start"] < lb["u1"] < lb["u2"] < o["end"]
    cells = [(e["start"], e["end"]) for e in lay.extents()]
    assert [c for c in cells if c[0] != lb["cnt"]] == [
        (lb[c], lb[c] + 1) for c in ("c0", "c1", "c2")
    ]


def test_a_table_written_through_one_index_and_read_through_a_related_one_is_one_object():
    """Stores at the selected index and the byte after it, and a load one below at that index
    plus one, index one object over the table's bytes they reach: none overruns it."""
    lay, lb = layout_of(S.RELATED)
    o = object_at(lay, lb["tbl"])
    assert o["end"] == lb["end"]
    sites = {k for j in o["tables"] for k in lay.tables[j].sites}
    assert sites == {(lb["wa"], True), (lb["wb"], True), (lb["rd"], False)}
    assert not o["overruns"] and not lay.overruns()
    assert lay.kind(lb["tbl"] + 2) == lay.kind(lb["tbl"] + 7) == "variable"


def test_word_reason():
    """The persisted matching wins over tags and a low half must be exclusive."""
    record = {
        "fields": [
            [1, 1, ["X_LO"]],
            [2, 2, ["X_HI"]],
            [3, 3, ["X_LO", "X_HI"]],
            [4, 4, ["Y_HI"]],
            [5, 5, ["X_HI"]],
        ],
        "words": [[1, 2]],
    }
    assert extents.word_reason(record, 1, 2) == "paired"
    assert extents.word_reason(record, 1, 5) == "different-word-pair"
    assert extents.word_reason(record, 3, 5) == "ambiguous-low-half"
    assert extents.word_reason(record, 3, 4) == "no-common-half-tags"
    assert extents.word_reason(record, 3, 6) == "no-shared-record"


def test_serialized_pointer_sinks():
    """Address bytes consumed by different instructions do not form one pointer."""
    lay, _ = layout_of(S.PARALLEL)
    t = only(lay.types)
    for field, tag, pc in zip(t["fields"], ("alo", "ahi"), (16, 32)):
        field.update(tags=[tag], sinks={tag: {pc}})
    t["words"] = extents.words(t["fields"])
    record = only(lay.json()["types"])
    low, high = (f["start"] for f in t["fields"])
    assert extents.word_reason(record, low, high) == "different-address-sinks"
    del record["address_sinks"]
    assert extents.word_reason(record, low, high) == "unresolved-sink-pair"


def test_coincident_starts_are_one_view():
    """The lower bound of an offset access brings it to the same start as the direct one."""
    lay, lb = layout_of(S.COINCIDENT)
    assert not lay.types
    assert {(t.start, t.end) for t in lay.tables} == {(lb["tab"], lb["tab"] + 4)}


def test_disjoint_offset_views_require_a_domain_covering_both_starts():
    """The near arm's two bytes cannot bound the far arm or the four-entry parallel array."""
    lay, lb = layout_of(S.DISJOINT)
    assert lay.extent(lb["far"], False)[:2] == (lb["tab"] + 7, lb["other"])
    assert object_at(lay, lb["other"])["end"] == lb["other"] + 4
    assert not lay.overruns()


def test_combined_fields_cannot_join_views_across_executed_code():
    """A byte view changes the record stride and exposes an executed byte in the gap."""
    lay, lb = layout_of(S.EXECUTED_GAP)
    assert object_at(lay, lb["other"])["end"] == lb["other"] + 1
    assert object_at(lay, lb["tab"])["end"] <= lb["other"]


def test_code_is_read_from_a_start_image_that_ran_it():
    """An instruction whose first start image holds none of the opcodes the runs fetched there is
    decoded from the image that does: its base is that image's operand."""
    src = """
play:   LDX #$02
at:     LDA tab,X
        STA $C002
        RTS
tab:    !byte 1,2,3
"""
    second, lb = assemble(src)
    first = bytearray(second)
    first[lb["at"] : lb["at"] + 3] = bytes([0xEA, 0xEA, 0xEA])
    facts = replace(certify(second, lb), fetches={lb["at"]: frozenset({0xBD})})
    images = [bytes(first), second]
    assert extents.executed_image(facts, images) == second
    P = extents.Program(facts, images, [lb["play"]], [IO])
    assert [v["mode"] for v in P.insn[lb["at"]]] == ["absx"]
    lay = extents.layout(facts, images, [lb["play"]], [IO], names, {})
    assert object_at(lay, lb["tab"])["start"] == lb["tab"]
    assert P.memories == images
