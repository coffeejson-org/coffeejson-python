"""Display labels for gear ids, from the vendored gear registry.

A document naming registered gear carries no display string of its own: the id
is the wire form and the label is the edge
(https://coffeejson.org/docs/spec/01-overview#design-principles, principle 2).
Aliases resolve to the label of their canonical entry.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from ._data import GEAR_REGISTRY_FILE, data_json


def _registry_labels() -> Mapping[str, str]:
    rows: list[tuple[str, str]] = []
    for entry in data_json(GEAR_REGISTRY_FILE)["gear"]:
        rows.append((entry["id"], entry["label"]))
        rows.extend((alias, entry["label"]) for alias in entry.get("aliases", ()))
    return MappingProxyType(dict(sorted(rows)))


GEAR_LABELS: Mapping[str, str] = _registry_labels()
"""The registry's neutral label for every gear id and alias."""


def _names_variant(text: str, variant: str) -> bool:
    """Whether ``text`` already names ``variant`` as a word of its own, so the
    ``S`` inside "Switch" is not the variant ``S``."""
    pattern = rf"(?<![A-Za-z0-9]){re.escape(variant)}(?![A-Za-z0-9])"
    return re.search(pattern, text) is not None


def _str_member(o: dict[str, Any], key: str) -> str | None:
    v = o.get(key)
    return v if isinstance(v, str) else None


def gear_label(g: object, labels: Mapping[str, str] = GEAR_LABELS) -> str:
    """The display label for a Gear object straight off the wire, or ``""``.

    Order follows https://coffeejson.org/docs/spec/03-recipe#gear-object: a known
    id resolves to the registry label first; ``custom`` and an unknown id use the
    producer's ``label``, then brand and model, then the bare id. ``variant`` is
    appended unless a stated label already names it.
    """
    if not isinstance(g, dict):
        return ""
    gear_id = _str_member(g, "id") or ""
    label = _str_member(g, "label") or None
    brand_model = " ".join(s for s in (_str_member(g, "brand"), _str_member(g, "model")) if s)
    known = labels.get(gear_id) if gear_id and gear_id != "custom" else None
    variant = _str_member(g, "variant") or ""
    if known is None and label is not None:
        return f"{label} {variant}" if variant and not _names_variant(label, variant) else label
    # `custom` marks off-registry gear and is never a product name.
    base = known if known is not None else (brand_model or ("" if gear_id == "custom" else gear_id))
    if not base:
        return ""
    return f"{base} {variant}" if variant else base
