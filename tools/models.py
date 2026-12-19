"""Dump the memory model of every test fixture program as JSON, to compare dependency versions.

Usage: ``python tools/models.py OUT.json``; then ``python tools/models.py --diff A.json B.json``
names each fixture whose ``layout.json``, ``dispatch`` or ``cells.json`` differs and how."""

import argparse
import json
import pathlib
import sys

from tqdm import tqdm

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent / "tests"))

# pylint: disable=wrong-import-position
import programs as S  # noqa: E402
from certified import layout_of  # noqa: E402

from darc_cyty import cells as C  # noqa: E402


def fixtures():
    """``{name: source}`` of the fixture programs that define ``play``."""
    return {
        k: v
        for k, v in sorted(vars(S).items())
        if k.isupper() and isinstance(v, str) and "play" in v
    }


def models():
    """``{name: {"layout", "dispatch", "cells"}}``: each fixture's layout, dispatch and cells."""
    out = {}
    for name, src in tqdm(fixtures().items(), desc="fixtures", unit="program"):
        lay, _ = layout_of(src)
        out[name] = {
            "layout": lay.json(),
            "dispatch": lay.dispatch(),
            "cells": C.cells(lay).json(),
        }
    return json.loads(json.dumps(out))


def diff(a, b):
    """``[(name, part, keys)]``: the fixtures, parts and top-level keys differing between them."""
    got = []
    for name in sorted(set(a) | set(b)):
        for part in ("layout", "dispatch", "cells"):
            x, y = a.get(name, {}).get(part, {}), b.get(name, {}).get(part, {})
            if isinstance(x, list) or isinstance(y, list):
                keys = [] if x == y else ["*"]
            else:
                keys = sorted(k for k in set(x) | set(y) if x.get(k) != y.get(k))
            if keys:
                got.append((name, part, keys))
    return got


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("files", nargs="+")
    ap.add_argument("--diff", action="store_true")
    args = ap.parse_args(argv)
    if args.diff:
        a, b = (json.loads(pathlib.Path(f).read_text(encoding="utf-8")) for f in args.files[:2])
        rows = diff(a, b)
        for name, part, keys in rows:
            print(f"{name} {part}: {', '.join(keys)}")
        print(f"{len(rows)} differing of {len(set(a) | set(b))} fixtures")
        return 1 if rows else 0
    pathlib.Path(args.files[0]).write_text(
        json.dumps(models(), indent=1, sort_keys=True), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
