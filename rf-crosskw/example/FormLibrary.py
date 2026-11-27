"""Demo library: records every call so tests can check what was received."""

from __future__ import annotations

from dataclasses import dataclass

from robot.api.deco import keyword

from crosskw import action, library, target


@dataclass(frozen=True)
class Field:
    name: str
    index: int = 0


@dataclass(frozen=True)
class Cell:
    row: int
    column: str | None = None


@library
class FormLibrary:
    """Fills forms. Keywords are ``action x target``."""

    ROBOT_LIBRARY_SCOPE = "SUITE"

    def __init__(self, prefix: str = ""):
        """``prefix`` is prepended to every recorded call."""
        self.prefix = prefix
        self.calls: list[str] = []

    def _record(self, text: str) -> None:
        self.calls.append(self.prefix + text)

    # targets

    @target("in field '${field}'", tags=["field"], group="field")
    def in_field(self, name: str, index: int = 0) -> Field:
        """Field with label ``name``; ``index`` picks among duplicates."""
        self._record(f"in_field({name!r}, index={index!r})")
        return Field(name, index)

    @target(r"in row ${row:\d+}", group="row")
    def in_row(self, row: int, /, column: str | None = None) -> Cell:
        """Table cell in ``row``, optionally in ``column``.

        Tags: table
        """
        self._record(f"in_row({row!r}, column={column!r})")
        return Cell(row, column)

    # actions

    @action("Select '${color}'", group="field")
    def select_color(self, target: Field, color: str, *, force: bool = False) -> str:
        """Select ``color`` in a field (fields only)."""
        self._record(f"select_color({target!r}, {color!r}, force={force!r})")
        return color

    @action("Type '${text}'", group=["field", "row"])
    def type_text(self, target, text: str, delay: float = 0.0, *keys: str) -> None:
        """Type ``text``, then press ``keys``."""
        self._record(f"type_text({target!r}, {text!r}, delay={delay!r}, keys={keys!r})")

    @action("Click", tags="mouse", group=["field", "row"])
    def click(self, target: Field | Cell, button: str = "left", **modifiers: bool) -> None:
        """Click with ``button`` holding ``modifiers``."""
        self._record(f"click({target!r}, button={button!r}, modifiers={modifiers!r})")

    # plain keywords still work

    @keyword
    def get_calls(self) -> list[str]:
        """Return recorded calls and reset."""
        calls, self.calls = self.calls, []
        return calls

    def helper_not_a_keyword(self):
        pass
