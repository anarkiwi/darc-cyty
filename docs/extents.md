# Table extents

`darc_cyty.extents` decides, from certified run facts (awhbitahl's `facts.Facts`, or any object of
its shape: [certified](https://github.com/anarkiwi/deity-informant/blob/main/docs/certified.md)), the table each indexed access reads or writes and
where that table ends, with a proof of each end. Its inputs are the facts, the start images,
the entries, the volatile ranges, a device model's register names and the code's index ranges
([Index ranges](#index-ranges)); it runs no code and emits no C. deity-informant lifts with it
([cgen](https://github.com/anarkiwi/deity-informant/blob/main/docs/cgen.md#table-extents)).

Port-banked certificates lack ordered access slots and indexed bases. The layout uses
certified per-instruction accesses for byte classes and leaves inferred index ranges and
base-dependent tables empty. Supply the RAM image left by init for code under ROM.

## Sites and tables

A site is an indexed absolute access (`abs,X`, `abs,Y`, `zp,X`, `zp,Y`) whose instruction the
facts give one base (`Facts.bases`), outside the volatile ranges and the stack page. Its run
index values are the facts'. Sites whose bases lie less than one stride apart, the stride the
gcd of the gaps between their index values, are one table of records (its fields the bases'
offsets).

A table starts at the least byte its sites' code index ranges ([below](#index-ranges)) reach
from their bases: its base (`begin` `base`), or above it where every site's range starts above
zero (`range`: `tab-1,Y` over one and up starts at `tab`), past executed bytes below its first
access (`executed`). A table whose start lies in the bytes a lower table claims, where its own
sites' value flow reads none of them, starts past them (`claimed`): a lower table claims the
bytes its sites' value flow reaches inside its index families' domains, and each domain. Its
families' other arrays above it move as many entries where their value flow allows.

`layout(facts, images, entries, volatile, names, code=None)` gives the `Layout`; `names` (a device
model's register at an address, any callable) types device stores. `Program` resolves it once
over the volatile ranges into `names` (`{address: register name}`), so a `Layout` pickles and
loads back the same model. Without `code`, the code's index ranges are
`code_ranges(P)`: cloudchaymber's (`ranges.index_ranges` of `ranges.Code`) over the certified
graph, with the bytes of the instructions no store writes as the only memory.

## Dataflow

`Program` is cloudchaymber's `flow.program.Program`
([flow](https://github.com/anarkiwi/cloudchaymber/blob/main/docs/flow.md#programs)) over the
bytes play stores and the bytes of its instructions (`stored`, `code`) from awhbitahl's
`facts.footprint`: each executed instruction decoded in each form its fetches held, its bytes
those of the first start image holding one of them (`executed_image`), with its
accesses at the locations the facts give, and reaching definitions over the executed edges, an
exit reaching each entry through memory only, a branch on a register's zero taking the edge
where it is zero with that register a literal zero. darc-cyty's adds the song data
(`facts.song_data`) and the device model's register names (`tag`).

Values are typed by the sinks they reach (`Flow`, `classes`): a device register (its name, of
kind `lo`, `hi` or control by the name's `_LO`/`_HI` half), the low or high byte of an address
(a pointer, a patched operand, a jump), an index, an opcode, a branch offset. A copy carries its
source's type; an operation deriving a new value (`AND`, a shift, ...) does not. Each table field
is the value its sites load or store.

## Ends

The evidence bounds each table: its anchors, its sites' code index ranges and the indexes the
certified runs take at its sites over every start state (value flow). What one run reached
never bounds a table.

A store the certified runs make through an index writes the table indexed. That is a fact and
each end below an inference, so a table holds every byte its sites' runs store, up to a volatile
byte or the stack page: nothing below ends it, or starts another object, before the last of them.

- **Anchors.** Every table start is an anchor, and so is every `(zp),Y` pointer's base the
  facts give. A `(zp,X)` access has no base: its fact pairs hold the pointer's own address
  and its value, which steps through the data. A byte the code names only as an absolute operand is none: it may lie
  inside a table.
- **Objects.** A table holds each table starting at its start, and each starting inside the
  bytes its sites' value flow reaches before a cut (`joined`), but a table the code starts
  above its base, or an array of an index family whose starts no other table lies between
  that the flow does not read through into a further table, unless an array holding the table
  holds it too. Arrays of one family at different starts
  are never one object. Neither holds of a table inside the bytes the table's stores write, which
  is a view of it. A read across either stays an overrun, which reads the same bytes. A table it
  does not hold ends the bytes it reaches, so an object's tables are consecutive and every record
  field lies in one object.
- **Own end.** An object ends, past the last byte its runs store, at the earliest of: the next
  object's start or a pointer's base (`anchor`); a volatile byte, the stack page or the end of memory; an executed byte
  (`executed`) or, where its sites store none, a byte another table's indexed store writes
  (`written`), each at one of its fields or past its last record's last field, cut back to its
  last record's fields; and the end of its sites' code index ranges, whole records (`range`).
  Where the code range ends it or bounds some site's index on neither side, the value flow of
  its sites' indexes ends it where that comes first (`flow`).
- **Index families.** Sites sharing the definitions of their index register form an index
  family. Within a family, bases a stride or less apart, or whose index values are disjoint,
  are one array (fields, next-entry views, offset views). The arrays of a family of one-byte
  stride share one index domain: as many entries as the shortest of the members' own extents
  another thing ends (an anchor, an executed, written or volatile byte) and the gap between
  consecutive arrays' bases no other table starts between and no store of the first crosses. An
  end a member's own sites' indexes give (`range`, `flow`) says how far those sites go, not where the family's arrays
  end, so it bounds no other member. A member holds the entries its runs store past the domain,
  and one the certified runs index past it holds those entries too, up to the shortest own extent
  a site of the family overruns: an index no
  site takes past an array's end is an entry's. A table ends
  one domain past its start where that comes before its own end (`parallel`). This
  requires distinct array starts and a shared domain that includes the start of every
  member view. Otherwise the family supplies no upper bound.

An object's end is its tables' latest. A site whose code range ends past its table's end, as
far as the code lets it read, is a diagnostic (`disagreements`), not a choice between them.

**Value flow.** A site's value flow is the union of the indexes the certified runs take at it
over every start state of the song set, at every copy of its instruction: sites at one place of
copies of one routine (cloudchaymber's `flow.graph.copies`, the same kind of access)
share it. Nothing re-derives it statically; the code's index range only
checks it (`contradicted`). These bounds are song data: they set extents and the lift's
song-specific sizes, never its code, whose clamps come from the code ranges alone.

A loop-bounded site sweeping every byte of its range across another table's start is a block
operation over the tables it covers, not an overrun: it belongs to no table. A site is
loop-bounded where cloudchaymber's `inductions` bounds its index from immediates, or where its
index is a counter stepped from its own value over exactly the values of its code index range,
whatever computes the first (`LDA #0`, `TAX`).

## Index ranges

`cloudchaymber.ranges` finds, from the code alone, the bytes each indexed instruction's index
may hold (`index_ranges`, a `Range`: the values, their stride and why). It is a forward value-set
analysis of `A`, `X`, `Y`, the flags and the decimal mode over every path from the entries,
each instruction in each form its opcode cell may hold:

- every opcode maps its inputs' value sets by its P-Code's value tables
  ([flow](https://github.com/anarkiwi/cloudchaymber/blob/v0.2.0/docs/flow.md#values)): an immediate gives its byte, transfers copy, steps, logic, shifts
  and rotates through the carry, `ADC`/`SBC` in either mode and the undocumented opcodes of
  modelled value are exact over the values they take; a value from a byte the code does not
  model is any byte;
- the edges of a branch keep the values taking them: the preimages of the flag it tests give
  each register the flag's setter relates to it (`CPX #n` + `BCC`, `DEX` + `BPL`, `LDY` +
  `BEQ`, `TXA` + `SBX #n` + `BMI`, ...), and a call's return keeps the relations its callee
  leaves. An edge no value takes is not taken: an instruction only such edges reach has no
  range and runs never;
- a byte at a constant address the code stored on every path since the entry gives what it
  stored there, an immediate a store patches included, a read-modify-write's result too; a
  byte of an instruction no store writes gives its value. Any other load gives every byte:
  song data and what init leaves are no bound. An indexed store forgets the bytes its index
  reaches, an indirect one every byte; the volatile ranges and the stack page are never known;
- `PHA`/`PLA` within a routine carry the value; a pull past what the routine pushed is any byte;
- values derived from one stay related ([flow](https://github.com/anarkiwi/cloudchaymber/blob/v0.2.0/docs/flow.md#lattices), `Links`): a register an
  instruction reads with more than one value is a root, and each register, pushed item and
  stored byte derived from it per root value its image (a table load by an index related to a
  root takes its entries'); narrowing one, on a branch edge, a store or a call's return,
  narrows the others. A jump or branch whose operand a store patched takes an edge only with
  the operand bytes the code stored there holding the target's (a branch to other than its next
  instruction is taken), so the values that selected the target are kept on its edge;
- a `JSR` is a call: the callee starts from every call's state, and a call returns the
  callee's values (joined over its returns) of the registers its lifted function's `maydef`
  says it may write, the caller's of the others. A computed transfer goes where the lift
  resolves it; an instruction no modelled edge reaches starts knowing nothing.

`ranges.of_lift` reads a lift (its instruction starts, constant bytes, opcode cells, resolved
transfers and functions), and `ranges.Code` over the certified runs' graph (`Program.graph`)
with the code's constant bytes as its only memory (`flow.memory.CodeOnly`) reads the same code
as far as the runs execute it: either gives the code ranges. The caller
computes the code's ranges first (deity-informant's lift: `cgen.Program.ranges`) and the layout
takes them (`layout(..., code)`, `Layout.code_ranges`): each site's in `json()["ranges"]`
(`lo`, `hi`, `count`, `stride`, `why`), and each site a run indexes outside its range in
`json()["contradicted"]` (`flow.memory.check`), a lift error; `counts()` has `ranged` (the
sites the code bounds) and `contradicted`. The ranges decide where a lift clamps
([cgen](https://github.com/anarkiwi/deity-informant/blob/main/docs/cgen.md#table-extents)), so the run facts only check them.

## Record types

An index family's arrays of one byte stride are the fields of a record type stored as a struct
of arrays, the index choosing the record; consecutive arrays are fields of one type only where
no other object starts between them, and families sharing an array are one type
(`Layout.types`). Each field runs from its array's start to the next field's (the last to its
object's end); the type's records are its families' shortest domain, at most its longest
field; `unequal` lists the fields of another length. A field whose accesses take values only
as low halves and another taking those values' high halves are one word (`words`, from the
device register tags, `stem`, and for address halves the instruction taking both, so only one
pointer's or operand's bytes), fields taken as one half only paired first, then the nearest.
Families of a wider stride index arrays of records already and make no type.
`json()["types"]` lists each type's fields (first, last, tags), records and words.

## Overruns

An access of a site past its object's end overruns it. A detected object holds every byte its
runs store, so only a read overruns one (or a store into a volatile byte); a store past the end
of a [declared table](#declared-tables) does nothing. A read past an end reads what the original
reads there: the object's *overrun entries*, from its end to the furthest byte its read sites' proven indexes reach (`Layout.reach`: the base plus the
greatest index of the code's range or, where less, the certified runs' over its copies; the
latter is song data). Each overrun entry has a kind by the run facts (`Layout.kind`,
`ENTRIES`):

| Kind | Byte |
| --- | --- |
| `data` | song data (awhbitahl's `facts.song_data`): a run reads it, none writes or executes it |
| `code` | unchanging code: executed, never written |
| `variable` | written by play |
| `smc` | self-modified code: executed and written |
| `volatile` | I/O or the stack page: a diagnostic, likely a wrong fact |
| `unread` | in reach, but no run reads, writes or executes it |

`Layout.entries(o)` gives an object's overrun entries as runs `[lo, hi, kind]`; data and code
are the table's initial bytes, as are unread ones, a variable or self-modified byte the lift mirrors
([In the lift](#in-the-lift)). `Layout.extent(pc, store)` gives a site's object start, end,
stride and reach; `Layout.overruns()` every overrunning site (its `past` the addresses the
runs access past the end, its `reach`); `Layout.counts()` the objects per proof kind
(`anchor`, `parallel`, `range`, `flow`, `executed`, `written`, `volatile`, `none`) and start
kind (`begin_<kind>`), the joined tables, the overruns and block operations, the overrun
entries per kind (`entries_<kind>`) and the objects some of whose entries are volatile
(`volatile_entries`). `json()` gives each object's `proof`, `begin`, `joined` and `entries`,
each table's `start` and `end`, and the `volatile_entries`.

A store past a declared table may be made or not, so no load takes the value it stores: a lift is
given every overrunning store (deity-informant's `wholeprog.lift` `guarded`), and a later load
of its address, by another site or the same index, reads memory.

## Pointers and address tables

`Layout.pointers()` lists each `(zp),Y` or `(zp,X)` access: the bytes its pointer is read from, the
pointer values its certified runs take (`Facts.bases`) and the index range added to them.
`Layout.address_tables()` lists each pointer pair whose two bytes stores take from indexed loads of
one index definition (split tables of low and high bytes): its `lo` and `hi` tables and the index
values the runs take at the low table's load. Both are in `json()`.

## Dispatch tables

`Layout.dispatch()` lists each executed `JMP abs`, `JSR abs` or branch whose patched operand
bytes stores take from indexed absolute loads of one index definition, one load per byte:
`{pc, operands, loads, entries, targets}`. `loads` gives per operand byte its load's
`(pc, base, start, end)`, the extent of the object it reads. `entries` are the index values
every load's extent holds, in each load's stride and at the phase its runs read it at, within
each load's code index range (`ranges`) or taken by its runs: a load that shares its table with
another under a narrower guard gets only the entries its own range allows; `targets`
the transfer's targets those entries give in each start state (a branch's from its offset). The
runs may take only some of them. awhbitahl's `synth` reaches the others (docs/cells.md,
*Synth's objects*).

## In the lift

deity-informant prints each object as a named table or array from its start, its length the
proven extent with its overrun entries, every read a plain index and every overrunning store
made only inside the declared table; wherever play stores a byte of an overrun entry, a redundant assign
mirrors it ([cgen](https://github.com/anarkiwi/deity-informant/blob/main/docs/cgen.md#table-extents)). Its replay against the original traces each
difference to the overrunning sites ([validation](https://github.com/anarkiwi/deity-informant/blob/main/docs/cgen.md#validation)).

## Declared tables

`declared(facts, images, entries, volatile, names, code, tables)` gives a `Layout` (`Declared`) over
tables given from outside instead of detected, so a lift can be compared detected, declared
and with none (`NONE`; deity-informant's `cgen.translate` `tables`,
[cgen](https://github.com/anarkiwi/deity-informant/blob/main/docs/cgen.md#table-extents)). `tables` is a
`Declaration` or its JSON form; `declaration(layout)` gives a layout's own.

```json
{
  "tables": [
    {"start": 4132, "end": 4153, "stride": 7, "name": "voice",
     "fields": [{"offset": 0, "name": "freq_lo"}, {"offset": 1, "name": "freq_hi"}],
     "views": [{"start": 4139, "end": 4153, "name": "rest"}]}
  ],
  "blocks": [{"start": 3174, "end": 3216}],
  "overruns": [{"pc": 4480, "store": false, "table": 4132}]
}
```

| Field | Meaning |
| --- | --- |
| `start`, `end` | the table's bytes, `end` exclusive |
| `stride` | its record size (default 1; a view's default its table's) |
| `name`, `fields` | names, carried into `json()` |
| `views` | spans inside the table, each its own extent: a site based in one indexes it |
| `blocks` | ranges a site sweeping across a table's end inside is a block operation over |
| `overruns` | sites (`pc`, `store`) declared to pass the end of the table or view starting at `table` |

The sites are the facts' (*Sites and tables*). A site of a declared overrun whose accesses
start in its declared table and pass its end indexes it; any other site indexes the table
holding its lowest access, else its base, in the narrowest view of it holding its base where
the table does, else its lowest access. Each such table or view is one object, its proof
`declared`. A site's accesses past its object's end overrun it, by the rule of *Overruns*: a
read reads the object's overrun entries, a store does nothing.

`Layout.json()["diagnostics"]` (counted in `counts()["diagnostics"]`) reports, never drops:

- `unplaced`: a site neither whose base nor whose lowest access lies in a declared table (it
  indexes no object);
- `contradicted`: a declared overrun of no indexed site, of a block operation, of no table, of
  a site with no access past its table, or of a site overrunning another table;
- `undeclared`: where overruns are declared, an overrunning site that is not.

## Presentation extents

`Layout.extents()` gives the objects as presentation extents for a disassembler, as plain data in
the fields of dejennings' `Extent` (`start`, `end`, `stride`, `kind`, `high`):

- `splits()` gives `(low start, high start, entries)` for each low and high byte array of one value:
  a record type's words and an address table's split low and high tables. Each byte is in one pair,
  and each pair a `dispatch()` jumps through becomes a `split` extent, whose words are code. Other
  pairs (pointers to data, frequencies) stay `bytes`.
- An object with executed code between its cells (a player's voice blocks, indexed by the block's
  length) gives only its touched bytes outside instructions, as `observed` does below.
- The rest of each object becomes `bytes` rows of its tables' stride where they share one, else
  rows of one byte.

## Observed access extents

`extents.observed(facts, image, volatile=())` accepts the executed starts, fetches
and access sets of one run and its flat memory image. It returns the same row
format as `Layout.extents()`. Rows cover only touched bytes outside instruction
bytes, the hardware stack and half-open volatile ranges. Contiguous reads or
writes by one site form a row, with overlapping runs joined. Gaps stay open.
Pass each bank and execution stage separately. These rows describe coverage
and carry no claims about object boundaries, overruns or unobserved executions.

## Types of observed bytes

`darc_cyty.typed.rows(facts, image, volatile=(), state=None)` gives presentation
extents with evidence in the name. It keeps the byte exclusions of `observed`.
The run must supply instruction starts, edges, fetched opcodes and accesses.

Two indexed accumulator loads using the same register and index set can supply
a pointer through adjacent zero-page stores followed by an indirect Y load or
store, an indirect jump, or through two pushes followed by RTS. The last case
pushes the high byte first. Interior instructions require a single observed
predecessor. Modified instructions, modified table bytes, mixed opcodes and
inconsistent target sets prevent recognition. Adjacent pairs form words.
Separated bytes keep their partner addresses. Only verified observed jump
and RTS targets can seed code descent.

A snapshot with `vic` and `cia2` registers selects the screen matrix and
enabled sprites. Names describe the snapshot configuration. A CPU access may
have occurred under a different configuration. Character ROM windows, unused
sprite padding and disabled sprite slots do not establish RAM roles.

Display roles require DEN and a valid combination of ECM, BMM and MCM.
Text mode identifies screen codes, plus the selected RAM character generator
(64 characters under ECM, 256 otherwise). A matching indexed LDA and STA
with one observed path and identical indices identifies immutable source
bytes copied to the text matrix. No printable-byte test is involved.
Bitmap mode marks the matrix as colour data and the selected 8000-byte
pixel range as bitmap data. The VIC's character ROM window takes precedence
over RAM in banks 0 and 2. Only accessed bytes appear in each range.

Pass `copied=` with half-open destination ranges when the listing already
places copies. This suppresses generic data rows at those addresses while
retaining observed video roles such as bytes copied to the text matrix.

## Mapped indexed accesses

With awhbitahl 0.9 or later, pass the certification map as `machine=` to
`layout`. Its `mapped` rows group the observed indices by mapping, CPU
instruction, operand slot, direction, base and backing store. The addresses
are `range(start, end, stride)` paired in order with `indices`. A gap that
breaks the stride starts another row. These ends describe observed reach
and make no claim about unobserved bytes or allocation boundaries.

A store under a ROM targets RAM. The flat presentation includes only
adjacent RAM runs with fetched bytes excluded. Changes in supporting sites
split runs. ROM, I/O and CPU port rows remain available in the mapped report.

### Explaining a proposed word

Pass a type from `layout.json()["types"]` and the low and high field starts
to `darc_cyty.extents.word_reason(record, low, high)`. The result describes
the stored decision in that direction.

| Result | Evidence |
|---|---|
| `paired` | The ordered pair appears in `words`. |
| `different-word-pair` | Another chosen pairing occupies a requested field. |
| `no-shared-record` | The record lacks two distinct requested fields. |
| `no-common-half-tags` | No low tag matches a high tag. |
| `different-address-sinks` | The pointer halves feed disjoint instructions. |
| `ambiguous-low-half` | Every shared sink also uses the proposed low field as a high half. |
| `unresolved-sink-pair` | The visible evidence allows the pairing but the stored decision omits it. |

`address_sinks` maps decimal field starts to instruction lists by address
tag (`alo`, `ahi`). Older snapshots can lack these lists, leaving the
specific reason for an unpaired pointer unresolved.
