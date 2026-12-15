"""Certified run facts of small assembled 6502 programs and the layouts built from them.

Each program is ACME source assembled at :data:`ORG` by jennings, its ``play`` certified from the
image by awhbitahl over the volatile range :data:`IO`. The code's index ranges are cloudchaymber's
over the certified runs' graph, the code's constant bytes its only memory."""

from typing import NamedTuple

from awhbitahl import runfacts
from cloudchaymber import ranges
from cloudchaymber.flow import memory
from jennings import acme

from darc_cyty import extents

ORG = 0x1000
IO = (0xC000, 0xC100)


class Named(NamedTuple):
    """A device register's name."""

    name: str


def assemble(src):
    """``(image, labels)``: ``src`` assembled at :data:`ORG` into a 64 KiB image."""
    out, labels = acme.assemble(f"*=${ORG:04X}\n{src}")
    img = bytearray(0x10000)
    img[ORG : ORG + len(out)] = out
    return bytes(img), labels


def names(a):
    """The device register at ``a``: a word's halves at $C000 and $C001."""
    return {0xC000: Named("V_LO"), 0xC001: Named("V_HI")}.get(a)


def certify(img, labels):
    """The certified facts of ``play`` called from ``img``."""
    return runfacts.certify([img], labels["play"], [IO])


def code_ranges(facts, img, labels):
    """Per indexed instruction the code's index range over the certified runs' graph."""
    P = extents.Program(facts, [img], [labels["play"]], [IO])
    consts = {a: img[a] for a in P.code if a not in P.stored}
    return ranges.index_ranges(ranges.Code(P.graph.called(), memory.CodeOnly(consts, [IO])))


def inputs(src):
    """``(args, labels)``: :func:`extents.layout`'s arguments for ``src``'s certified play."""
    img, labels = assemble(src)
    facts = certify(img, labels)
    code = code_ranges(facts, img, labels)
    return (facts, [img], [labels["play"]], [IO], names, code), labels


def layout_of(src):
    """``(Layout, labels)`` of ``src``'s certified play."""
    args, labels = inputs(src)
    return extents.layout(*args), labels


def declared_of(src, tables):
    """``(Declared, labels)`` of ``src``'s certified play over ``tables(labels)``."""
    args, labels = inputs(src)
    return extents.declared(*args, tables(labels)), labels


def object_at(lay, addr):
    """The object of ``lay`` starting at ``addr``."""
    return only([o for o in lay.objects if o["start"] == addr])


def only(xs):
    """The one item of ``xs``."""
    assert len(xs) == 1, xs
    return xs[0]
