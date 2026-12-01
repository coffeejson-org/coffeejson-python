"""The association rule shared by ``bean_ref`` and ``recipe_ref``.

A reference present resolves to the member whose ``id`` matches it byte for
byte; unresolved, the referrer is left unlinked rather than an error is raised.
A reference absent yields every member, because co-location links only a
single bean (https://coffeejson.org/docs/spec/02-envelope#association-explicit-reference).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TypeVar

T = TypeVar("T")


def associated_members(
    members: Sequence[T], ref: str | None, id_of: Callable[[T], str | None]
) -> list[T]:
    if not members:
        return []
    if ref is not None:
        # Ids are unique within a collection; a document breaking that is
        # malformed, and every reference to the shared id is unresolved rather
        # than a guess at which member was meant.
        hits = [m for m in members if id_of(m) == ref]
        return hits if len(hits) == 1 else []
    return list(members)


def associated_member(
    members: Sequence[T], ref: str | None, id_of: Callable[[T], str | None]
) -> T | None:
    """The one member a referrer is about — ``None`` unless there is exactly
    one, since naming one of three candidates invents a link."""
    hits = associated_members(members, ref, id_of)
    return hits[0] if len(hits) == 1 else None
