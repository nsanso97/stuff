"""Real ``type`` statements (3.12+ only); imported by test_type_alias.py."""

import typing

from crosskw import action, library, target

type Count = int
type CountAlias = Count  # alias of an alias


@library
class AliasLib:
    @target("by a", group="g")
    def by_a(self) -> CountAlias:
        return 1

    @action("Repeat", group="g")
    def repeat(
        self,
        target: Count,
        times: CountAlias,
        *,
        sizes: list[Count] | None = None,
        old: typing.List[Count] | None = None,  # noqa: UP006 - typing generics must resolve too
    ) -> str:
        return f"{type(times).__name__}:{times!r}"
