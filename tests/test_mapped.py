"""Mapped extents only project observed RAM rows."""

from types import SimpleNamespace

from awhbitahl.banked import Map

from darc_cyty import mapped


def test_under_rom():
    machine = Map({(7, 0xA000): b"rom"}, {(7, 0xD000): 1})
    assert mapped.space(machine, 7, 1) == "port"
    assert mapped.space(machine, 7, 0xD000, True) == "io"
    facts = SimpleNamespace(
        bank_bases={
            (2048, store, bank, 0, 0xA000 + i): {(0xA000, i)}
            for store, bank, indices in (
                (False, 7, [0, 1, 2]),
                (True, 7, [0, 1, 3]),
                (False, 6, [0, 2, 4]),
            )
            for i in indices
        }
    )
    rows = list(mapped.indexed(facts, machine))
    assert [(r["bank"], r["space"], r["stride"], r["indices"]) for r in rows] == [
        (6, "ram", 2, [0, 2, 4]),
        (7, "rom", 1, [0, 1, 2]),
        (7, "ram", 1, [0, 1]),
        (7, "ram", 1, [3]),
    ]
    assert list(mapped.presentation(rows, {0xA001})) == [
        {"start": 40960, "end": 40961, "stride": 1, "kind": "bytes", "high": None}
    ]
