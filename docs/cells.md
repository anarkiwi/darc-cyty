# Cells and mirrors

`darc_cyty.cells.cells(layout, candidates=None)` decides, from the certified run facts of a
`Layout` alone, which bytes a lift may hold apart as variables and where a store to one must also
reach a table's view. `candidates` is a mask of the bytes the caller may hold apart (default: the
bytes the runs store); the volatile ranges and the stack page are never candidates. It runs no code
and emits no C: deity-informant names, places and prints what it decides
([cgen](https://github.com/anarkiwi/deity-informant/blob/main/docs/cgen.md)).

## Accesses

Each data access of an executed instruction, outside the volatile ranges and the stack page, takes
the addresses the facts give it (`Facts.accesses`; an indirect load its data slot's only). Sites at
one place of copies of one routine are a family: cloudchaymber's `flow.graph.copies`, which pairs
copies by the shape of the code around them, as unrolled per-voice code is (three or more copies,
or two of one straight block of the same opcodes, `flow.graph.COPY` or more). An immediate whose operand
some copy's store patches is a load of its operand byte in every copy, where no family of
accesses reaches those bytes already: only one voice may ever patch its copy, yet the operands
are one field, each copy's own.

| Access | Its bytes |
| --- | --- |
| one address, alone | a scalar candidate |
| one address per copy, the family's addresses distinct | a field candidate: the family's bytes, one per copy |
| an indexed access whose addresses are all candidates, each at least 2 from the next (one per record) | a field candidate: its bytes, one per record |
| an indexed load of a table object, past the bytes it indexes | a view read: the bytes it reads stay candidates |
| any other indexed access | view bytes, `indexed` (`pointer` where they span `BOUNDED` or more) |
| an indirect access | view bytes, `pointer` |

## Cells

`Cells.scalars` are the candidates every access reaches at one constant address. Families alike up
to a translation, less than their least gap between copies apart, are the fields of one struct of
arrays (`Cells.structs`: the copies' origins and the fields' offsets). A family meeting a view byte
or another struct's bytes is no field (`family`). `Cells.why` gives the reason a byte stays a byte
(`WHY`). A cell no load or `JMP (ind)` reads, nor a view read sees, is `unread`: its stores may be dropped.

## Mirrors

A view read is an indexed load of a table object (`Layout.extent`) whose certified runs, or proven
reach, pass the bytes it indexes; its span is its base to the last byte it may reach. A store of a
cell gets a `Mirror` into the view of a load whose span meets the store's certified addresses and
whose certified runs read one of them: the nearest whose span holds them all, else the nearest
meeting them. `first` is the least byte the view read's runs read in its span up to the
store's last byte, where the view must start holding them. `always` holds where every address the store takes lies in the span, so the mirror
needs no guard. A view read reaching past the address space is `unmirrorable`.

`Cells.json()` lists the scalars, structs, unread cells, mirrors and unmirrorable reads;
`Cells.counts(candidates)` counts them, and the bytes left bytes by `WHY`.

## Synth's objects

`objects(lay)` gives awhbitahl's `synth` the memory objects a synthetic run may store into where
play stores into one: each object's `[start, end)` and each family of copies' bytes, one per copy,
over every byte (not only the stored ones).

`tables(lay)` gives each indexed load with an extent and the bytes of that extent its index
reaches at its stride and phase: the entries a synthetic run may read, beyond those the songs
read (awhbitahl synth's load check takes those that are song data).

`synth_bounds(lay)` gives synth's keyword arguments from a layout of the song set's certified
facts (deity-informant's, built once for the lift): `{"objects": objects(lay), "dispatch":
lay.dispatch(), "tables": tables(lay)}` (docs/extents.md, *Dispatch tables*). They shape the
synthetic runs only; the extents stay the song facts'.
