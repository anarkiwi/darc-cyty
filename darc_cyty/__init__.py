"""The memory model of a 6502 program from its certified run facts (docs/stack.md in
deity-informant)."""

import importlib.metadata

__version__ = importlib.metadata.version("darc-cyty")

#: The distributions above darc-cyty in the stack: it never imports them.
ABOVE = ("deity_informant", "gravity_inversion", "vagrant_moses")
