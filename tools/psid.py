"""darc-cyty's model of a PSID tune's play: init run from the image, play certified from the
state it leaves (awhbitahl, forever), the layout and cells of those facts and ``because``.

Usage: ``python tools/psid.py SIDFILE [--song N] [--at ADDR ...] [--json OUT]``."""

import argparse
import json
import pathlib
import sys

from awhbitahl import provenance, runfacts
from pypsid import SidFile

from darc_cyty import because
from darc_cyty import cells as C
from darc_cyty import extents

#: The C64's I/O: VIC, SID, colour RAM and the CIAs.
IO = ((0xD000, 0xE000),)


def load(data):
    """``(image, init, play)`` of PSID file bytes ``data``: its data placed at its load address
    in an image of the whole address space."""
    sid = SidFile.parse(data)
    at = sid.load_address
    img = bytearray(0x10000)
    img[at : at + len(sid.image)] = sid.image[: 0x10000 - at]
    return bytes(img), sid.header.init_address or at, sid.header.play_address


def model(data, song=1):
    """``(layout, cells, play)`` of PSID file bytes ``data`` for ``song`` (from 1)."""
    img, init, play = load(data)
    (state,) = provenance.starts(img, init, IO, accs=[song - 1])
    mem = bytes(state.memory)
    facts = runfacts.certify([mem], play, IO)
    lay = extents.layout(facts, [mem], [play], IO, None)
    return lay, C.cells(lay), play


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sid")
    ap.add_argument("--song", type=int, default=1)
    ap.add_argument("--at", nargs="*", default=(), help="addresses (hex) to explain")
    ap.add_argument("--json", help="write the layout, cells and records here")
    args = ap.parse_args(argv)
    lay, got, _ = model(pathlib.Path(args.sid).read_bytes(), args.song)
    records = {a: because(lay, got, int(a, 16)) for a in args.at}
    for a, rec in records.items():
        print(f"${int(a, 16):04X}", json.dumps(rec))
    if args.json:
        out = {"layout": lay.json(), "cells": got.json(), "because": records}
        pathlib.Path(args.json).write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
