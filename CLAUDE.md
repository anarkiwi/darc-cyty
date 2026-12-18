darc-cyty is the memory layer of the stack in deity-informant's
[docs/stack.md](https://github.com/anarkiwi/deity-informant/blob/main/docs/stack.md). Read it before
changing anything: it says what this library owns, what it never does and how data flows through it.

## Rules (stack.md, *Memory*)

- Tables are declared at their true extents, in the original memory order.
- A table that play reads past carries annotated overrun entries for the bytes it reaches. Song
  data and unchanging code are ordinary bytes. A variable or self-modified code byte is mirrored by
  a redundant assign wherever play stores it.
- Song data is the bytes play reads, minus those it may write, minus those it executes, each load
  site at its exact addresses. awhbitahl computes it (`awhbitahl.facts.song_data`); darc-cyty
  consumes it.
- External memory assertions (table layouts, and any other declared fact about memory) are always
  accepted as input. Where an assertion and the facts disagree, the model reports a contradiction
  and never silently picks one.

## Boundaries

- Inputs are certified facts (any object shaped as `awhbitahl.facts.Facts`), start images,
  volatile ranges and external assertions. darc-cyty computes its code bounds from the facts with
  cloudchaymber's ranges. It owns no facts type and no fact union: those are awhbitahl's
  (`awhbitahl.facts.Facts`, `awhbitahl.facts.union`).
- darc-cyty never imports deity-informant or its consumers, never runs code and never emits C.
- Certified facts are the proof: nothing they give is re-derived statically. A fact outside a
  static bound is an error to diagnose, never a residue to accept.
- A model that doesn't build in seconds has a wrong fact to find. Caps, budgets and timeouts are
  never raised.
