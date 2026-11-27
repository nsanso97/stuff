"""Components shared by WebLib and NestedLib. Plain classes, no ``@library``."""

from __future__ import annotations

from dataclasses import dataclass, field

from robot.api.deco import keyword

from crosskw import action, target


@dataclass
class Driver:
    url: str
    timeout: float
    calls: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Input:
    label: str


@dataclass(frozen=True)
class Row:
    number: int


class Fields:
    """Form inputs."""

    def __init__(self, driver: Driver):
        self.driver = driver

    @target("in input '${label}'", group="input")
    def in_input(self, label: str) -> Input:
        """Input with ``label``."""
        self.driver.calls.append(f"in_input({label!r})")
        return Input(label)

    @action("Fill '${text}'", group="input")
    def fill(self, target: Input, text: str, *, clear: bool = True) -> None:
        """Fill ``text``; ``clear`` empties it first."""
        self.driver.calls.append(f"fill({target!r}, {text!r}, clear={clear!r})")


class Tables:
    """Tables."""

    def __init__(self, driver: Driver):
        self.driver = driver

    @target(r"in row ${number:\d+}", group="row")
    def in_row(self, number: int) -> Row:
        """Row ``number``."""
        self.driver.calls.append(f"in_row({number!r})")
        return Row(number)

    @action("Read", group=["input", "row"])
    def read(self, target: Input | Row, strip: bool = False) -> str:
        """Read the text of the target."""
        self.driver.calls.append(f"read({target!r}, strip={strip!r})")
        return f"text of {target!r}"

    @keyword
    def row_count(self) -> int:
        """Plain keyword from a component."""
        return 3


class Accounts:
    """Blocking by group: ids are all ints, but users and orders don't mix."""

    def __init__(self, driver: Driver):
        self.driver = driver

    @target("for user ${user}", group="user")
    def for_user(self, user: int) -> int:
        """User with id ``user``."""
        self.driver.calls.append(f"for_user({user!r})")
        return user

    @target("for order ${order}", group="order")
    def for_order(self, order: int) -> int:
        """Order with id ``order``."""
        self.driver.calls.append(f"for_order({order!r})")
        return order

    @action("Delete", group="user")
    def delete(self, target: int) -> None:
        """Delete a user (users only)."""
        self.driver.calls.append(f"delete({target!r})")

    @action("Refund", group="order")
    def refund(self, target: int) -> None:
        """Refund an order (orders only)."""
        self.driver.calls.append(f"refund({target!r})")

    @action("Audit", group=["user", "order"])
    def audit(self, target: int) -> None:
        """Audit any id."""
        self.driver.calls.append(f"audit({target!r})")
