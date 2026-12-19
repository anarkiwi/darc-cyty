"""A layout pickles and loads back the same model, whatever callable names its devices; and
``because`` is the package's function as well as its module's."""

import pickle

import pytest

import programs as S
from certified import inputs, names

import darc_cyty
from darc_cyty import cells as C
from darc_cyty import extents
from darc_cyty.because import because


def built(src, declare):
    """``(Layout, labels)`` of ``src`` with its device names given by a closure, detected or
    declared as detection finds it."""
    args, labels = inputs(src)
    args = (*args[:4], lambda a: names(a), args[5])  # pylint: disable=unnecessary-lambda
    lay = extents.layout(*args)
    if declare:
        lay = extents.declared(*args, extents.declaration(lay))
    return lay, labels


@pytest.mark.parametrize("src", [S.PARALLEL, S.CELLS, S.STORES])
@pytest.mark.parametrize("declare", [False, True])
def test_a_layout_round_trips_through_pickle(src, declare):
    """A layout whose names are a closure loads back from its pickle with the same JSON, cells
    and ``because`` record of every byte its program touches."""
    lay, _ = built(src, declare)
    again = pickle.loads(pickle.dumps(lay))
    assert again.json() == lay.json()
    got, got_again = C.cells(lay), C.cells(again)
    assert got_again.json() == got.json()
    touched = sorted(set().union(*lay.P.f.accesses.values()))
    assert touched
    assert [because(again, got_again, a) for a in touched] == [
        because(lay, got, a) for a in touched
    ]


def test_device_names_resolve_once_over_the_volatile_ranges():
    """A program's device names are the registers ``names`` gives in its volatile ranges, and
    a store's type names its register after a round trip."""
    lay, lb = built(S.PARALLEL, False)
    assert lay.P.names == {0xC000: "V_LO", 0xC001: "V_HI"}
    again = pickle.loads(pickle.dumps(lay))
    assert again.json()["types"][0]["fields"][0] == [lb["alo"], lb["ahi"] - 1, ["V_LO"]]
    assert not extents.Program(*inputs(S.PARALLEL)[0][:4]).names


def test_because_is_the_package_s_function_and_its_module_s():
    """``darc_cyty.because`` is the function; ``darc_cyty.because``'s module still holds it."""
    assert darc_cyty.because is because
    assert callable(darc_cyty.because)
