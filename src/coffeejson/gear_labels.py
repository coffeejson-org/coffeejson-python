"""Display labels for gear ids, from the vendored gear registry.

An id is identity and a name is display, so a consumer picks the name when it
shows one, from the registry it holds
(https://coffeejson.org/docs/spec/06-vocabularies#gear-registry).
Aliases resolve to the name of their canonical entry.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Any

from ._data import GEAR_REGISTRY_FILE, data_json

_ENTRIES: list[dict[str, Any]] = data_json(GEAR_REGISTRY_FILE)["gear"]


def _registry_labels(lang: str | None = None) -> Mapping[str, str]:
    rows: list[tuple[str, str]] = []
    for entry in _ENTRIES:
        maker = entry.get("names", {}).get(lang)
        shown = entry["label"] if maker is None else maker["name"]
        rows.extend((gear_id, shown) for gear_id in (entry["id"], *entry.get("aliases", ())))
    return MappingProxyType(dict(sorted(rows)))


GEAR_LABELS: Mapping[str, str] = _registry_labels()
"""The registry's neutral label for every gear id and alias."""

_LABELS_BY_LANGUAGE: dict[str, Mapping[str, str]] = {
    lang: _registry_labels(lang) for lang in {t for e in _ENTRIES for t in e.get("names", ())}
} | {"en": GEAR_LABELS}


def gear_labels_for(lang: str | None = None) -> Mapping[str, str]:
    """The names to show a reader of ``lang``, a BCP-47 tag, for every gear id and
    alias: the maker's own name in that language where the registry has one, else
    the label. ``ja-JP`` narrows to ``ja``, and any other tag gives
    :data:`GEAR_LABELS`.

    The tag is the reader's, never a document's ``lang``: the same gear reads the
    same way whatever language the document was written in.
    """
    tag = lang or ""
    by_language = _LABELS_BY_LANGUAGE
    return by_language.get(tag) or by_language.get(tag.split("-")[0]) or GEAR_LABELS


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
    id resolves to its name in ``labels`` first, which :func:`gear_labels_for`
    gives for the reader's language; ``custom`` and an unknown id use the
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
