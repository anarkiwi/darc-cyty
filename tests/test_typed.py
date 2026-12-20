"""Observed pointer consumers and snapshot-based VIC roles."""

from dataclasses import replace
from types import SimpleNamespace

import pytest
from awhbitahl.facts import Facts

from darc_cyty.typed import rows


def example(rts=False, split=False, jump=False):
    mem = bytearray(65536)
    hi = 0x3010 if split else 0x3001
    if rts:
        ops = "bd 01 30 48 bd 00 30 48 60"
        path = [0, 3, 4, 7, 8]
        accesses = {(0, False): {hi, hi + 2}, (4, False): {0x3000, 0x3002}}
    else:
        use = "6c fb 00" if jump else "b1 fb"
        ops = f"bd 00 30 85 fb bd {hi&255:02x} 30 85 fc {use}"
        path = [0, 3, 5, 8, 10]
        accesses = {
            (0, False): {0x3000, 0x3002},
            (5, False): {hi, hi + 2},
            (3, True): {251},
            (8, True): {252},
            (10, False): {0x4101, 0x4204},
        }
    data = bytes.fromhex(ops)
    mem[: len(data)] = data
    mem[hi], mem[hi + 2] = 0x41, 0x42
    edges = set(zip(path, path[1:]))
    targets = {0x4100 + rts, 0x4200 + rts}
    if rts or jump:
        edges.update((path[-1], t) for t in targets)
    return mem, Facts(
        executed=frozenset(path) | targets,
        edges=edges,
        accesses=accesses,
        fetches={p: {mem[p]} for p in path},
    )


@pytest.mark.parametrize("kind", ["words", "rts", "code"])
def test_words(kind):
    mem, facts = example(rts=kind == "rts", jump=kind == "code")
    got = [r for r in rows(facts, mem) if r["start"] == 0x3000]
    assert len(got) == 1 and (got[0]["end"], got[0]["kind"], got[0]["stride"]) == (0x3004, kind, 2)
    assert "pointer word" in got[0]["name"]
    facts = replace(facts, edges=frozenset())
    assert all(r["kind"] == "bytes" for r in rows(facts, mem))


def test_split():
    mem, facts = example(split=True)
    names = {r["start"]: r["name"] for r in rows(facts, mem)}
    assert "pointer low (high $3012)" in names[0x3002]
    assert "pointer high (low $3000)" in names[0x3010]
    facts.accesses[5, False].remove(0x3012)
    assert all("pointer" not in r["name"] for r in rows(facts, mem))


@pytest.mark.parametrize(
    "case", ["modified", "index", "consumer", "target", "mixed", "store", "overlap"]
)
def test_ambiguous(case):
    mem, facts = example(rts=case == "target")
    if case == "modified":
        facts.accesses[13, True] = {0x3000}
    if case == "index":
        mem[5] = 0xB9
        facts.fetches[5] = {0xB9}
    if case == "consumer":
        facts.accesses[10, False] = {0x7000}
    if case == "target":
        facts = replace(facts, edges=facts.edges - {(8, 0x4101)})
    if case == "mixed":
        facts.fetches[0].add(0xEA)
    if case == "store":
        facts.accesses[8, True] = {253}
    if case == "overlap":
        facts = replace(facts, executed=facts.executed | {0x3001})
    assert all("pointer" not in r["name"] for r in rows(facts, mem))


def test_vic():
    mem = bytearray(65536)
    state = SimpleNamespace(vic=bytearray(64), cia2=bytes([2, 0, 3]))
    state.vic[0x11], state.vic[0x15], state.vic[0x18] = 16, 1, 16
    mem[0x47F8] = 0x80
    facts = Facts(accesses={(1, True): {0x4400, 0x47F8, 0x47F9, 0x6000, 0x603F, 0x400}})
    got = {r["start"]: r["name"] for r in rows(facts, mem, state=state)}
    assert "screen matrix" in got[0x4400]
    assert "sprite 0 pointer" in got[0x47F8]
    assert "sprite 0 data" in got[0x6000]
    assert got[0x400] == got[0x603F] == got[0x47F9] == "observed data"
    state.vic[0x15] = 0
    assert not any("sprite" in r["name"] for r in rows(facts, mem, state=state))
    assert not rows(Facts(), mem, state=state)
