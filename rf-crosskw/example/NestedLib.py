"""Nested components: NestedLib -> forms (Forms) -> inputs (Fields), grid (Tables).

Nesting is only packaging: NestedLib gets the same keywords as if it listed
inputs and grid itself.
"""

from __future__ import annotations

from parts import Driver, Fields, Input, Tables
from robot.api.deco import keyword

from crosskw import library, target


@library(components=["inputs", "grid"])
class Forms:
    """Reusable bundle of Fields + Tables."""

    def __init__(self, driver: Driver):
        self.inputs = Fields(driver)
        self.grid = Tables(driver)


@library(components=["forms"])
class NestedLib:
    """Root: its own target joins the pool with everything inside ``forms``."""

    def __init__(self, url: str = "nested"):
        self.driver = Driver(url, 0.0)
        self.forms = Forms(self.driver)

    @target("in dialog '${name}'", group="input")
    def in_dialog(self, name: str) -> Input:
        """Input inside the dialog ``name``."""
        self.driver.calls.append(f"in_dialog({name!r})")
        return Input(f"dialog:{name}")

    @keyword
    def get_calls(self) -> list[str]:
        """Return recorded calls and reset."""
        calls, self.driver.calls = self.driver.calls, []
        return calls
