"""Presets: one function, several keywords, via ``functools.partial`` and ``partialmethod``.

- ``partial`` on a bound method, in ``__init__``: wrap an external driver that
  knows nothing about crosskw.
- ``partialmethod`` at class level: binds like a method, so it gets ``self``.

Preset by keyword. A parameter preset by keyword, and every one after it,
becomes named-only (like ``partial`` itself). Preset by position only what
comes before the target: positional presets fill from the left.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial, partialmethod

from robot.api.deco import keyword

from crosskw import ANY, action, library, target


@dataclass(frozen=True)
class Button:
    label: str


@dataclass(frozen=True)
class Page:
    title: str


class Mouse:
    """External driver: plain class, no crosskw decorators."""

    def __init__(self):
        self.calls: list[str] = []

    def click(self, target, button: str = "left", count: int = 1, *, modifiers: str = "") -> None:
        """Click ``target`` ``count`` times with ``button``, holding ``modifiers``."""
        self.calls.append(f"click({target!r}, button={button!r}, count={count!r}, modifiers={modifiers!r})")

    def press(self, target, key: str, times: int, delay: float = 0.0) -> None:
        """Press ``key`` on ``target`` ``times`` times."""
        self.calls.append(f"press({target!r}, key={key!r}, times={times!r}, delay={delay!r})")


@library
class MouseLib:
    """Mouse and keyboard keywords built from presets."""

    ROBOT_LIBRARY_SCOPE = "SUITE"

    def __init__(self):
        self.mouse = mouse = Mouse()
        # partial on a bound method: called as is, no ``self``
        self.click = action("Click", group="ui")(partial(mouse.click, button="left"))
        self.right_click = action("Right Click", group="ui")(partial(mouse.click, button="right"))
        self.double_click = action("Double Click", group="ui")(partial(mouse.click, count=2))
        # ``key`` is a required positional: presetting it makes ``times`` named-only
        self.press_enter = action("Press Enter", group="ui")(partial(mouse.press, key="ENTER"))

    # targets

    @target("on button '${label}'", group="ui")
    def on_button(self, label: str) -> Button:
        """Button with ``label``."""
        return Button(label)

    @target("on page '${title}'", group="page")
    def on_page(self, title: str) -> Page:
        """Page with ``title``; only the logging actions work on pages."""
        return Page(title)

    # partialmethod at class level: binds like a method, so ``_log`` gets ``self``

    def _log(self, target, level: str, message: str = "") -> None:
        """Log ``message`` about the target at ``level``."""
        self.mouse.calls.append(f"log({target!r}, level={level!r}, message={message!r})")

    log_info = action("Log Info", group=ANY)(partialmethod(_log, level="INFO"))
    log_warning = action("Log Warning", group=ANY)(partialmethod(_log, level="WARN"))

    @keyword
    def get_calls(self) -> list[str]:
        """Return recorded calls and reset."""
        calls, self.mouse.calls = self.mouse.calls, []
        return calls
