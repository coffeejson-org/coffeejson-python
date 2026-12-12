"""The producer lint that looks gear up in the registry.

No schema lists gear ids, so ``brand`` or ``model`` beside a registered one is a
lookup in the registry file, made here
(https://coffeejson.org/docs/spec/07-versioning#the-published-schema).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ._data import GEAR_REGISTRY_FILE, data_json
from .schema import Issue, leaf_of

_SLOTS = (("brewer",), ("basket",), ("grind", "grinder"))


def gear_registry_issues(
    document: object, registry: Mapping[str, Any] | None = None
) -> list[Issue]:
    """Every Gear object stating ``brand`` or ``model`` beside an ``id`` or alias
    the registry carries, which supplies both. The issue's keyword is
    ``"registry"``.

    An ``id`` the registry lacks is not reported, because a document may name
    gear a newer registry carries. Pass a newer ``gear.json``, parsed, as
    ``registry``. Like the authoring schema, a producer lint and never an import
    gate.
    """
    entries = (data_json(GEAR_REGISTRY_FILE) if registry is None else registry)["gear"]
    known = {gear_id for e in entries for gear_id in (e["id"], *e.get("aliases", ()))}
    recipes = document.get("recipes") if isinstance(document, dict) else None
    issues: list[Issue] = []
    for index, recipe in enumerate(recipes if isinstance(recipes, list) else ()):
        for slot in _SLOTS:
            gear: Any = recipe
            for key in slot:
                gear = gear.get(key) if isinstance(gear, dict) else None
            if not isinstance(gear, dict) or not ("brand" in gear or "model" in gear):
                continue
            gear_id = gear.get("id")
            if not isinstance(gear_id, str) or gear_id not in known:
                continue
            path = ("recipes", index, *slot)
            issues.append(
                Issue(
                    keyword="registry",
                    path=path,
                    leaf=leaf_of(path),
                    message="brand and model belong to gear the registry lacks, "
                    f'and the registry supplies them for "{gear_id}"',
                )
            )
    return issues
