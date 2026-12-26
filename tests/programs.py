"""The 6502 programs the layout tests certify, in ACME syntax."""

#: Two arrays one counter reads one past their three entries: into the second, past its end.
PARALLEL = """
init:   LDA #0
        STA cnt
        RTS
play:   LDX cnt
lo:     LDA alo,X
        STA $C000
hi:     LDA ahi,X
        STA $C001
        INX
        CPX #4
        BNE keep
        LDX #0
keep:   STX cnt
        RTS
cnt:    !byte 0
alo:    !byte 1,2,3
ahi:    !byte 4,5,6
pad:    !byte 9
end:
"""
#: One table two sites read from bases five apart over disjoint index values.
OFFSET = """
play:   LDX cnt
        CPX #2
        BCS far
near:   LDA tab,X
        JMP out
far:    LDA tab+5,X
out:    STA $C010
        INX
        CPX #8
        BNE keep
        LDX #0
keep:   STX cnt
        RTS
cnt:    !byte 0
tab:    !byte 0,1,2,3,4,5,6,7,8,9,10,11,12
end:
"""
#: A table of low bytes a counter reads, then a byte play names only by an absolute operand.
TYPED = """
play:   LDX cnt
rd:     LDA lo,X
        STA $C000
        LDA hi
        STA $C001
        INX
        CPX #4
        BNE keep
        LDX #0
keep:   STX cnt
        RTS
cnt:    !byte 0
lo:     !byte 1,2,3
hi:     !byte 4
end:
"""
#: A loop clears a buffer and the table after it; play then reads the table.
SWEEP = """
play:   LDX #0
        LDA #0
clr:    STA buf,X
        INX
        CPX #6
        BNE clr
        LDY cnt
rd:     LDA tab,Y
        STA $C010
        INY
        CPY #3
        BNE keep
        LDY #0
keep:   STY cnt
        RTS
cnt:    !byte 0
buf:    !byte 7,7,7
tab:    !byte 1,2,3
end:
"""
#: Play bumps a second array from a first by a counter one past their entries; it sends `after`.
STORES = """
init:   LDA #0
        STA cnt
        RTS
play:   LDX cnt
rd:     LDA src,X
        CLC
        ADC #1
wr:     STA dst,X
        STA $C000
        LDA after
        STA $C001
        INX
        CPX #4
        BNE keep
        LDX #0
keep:   STX cnt
        RTS
cnt:    !byte 0
src:    !byte 1,2,3
dst:    !byte 0,0,0
after:  !byte $55
end:
"""
#: A table whose index's value flow runs over two parallel arrays into a table past them.
ACROSS = """
init:   LDA #0
        STA cnt
        STA idx
        RTS
play:   LDX cnt
        LDA alo,X
        STA $C000
        LDA ahi,X
        STA $C001
        INX
        CPX #3
        BNE keep
        LDX #0
keep:   STX cnt
        INC idx
        LDA idx
        AND #$0F
        TAY
        LDA t,Y
        STA $C003
        LDA idx
        LSR
        AND #1
        TAX
        LDA u,X
        STA $C002
        RTS
cnt:    !byte 0
idx:    !byte 0
t:      !byte 7,8
alo:    !byte 1,2,3
ahi:    !byte 4,5,6
u:      !byte 9,9,9
pad:    !byte 0,0,0,0,0,0,0,0
end:
"""
#: A counter play compares before an indexed read, and a masked one it reads a second table by.
GUARDED = """
play:   LDX cnt
        CPX #3
        BCS skip
gd:     LDA tab,X
        STA $C010
skip:   INX
        CPX #5
        BNE keep
        LDX #0
keep:   STX cnt
        LDA cnt
        AND #1
        TAY
mk:     LDA two,Y
        STA $C011
        RTS
cnt:    !byte 0
tab:    !byte 1,2,3
two:    !byte 4,5
end:
"""
#: A selector the song holds masks to two bits: the run reads one entry, the code four.
REACH = """
init:   RTS
play:   LDA sel
        AND #3
        TAX
rd:     LDA tab,X
        STA $C000
        RTS
sel:    !byte 3
tab:    !byte 1,2,3,4
pad:    !byte 9,9
end:
"""
#: A counter wrapping from one: the run never reads the table's first entry.
LATE = """
init:   LDA #1
        STA cnt
        RTS
play:   LDX cnt
rd:     LDA tab,X
        STA $C000
        INX
        CPX #4
        BNE keep
        LDX #1
keep:   STX cnt
        RTS
cnt:    !byte 1
tab:    !byte 1,2,3,4
pad:    !byte 9,9
end:
"""
#: A loop counting down to one reads a table one below its base; another table ends there.
EARLY = """
init:   RTS
play:   LDX #0
pr:     LDA prev,X
        STA $C000
        INX
        CPX #2
        BNE pr
        LDY #3
rd:     LDA tab-1,Y
        STA $C001
        DEY
        BNE rd
        RTS
prev:   !byte 7,8
tab:    !byte 1,2,3
pad:    !byte 9,9
end:
"""
#: An index the song loads runs across a neighbour table the code starts one above its base.
SPLIT = """
init:   LDA #0
        STA cnt
        RTS
play:   LDY cnt
        LDX seq,Y
rd:     LDA tab,X
        STA $C000
        LDA cnt
        AND #1
        TAY
        INY
nb:     LDA next-1,Y
        STA $C001
        LDY cnt
        INY
        CPY #3
        BNE keep
        LDY #0
keep:   STY cnt
        RTS
cnt:    !byte 0
seq:    !byte 0,4,2
tab:    !byte 1,2,3
next:   !byte 4,5
pad:    !byte 9
end:
"""
#: A cursor stepping 0 to 3 loads an index from the song's sequence; on the fourth row a flag
#: play set on the third skips the table read, so the runs never index the table by the last
#: entry the sequence holds.
FLOW = """
play:   LDY cnt
        LDX seq,Y
        LDA last
        BNE skip
rd:     LDA tab,X
        STA $C000
skip:   LDA #0
        INY
        CPY #3
        BNE notl
        LDA #1
notl:   STA last
        CPY #4
        BNE keep
        LDY #0
keep:   STY cnt
        RTS
cnt:    !byte 0
last:   !byte 0
seq:    !byte 0,1,2,5
tab:    !byte 1,2,3
pad:    !byte 9,9,9,9
end:
"""
#: A cursor stepping 0 to 2 indexes a table through a routine that keeps ``Y``; on the frame a
#: flag marks (the cursor at 0) play calls it again three past the cursor.
CALLED = """
play:   LDY cnt
        JSR get
        LDA lead
        BEQ done
        INY
        INY
        INY
        JSR get
done:   LDA #0
        LDY cnt
        INY
        CPY #3
        BNE keep
        LDY #0
        LDA #1
keep:   STY cnt
        STA lead
        RTS
get:
rd:     LDA tab,Y
        STA $C000
        RTS
cnt:    !byte 0
lead:   !byte 1
tab:    !byte 1,2,3,4
pad:    !byte 9,9,9,9
end:
"""
#: Three records of four bytes one routine steps, the second and third read by views of their own.
RECORD_VIEWS = """
play:   LDX cnt
wr:     INC recs,X
        LDA recs+3,X
        ADC #1
        STA recs+3,X
        LDY row
v1:     LDA recs+4,Y
        STA $C000
v2:     LDA recs+8,Y
        STA $C001
        INY
        CPY #4
        BNE same
        LDY #0
same:   STY row
        TXA
        CLC
        ADC #4
        CMP #12
        BNE keep
        LDA #0
keep:   STA cnt
        RTS
cnt:    !byte 0
row:    !byte 0
recs:   !fill 12, 1
end:
"""
#: Three records of a low and a high field, two voices wide each, stored at the record the song
#: masks to and the voice; the second record's fields are also read by the voice alone.
INTERLEAVED = """
play:   LDY cnt
        LDA seq,Y
        AND #$FC
        STA rec
        LDA voice
        AND #1
        TAX
        ORA rec
        TAY
        LDA #1
wl:     STA lo,Y
wh:     STA hi,Y
v1:     LDA lo+4,X
        STA $C000
v2:     LDA hi+4,X
        STA $C001
        TXA
        EOR #1
        AND #1
        STA voice
        BNE keep
        LDX cnt
        INX
        CPX #3
        BNE same
        LDX #0
same:   STX cnt
keep:   RTS
voice:  !byte 0
rec:    !byte 0
cnt:    !byte 0
seq:    !byte 0,4,8
lo:     !byte 0,0
hi:     !byte 0,0
        !fill 8, 0
end:
"""
#: Two three-entry arrays the song's index stores; the last two entries of each are also stored
#: from a base the code indexes by 126 and 127.
OFFSET_VIEW = """
play:   LDY cnt
        LDX seq,Y
wa:     STA lo,X
wb:     STA hi,X
        LDX #126
va:     STA lo-125,X
vb:     STA hi-125,X
        INX
        BPL va
        LDX seq,Y
        LDA lo,X
        STA $C000
        LDA hi,X
        STA $C001
        INY
        CPY #3
        BNE keep
        LDY #0
keep:   STY cnt
        RTS
cnt:    !byte 0
seq:    !byte 0,1,2
lo:     !byte 0,0,0
hi:     !byte 0,0,0
end:
"""
#: Records of three bytes, two fields read, the last record cut by the next table.
RECORD = """
init:   LDA #0
        STA cnt
        RTS
play:   LDX cnt
f0:     LDA rec,X
        STA $C000
f1:     LDA rec+1,X
        STA $C001
        TXA
        CLC
        ADC #3
        CMP #9
        BNE keep
        LDA #0
keep:   STA cnt
        LDY #0
nx:     LDA nxt,Y
        STA $C002
        RTS
cnt:    !byte 0
rec:    !byte 1,2,0,3,4,0,5,6
nxt:    !byte 7
end:
"""
#: A routine that pulls its return address and pushes another's: its ``RTS`` jumps.
JUMPS = """
play:   JSR sub
        LDX #1
        JMP rd
sub:    PLA
        PLA
        LDA #>(tgt-1)
        PHA
        LDA #<(tgt-1)
        PHA
        RTS
tgt:    LDX #2
rd:     LDA tab,X
        STA $C000
        RTS
tab:    !byte 1,2,3
end:
"""
#: A row cursor's entry the song holds picks the row: a negative one sends play to row zero.
PATH = """
init:   LDA #0
        STA cnt
        RTS
play:   LDY cnt
        LDA sel,Y
        TAX
        BPL rd
        LDY #0
rd:     LDA tab,Y
        STA $C000
        STX $C001
        LDY cnt
        INY
        CPY #3
        BNE keep
        LDY #0
keep:   STY cnt
        RTS
cnt:    !byte 0
sel:    !byte 0,1,$80
tab:    !byte 1,2,3
pad:    !byte 9
end:
"""
#: Three-byte records, two whole and a third of two bytes: play sends each record's three
#: fields, the second inside the partial record and the third past its end, the next record's
#: second field, and a record of the table after them.
PARTIAL = """
init:   LDA #0
        STA cnt
        RTS
play:   LDX cnt
        LDA voice,X
        STA $C000
in:     LDA voice+1,X
        STA $C001
past:   LDA voice+2,X
        STA $C010
nxt:    LDA voice+4,X
        STA $C011
        LDA after,X
        STA $C012
        INX
        INX
        INX
        CPX #9
        BNE keep
        LDX #0
keep:   STX cnt
        RTS
cnt:    !byte 0
voice:  !byte 1,2,3,4,5,6,7,8
after:  !byte 9,10,11,12,13,14,15
end:
"""
#: A counter reads one past a table into the code after it, and a second past that into the
#: immediate operand play stores.
CODE = """
play:   LDX cnt
rd:     LDA tab,X
        STA $C000
        INX
        CPX #5
        BNE keep
        LDX #0
keep:   STX cnt
        STX tail+1
        JMP tail
cnt:    !byte 0
tab:    !byte 1,2,3
tail:   LDA #0
        STA $C001
        RTS
end:
"""
#: A counter, three copies of one voice's update over three records, a table read past its end
#: into the operand a store patches, and a byte stored and never read.
CELLS = """
play:   INC cnt
        LDX cnt
        CPX #4
        BCC keep
        LDX #0
        STX cnt
keep:
rd:     LDA tab,X
        STA $C010
        LDA cnt
        AND #1
        BEQ c0
        NOP
c0:     LDA v0+1
        CLC
        ADC #1
        STA v0+1
        LDA cnt
        AND #1
        BEQ c1
        NOP
c1:     LDA v1+1
        CLC
        ADC #1
        STA v1+1
        LDA cnt
        AND #1
        BEQ c2
        NOP
c2:     LDA v2+1
        CLC
        ADC #1
        STA v2+1
        LDA cnt
        AND #1
        BEQ c3
        NOP
c3:
        LDA cnt
pat:    STA op+1
        STA gone
        JSR op
        RTS
tab:    !byte 1,2
op:     LDA #5
        STA $C014
        RTS
cnt:    !byte 0
gone:   !byte 0
v0:     !byte 0,0
v1:     !byte 0,0
v2:     !byte 0,0
end:
"""
#: Voice blocks of code, each with a counter after its jump, one counter a call indexed by the
#: blocks' length; the branch over the last instruction of a block is always taken.
THREADED = """
play:   LDX cnt
        INC c0,X
        TXA
        CLC
        ADC #c1-c0
        CMP #3*(c1-c0)
        BCC keep
        LDA #0
keep:   STA cnt
b0:     LDA #0
        BEQ e0
        INC $C020
e0:     JMP b1
c0:     !byte 0
b1:     LDA #0
        BEQ e1
u1:     INC $C020
e1:     JMP b2
c1:     !byte 0
b2:     LDA #0
        BEQ e2
u2:     INC $C020
e2:     JMP done
c2:     !byte 0
done:   RTS
cnt:    !byte 0
end:
"""

#: A pointer pair loaded from split tables of low and high bytes, read through (zp),Y.
POINTERS = """
play:   LDX cnt
        LDA lo,X
        STA $FB
        LDA hi,X
        STA $FC
        LDY #0
rd:     LDA ($FB),Y
        STA $C010
        INX
        CPX #2
        BNE keep
        LDX #0
keep:   STX cnt
        RTS
cnt:    !byte 0
lo:     !byte <d0, <d1
hi:     !byte >d0, >d1
d0:     !byte 7
d1:     !byte 8
end:
"""

#: Three pointers play steps and reads through (zp,X), X choosing the pointer.
POINTERS_X = """
play:   LDX cnt
wr:     INC $F0,X
rd:     LDA ($F0,X)
        STA $C010
        INX
        INX
        CPX #6
        BNE keep
        LDX #0
keep:   STX cnt
        LDA $F0
        AND #3
        STA $F0
        LDA $F2
        AND #3
        STA $F2
        LDA $F4
        AND #3
        STA $F4
        RTS
cnt:    !byte 0
end:
"""
#: Play steps a field of three records seven bytes apart through one routine called with each
#: record's offset in ``X``: one access reaching one address per record.
RECORDS = """
play:   LDX #0
        JSR rec
        LDX #7
        JSR rec
        LDX #14
        JSR rec
        RTS
rec:    LDA recs+1,X
        CLC
        ADC #1
        AND #3
        STA recs+1,X
        STA $C000
        RTS
recs:   !byte 0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0
"""

#: Play stores an immediate operand from a counter, then fetches it; no load reads it.
PATCHED = """
play:   LDA cnt
        CLC
        ADC #1
        AND #3
        STA cnt
        STA op+1
op:     LDX #0
        STX $C000
        RTS
cnt:    !byte 0
"""

#: Play stores a pointer it only jumps through.
VECTOR = """
play:   LDX cnt
        LDA lo,X
        STA vec
        LDA hi,X
        STA vec+1
        LDA cnt
        EOR #1
        STA cnt
        JMP (vec)
one:    STA $C000
        RTS
two:    STA $C001
        RTS
vec:    !byte 0,0
cnt:    !byte 0
lo:     !byte <one,<two
hi:     !byte >one,>two
"""

VOICES = """
play:   LDX #0
        LDY $2030
        BNE v0
v0:     LDA #$FF
        BMI s0
        DEC v0+1
        BPL n0
s0:     LDA tab+0
        STA $C000
n0:     LDA #$0F
        STA v0+1
        LDY $2031
        BNE v1
v1:     LDA #$FF
        BMI s1
        DEC v1+1
        BPL n1
s1:     LDA tab+1
        STA $C001
n1:     LDA #$0F
        STA v1+1
        LDY $2032
        BNE v2
v2:     LDA #$FF
        BMI s2
        DEC v2+1
        BPL n2
s2:     LDA tab+2
        STA $C002
n2:     LDA #$0F
        STA v2+1
        RTS
tab:    !byte 1,2,3
"""

#: Play dispatches through a ``JMP`` whose operand split tables of four handlers patch, at a
#: song command the code masks to two bits; the song holds commands 0, 1 and 3, never 2.
DISPATCH = """
play:   LDY pos
        LDA song,Y
        AND #3
        TAX
ld:     LDA lo,X
        STA go+1
lh:     LDA hi,X
        STA go+2
        INY
        CPY #3
        BNE keep
        LDY #0
keep:   STY pos
go:     JMP hd0
hd0:     RTS
hd1:     RTS
hd2:     INC $C020
        RTS
hd3:     RTS
pos:    !byte 0
song:   !byte 0, 1, 3
lo:     !byte <hd0, <hd1, <hd2, <hd3
hi:     !byte >hd0, >hd1, >hd2, >hd3
end:
"""

#: Two ``JSR`` dispatches through one table of handlers' low bytes at a counter: the first over
#: every index, the second only past a ``CPY #2`` / ``BCC`` guard, so at indexes 2 and up.
SHARED_DISPATCH = """
play:   LDY pos
        INY
        CPY #4
        BNE keep
        LDY #0
keep:   STY pos
la:     LDA tab,Y
        STA ja+1
ja:     JSR h0
        LDY pos
        CPY #2
        BCC done
lg:     LDA tab,Y
        STA jg+1
jg:     JSR h0
done:   RTS
h0:     RTS
h1:     RTS
h2:     RTS
h3:     RTS
pos:    !byte 0
tab:    !byte <h0, <h1, <h2, <h3
end:
"""

#: Per-voice copies each testing its own immediate: the third alone counts its operand down,
#: so play stores only its copy's.
VOICE2 = """
play:   LDX #0
        LDY $2030
        BNE v0
v0:     LDA #$80
        BMI s0
        DEC v0+1
s0:     STA $2000
        LDA $2020
        CLC
        ADC #1
        STA $2020
        STA $2010
        LDY $2031
        BNE v1
v1:     LDA #$80
        BMI s1
        DEC v1+1
s1:     STA $2001
        LDA $2021
        CLC
        ADC #1
        STA $2021
        STA $2011
        LDY $2032
        BNE v2
v2:     LDA #$00
        BMI s2
        DEC v2+1
s2:     STA $2002
        LDA $2022
        CLC
        ADC #1
        STA $2022
        STA $2012
        RTS
"""
#: A table a masked counter indexes, read up to the subroutine after it, which runs.
INTO_CODE = """
play:   INC cnt
        LDA cnt
        AND #3
        TAX
rd:     LDA tab,X
        STA $C000
        JSR sub
        RTS
tab:    !byte 1,2,3
sub:    RTS
cnt:    !byte 0
end:
"""


#: A per-voice table written at an index a counter selects (2, 4 or 6) and its next byte, and
#: read through a base one below it at that index plus one, as a related index source.
RELATED = """
play:   LDX cnt
        LDY yv,X
        LDA #7
wa:     STA tbl,Y
wb:     STA tbl+1,Y
        STY rp
        LDY rp
        INY
        SEC
rd:     SBC tbl-1,Y
        STA $C000
        INX
        CPX #3
        BNE k
        LDX #0
k:      STX cnt
        RTS
cnt:    !byte 0
rp:     !byte 0
yv:     !byte 2,4,6
tbl:    !byte 1,2,3,4,5,6,7,8
end:
"""

COINCIDENT = """
play:   LDX cnt
        CPX #2
        BCC out
        LDA tab-2,X
        STA $C010
out:    LDA tab,X
        STA $C000
        INX
        CPX #4
        BNE keep
        LDX #0
keep:   STX cnt
        RTS
cnt:    !byte 0
tab:    !byte 0,1,2,3
"""

DISJOINT = """
play:   LDX cnt
        CPX #2
        BCS far
near:   LDA tab,X
        JMP out
far:    LDA tab+5,X
out:    STA $C010
        LDA other,X
        STA $C000
        INX
        CPX #4
        BNE keep
        LDX #0
keep:   STX cnt
        RTS
cnt:    !byte 0
tab:    !byte 0,1,2,3,4,5,6,7,8
other:  !byte 0,1,2,3
"""

EXECUTED_GAP = """
play:   JSR pad
        LDX #0
        JSR rec
        LDX #4
        JSR rec
        LDX #8
        JSR rec
        LDX #0
        LDA other,X
        STA $C000
        RTS
rec:    LDA tab,X
        STA $C001
        RTS
tab:    !byte 0,1,2
pad:    RTS
other:  !byte 0,1,2,3,4
"""

#: Arrays one counter indexes to 3: one read only below 3, two stored and read over all four
#: entries, the last entry of the last sent on its own.
UNEVEN = """
play:   LDX cnt
        CPX #3
        BCS wide
low:    LDA level,X
        STA $C010
wide:   INC wave,X
        LDA wave,X
        STA $C000
wr:     STA out,X
        LDA out+3
        STA $C001
        INX
        CPX #4
        BNE keep
        LDX #0
keep:   STX cnt
        LDY #0
        LDA gap,Y
        STA $C011
        RTS
cnt:    !byte 0
level:  !byte 1,2,3
gap:    !byte 9
wave:   !byte 0,0,0,0
out:    !byte 0,0,0,0
end:
"""

#: A routine stores a counter at the entry ``at,Y`` picks of ``arr``, whose entries it reads
#: back, and of what follows.
_PICKED = """
play:   LDY cnt
        LDX at,Y
wr:     INC arr,X
        LDA arr,X
        STA $C000
{read}
        INY
        CPY #3
        BNE keep
        LDY #0
keep:   STY cnt
        RTS
cnt:    !byte 0
at:     !byte {at}
arr:    !byte 0,0
{after}
end:
"""
#: The third entry stored is the first of two parallel arrays the code reads by another index.
INTO_TABLE = _PICKED.format(
    at="0,1,2",
    read="""        TYA
        AND #1
        TAX
        LDA nxt,X
        STA $C001
        LDA nxt+2,X
        STA $C002""",
    after="nxt:    !byte 0,0,0,0",
)
#: The third entry stored is an operand of code past the opcode after the array.
INTO_OPERAND = _PICKED.format(
    at="0,1,3",
    read="        JSR nxt",
    after="nxt:    LDA #0\n        STA $C001\n        RTS",
)
#: The third entry stored is a byte a pointer points at.
INTO_POINTED = _PICKED.format(
    at="0,1,2",
    read="""        LDA #<nxt
        STA $FB
        LDA #>nxt
        STA $FC
        STY $FD
        LDY #0
        LDA ($FB),Y
        STA $C001
        LDY $FD""",
    after="nxt:    !byte 0",
)
#: A counter stores three entries of an array and reads a one-entry one on into the code.
INTO_DOMAIN = """
play:   LDX cnt
        LDA one,X
        STA $C000
wr:     STA arr,X
        LDA arr,X
        STA $C001
        JMP next
one:    !byte 1
next:   INX
        CPX #3
        BNE keep
        LDX #0
keep:   STX cnt
        RTS
cnt:    !byte 0
arr:    !byte 0,0,0
end:
"""
#: Two-byte records stored at an index the song loads, the first also read at a constant one.
INTO_RECORD = """
play:   LDY cnt
        LDX at,Y
wr:     INC arr,X
        LDX #0
        LDA arr,X
        STA $C000
        INY
        CPY #2
        BNE keep
        LDY #0
keep:   STY cnt
        RTS
cnt:    !byte 0
at:     !byte 0,2
arr:    !byte 0,0,0,0
end:
"""
