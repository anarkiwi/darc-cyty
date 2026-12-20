"""Layout of a PSID whose init copies the player into RAM under the KERNAL."""

import struct

from awhbitahl import banked, provenance, runfacts
from jennings import acme

from darc_cyty import because, cells, extents
from tools import psid


def test_player_under_kernal():
    source = """
        * = $1000
init    lda #$2f
        sta $00
        lda #$35
        sta $01
        ldx #end-source-1
copy    lda source,x
        sta $e000,x
        dex
        bpl copy
        rts
source
        !pseudopc $e000 {
play    ldx #1
next    lda notes,x
        sta $d400,x
        dex
        bpl next
        rts
notes   !byte $34,$12
        }
end
"""
    body, labels = acme.assemble(source)
    header = struct.pack(">4s7H", b"PSID", 2, 124, 0x1000, labels["init"], labels["play"], 1, 1)
    image, init, play = psid.load(header.ljust(124, b"\0") + body)
    (state,) = provenance.starts(image, init, psid.IO, accs=[0])
    mem = bytes(state.memory)
    assert mem[:2] == b"\x2f\x35"
    machine = banked.Map({(7, play): bytes(8192)}, {(5, 0xD400): 32})
    facts = runfacts.certify([mem], play, psid.IO, machine=machine)
    assert facts.slots is None
    assert facts.banks[play] == {5}

    lay = extents.layout(facts, [mem], [play], psid.IO, None)
    notes = labels["notes"]
    assert lay.P.code == set(range(play, notes))
    assert [lay.kind(a) for a in range(notes, notes + 3)] == ["data", "data", "unread"]
    assert not lay.code
    assert lay.P.f is facts and facts.slots is None
    assert not lay.json()["objects"]
    assert because(lay, cells.cells(lay), notes)["kind"] == "data"
