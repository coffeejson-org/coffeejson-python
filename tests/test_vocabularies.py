"""Line 9 of README § Conformance: every closed set vended matches the schema's ``enum``
for its member, in the schema's order, and every enum the schema defines is vended."""

from __future__ import annotations

import re
from typing import Any

import pytest
from conftest import SPEC_DIR, load_json

from coffeejson import vocabularies

SCHEMA: dict[str, Any] = load_json(SPEC_DIR / "docs" / "schema" / "coffeejson-1.0.schema.json")

# Each vended closed set, and the schema member whose `enum` it is.
CLOSED_SETS: dict[str, tuple[str, ...]] = {
    "BREW_METHODS": ("method",),
    "STEP_KINDS": ("step", "kind"),
    "PROCESSES": ("process",),
    "ROAST_LEVELS": ("bean", "roast_level"),
    "BEAN_FORMS": ("bean", "form"),
    "FILTER_MATERIALS": ("filter", "material"),
    "GRIND_SIZES": ("grind", "size"),
    "QUANTITY_BASES": ("recipe", "basis"),
    "ORIGIN_TYPES": ("origin", "type"),
    "PARTY_TYPES": ("party", "type"),
    "PREFERRED_EXTRACTIONS": ("bean", "preferred_extraction"),
    "MASS_UNITS": ("massMeasurement", "unit"),
    "WATER_UNITS": ("waterMeasurement", "unit"),
    "TEMPERATURE_UNITS": ("tempMeasurement", "unit"),
    "PRESSURE_UNITS": ("pressureMeasurement", "unit"),
    "ALTITUDE_UNITS": ("altitude", "unit"),
}

OPEN_REGISTRIES: dict[str, tuple[str, ...]] = {
    "RECOMMENDED_ADDITION_TYPES": ("addition", "type"),
    "RECOMMENDED_PRODUCER_ROLES": ("party", "role"),
}


def _schema_member(definition: str, *members: str) -> dict[str, Any]:
    node: dict[str, Any] = SCHEMA["$defs"][definition]
    for name in members:
        node = node["properties"][name]
    return node


def _all_enums(node: object) -> list[list[str]]:
    if isinstance(node, dict):
        found = [node["enum"]] if "enum" in node else []
        return found + [e for v in node.values() for e in _all_enums(v)]
    if isinstance(node, list):
        return [e for v in node for e in _all_enums(v)]
    return []


@pytest.mark.parametrize("name", CLOSED_SETS)
def test_closed_set_matches_schema_enum(name: str) -> None:
    expected = tuple(_schema_member(*CLOSED_SETS[name])["enum"])
    assert getattr(vocabularies, name) == expected


def test_every_schema_enum_is_vended() -> None:
    vended = {getattr(vocabularies, name) for name in CLOSED_SETS}
    assert {tuple(e) for e in _all_enums(SCHEMA)} <= vended


@pytest.mark.parametrize("name", OPEN_REGISTRIES)
def test_open_registry_matches_schema_examples(name: str) -> None:
    expected = tuple(_schema_member(*OPEN_REGISTRIES[name])["examples"])
    assert getattr(vocabularies, name) == expected


def test_defaults_are_the_schema_defaults() -> None:
    assert vocabularies.DEFAULT_STEP_KIND == _schema_member("step", "kind")["default"] == "pour"
    assert _schema_member("recipe", "basis")["default"] == vocabularies.DEFAULT_QUANTITY_BASIS
    assert vocabularies.DEFAULT_QUANTITY_BASIS == "water"


def test_units_is_the_union_of_the_unit_sets() -> None:
    union = [
        u for name in CLOSED_SETS if name.endswith("_UNITS") for u in getattr(vocabularies, name)
    ]
    assert tuple(dict.fromkeys(union)) == vocabularies.UNITS


def test_names_and_order_match_the_reference_implementation() -> None:
    source = (SPEC_DIR / "packages" / "core" / "src" / "vocabularies.ts").read_text("utf-8")
    reference = {
        m.group(1): tuple(re.findall(r'"([^"]+)"', m.group(2)))
        for m in re.finditer(r"export const (\w+) = \[(.*?)\] as const;", source, re.DOTALL)
    }
    assert set(reference) == set(CLOSED_SETS) | set(OPEN_REGISTRIES)
    for name, tokens in reference.items():
        assert getattr(vocabularies, name) == tokens, name
