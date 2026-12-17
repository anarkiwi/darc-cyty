# darc-cyty

The memory model of a 6502 program, usually a C64 SID playroutine, from its certified run facts:
tables and their extents, overrun entries, mirrored variables and self-modified cells, records,
and external memory assertions with their contradictions with the facts.

The stack it belongs to, its job in it and the rules it follows are described in deity-informant's
[docs/stack.md](https://github.com/anarkiwi/deity-informant/blob/main/docs/stack.md).

## Documentation

- [docs/extents.md](docs/extents.md): `darc_cyty.extents`, table extents and their proofs,
  overrun entries by kind, record types, pointers, address tables, dispatch tables and declared
  tables.
- [docs/cells.md](docs/cells.md): `darc_cyty.cells`, scalar cells, record fields, view bytes,
  the mirrors of cell stores a view read sees, and awhbitahl synth's bounds (`synth_bounds`).

## Install

```
pip install darc-cyty
```

Python 3.12 or later, Linux.

## Development

```
pip install -e '.[dev]'
./check.sh
```

`check.sh` runs black, pylint, pysayme in behaviour mode and the tests with coverage.
