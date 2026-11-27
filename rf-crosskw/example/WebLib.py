"""Library composed of components (design A)."""

from __future__ import annotations

from parts import Accounts, Driver, Fields, Tables
from robot.api.deco import keyword

from crosskw import library


@library(components=["fields", "tables", "accounts"])
class WebLib:
    """Web forms; actions and targets of all components share one pool."""

    ROBOT_LIBRARY_SCOPE = "SUITE"

    def __init__(self, url: str, timeout: float = 5.0):
        """Open ``url``; ``timeout`` in seconds."""
        self.driver = Driver(url, timeout)
        self.fields = Fields(self.driver)
        self.tables = Tables(self.driver)
        self.accounts = Accounts(self.driver)

    @keyword
    def get_calls(self) -> list[str]:
        """Return recorded calls (prefixed with url and timeout) and reset."""
        calls, self.driver.calls = self.driver.calls, []
        return [f"{self.driver.url}|{self.driver.timeout}|{c}" for c in calls]
