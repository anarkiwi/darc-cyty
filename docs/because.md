# Because

`darc_cyty.because` says why a byte is what the memory model makes it, and names the fact
keys that decided. It runs on the `Layout` (docs/extents.md) and the `Cells`
(docs/cells.md) that are already computed; it decides nothing anew. This is the darc-cyty part
of the triage tooling (gravity-inversion `docs/triage.md`, G3).

```
because(layout, cells, addr) ->
{"addr": 4617,
 "object": [4132, 4153] | null,           # [start, end) of the object holding it
 "by": [{"pc": 6752, "store": true, "addrs": [4617], "role": "index|store|load"}],
 "end": {"kind": "anchor|range|flow|parallel|executed|written|volatile|claimed|declared",
         "at": 4153, "detail": "...",
         "by": [{"pc": 5453, "store": false, "addrs": [4153], "role": "index|base|fetch|store"}]} | null,
 "entry": {"lo": 4153, "hi": 4155, "kind": "data", "object": [4132, 4153]} | null,
 "class": "scalar|field|view|unread|byte|overrun entry",
 "why": "<Cells.WHY reason>",
 "mirror": [<Mirror.json()>],
 "kind": "volatile|smc|variable|code|data|unread"}
```

`because` is exported at package level (`darc_cyty.because(layout, cells, addr)`) and stays in
its module (`from darc_cyty.because import because`).

`layout_because(layout, addr)` gives the layout half of the record: `addr`, `object`, `by`,
`end` and `entry`. `cell_because(cells, addr)` gives the cell half: `addr`, `class`, `why` and
`mirror`.

## Fields

- `by` lists the indexed sites that reach the byte. A byte no indexed site reaches gets every
  access fact that takes it instead, as `store` or `load`.
- `end` is the proof of the object's end (`Layout` objects' `proof`). Its `by` depends on the
  kind:
  - `anchor`: the sites of the table that starts there, or the `(zp),Y` / `(zp,X)` loads
    whose pointer base it is (`base`);
  - `executed`: the executed instruction whose bytes hold the end (`fetch`);
  - `written`: the indexed stores of another table that write it;
  - `volatile`: nothing;
  - any other kind: the object's own sites, with the addresses they index.
- `entry` is the overrun entry run (`Layout.entries`) that holds the byte, if any.
- `class` is `scalar` or `field` for a cell, then `unread`, then `view` for a byte an indexed or
  pointer access keeps, then `byte`. A byte that is no cell but lies in an overrun entry is
  `overrun entry`.
- `kind` is the byte's entry kind (`Layout.kind`).

Every record is JSON-ready.
