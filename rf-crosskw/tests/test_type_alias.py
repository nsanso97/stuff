"""Type aliases are unwrapped for RF conversion: ``type A = int`` *is* ``int``."""

import sys
import typing
from pathlib import Path
from typing import cast

import pytest
from robot import run
from typing_extensions import TypeAliasType

from crosskw import DynamicLibrary, action, library, target

ROOT = Path(__file__).resolve().parents[1]
py312 = pytest.mark.skipif(sys.version_info < (3, 12), reason="`type` statement needs 3.12+")


def api(obj: object) -> DynamicLibrary:
    return cast("DynamicLibrary", obj)


# --- backport: runs on every version ------------------------------------------

Count = TypeAliasType("Count", int)
CountAlias = TypeAliasType("CountAlias", Count)


@library
class BackportLib:
    @target("by count", group="g")
    def by_count(self) -> CountAlias:
        return 1

    @action("Use", group="g")
    def use(self, target: Count, times: CountAlias, *, many: list[Count] | None = None) -> str:
        return f"{type(times).__name__}:{times!r}"


def test_backport_types_are_resolved_for_robot():
    types = api(BackportLib()).get_keyword_types("Use by count")
    assert types["times"] is int
    assert types["many"] == (list[int] | None)


# --- real `type` statements -------------------------------------------------------


@pytest.fixture
def alias_lib():
    sys.path.insert(0, str(ROOT / "tests" / "py312"))
    try:
        import alias_lib  # syntax only valid on 3.12+

        yield alias_lib
    finally:
        sys.path.remove(str(ROOT / "tests" / "py312"))


@py312
def test_type_statement_types_for_robot(alias_lib):
    types = api(alias_lib.AliasLib()).get_keyword_types("Repeat by a")
    assert types["times"] is int
    assert types["sizes"] == (list[int] | None)
    assert types["old"] == (typing.List[int] | None)  # noqa: UP006


@py312
def test_type_statement_conversion_in_robot(alias_lib, tmp_path):
    suite = tmp_path / "alias.robot"
    suite.write_text(
        "*** Settings ***\nLibrary    alias_lib.AliasLib\n"
        "*** Test Cases ***\nT\n    ${r} =    Repeat by a    3\n    Should Be Equal    ${r}    int:3\n"
    )
    out = tmp_path / "out.txt"
    with out.open("w") as stdout:
        rc = run(
            str(suite), outputdir=str(tmp_path), pythonpath=[str(ROOT), str(ROOT / "tests" / "py312")], stdout=stdout
        )
    assert rc == 0, out.read_text()
