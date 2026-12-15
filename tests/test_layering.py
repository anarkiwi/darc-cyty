"""darc-cyty sits below deity-informant and its consumers: no module of it imports them, and
its installed metadata names only the layers below it."""

import ast
import importlib.metadata
import pathlib

import darc_cyty

PACKAGE = pathlib.Path(darc_cyty.__file__).parent


def imported(path):
    """The top-level module names ``path`` imports."""
    out = set()
    for node in ast.walk(ast.parse(path.read_text("utf-8"))):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            out.add(node.module.split(".")[0])
    return out


def test_no_module_imports_a_layer_above():
    for path in sorted(PACKAGE.rglob("*.py")):
        assert not imported(path) & set(darc_cyty.ABOVE), path


def test_imported_finds_a_layer_above(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("import os\nfrom deity_informant.cgen import printer\n", "utf-8")
    assert imported(bad) & set(darc_cyty.ABOVE) == {"deity_informant"}


def test_requirements_are_the_layers_below():
    names = {
        r.split(";")[0].split("[")[0].split(">")[0].split("=")[0].strip().lower()
        for r in importlib.metadata.requires("darc-cyty")
        if "extra ==" not in r
    }
    assert {"cloudchaymber", "awhbitahl"} <= names
    assert not names & {a.replace("_", "-") for a in darc_cyty.ABOVE}
