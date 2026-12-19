"""The memory model of a 6502 program from its certified run facts (docs/stack.md in
deity-informant)."""

import importlib.metadata

from .because import because

__version__ = importlib.metadata.version("darc-cyty")

__all__ = ["because"]

#: The distributions above darc-cyty in the stack: it never imports them.
ABOVE = ("deity_informant", "gravity_inversion", "vagrant_moses")
