"""Every closed set the schema defines, read from the vendored runtime schema.

One source per set: the schema's ``enum``, in the schema's order, read at import
time. These are views for matching, never gates: forward compatibility requires
a consumer to accept an unknown value and map it to the vocabulary's fallback
(https://coffeejson.org/docs/spec/06-vocabularies#index), so nothing in this
package rejects a document over one.
"""

from __future__ import annotations

from typing import Any

from ._data import RUNTIME_SCHEMA_FILE, data_json

_DEFS: dict[str, Any] = data_json(RUNTIME_SCHEMA_FILE)["$defs"]


def _member(definition: str, *members: str) -> dict[str, Any]:
    node: dict[str, Any] = _DEFS[definition]
    for name in members:
        node = node["properties"][name]
    return node


def _enum(definition: str, *members: str) -> tuple[str, ...]:
    return tuple(_member(definition, *members)["enum"])


BREW_METHODS = _enum("method")
"""Brewing technique. Unknown value → ``other``."""

STEP_KINDS = _enum("step", "kind")
"""Step kind. Unknown value → ``other``."""

DEFAULT_STEP_KIND: str = _member("step", "kind")["default"]
"""A step stating no ``kind`` is a pour — the schema's own default."""

PROCESSES = _enum("process")
"""Post-harvest process; a coffee can state several. Unknown value → ``other``."""

ROAST_LEVELS = _enum("bean", "roast_level")
"""Roast level, an ordered scale. Unknown value → ignore the field."""

BEAN_FORMS = _enum("bean", "form")
"""The physical form a coffee is sold in. Unknown value → ``other``."""

FILTER_MATERIALS = _enum("filter", "material")
"""What the brew filter is made of. Unknown value → ``other``."""

GRIND_SIZES = _enum("grind", "size")
"""Qualitative grind coarseness, finest to coarsest. Unknown value → ignore."""

QUANTITY_BASES = _enum("recipe", "basis")
"""Which quantity a recipe states its brew by."""

DEFAULT_QUANTITY_BASIS: str = _member("recipe", "basis")["default"]
"""A recipe stating no ``basis`` is stated by its water."""

ORIGIN_TYPES = _enum("origin", "type")
"""Single origin or blend. Unknown or absent → derive from the item count."""

PARTY_TYPES = _enum("party", "type")
"""What kind of party a credit names. Unknown → infer from the crediting field."""

PREFERRED_EXTRACTIONS = _enum("bean", "preferred_extraction")
"""What a roaster roasted the coffee for. Unknown value → ignore the field."""

MASS_UNITS = _enum("massMeasurement", "unit")
"""Coffee dose and beverage yield."""

WATER_UNITS = _enum("waterMeasurement", "unit")
"""Brew water — a mass, or the volume a source published. A reader counts 1
``milliliter`` as 1 gram."""

TEMPERATURE_UNITS = _enum("tempMeasurement", "unit")
"""Water temperature."""

PRESSURE_UNITS = _enum("pressureMeasurement", "unit")
"""Brew pressure."""

ALTITUDE_UNITS = _enum("altitude", "unit")
"""Growing altitude."""

UNITS: tuple[str, ...] = tuple(
    dict.fromkeys(MASS_UNITS + WATER_UNITS + TEMPERATURE_UNITS + PRESSURE_UNITS + ALTITUDE_UNITS)
)
"""Every unit identifier the format defines, derived from the five sets."""

RECOMMENDED_ADDITION_TYPES: tuple[str, ...] = tuple(_member("addition", "type")["examples"])
"""Recommended ``addition.type`` values — an open registry, so any non-empty
string is valid; ``ice`` is the one with a defined effect."""

RECOMMENDED_PRODUCER_ROLES: tuple[str, ...] = tuple(_member("party", "role")["examples"])
"""Recommended party ``role`` values — an open registry."""
