"""Measurements and the unit conversions the format defines.

Units travel as identifiers (``gram``, ``celsius``), never display symbols
(https://coffeejson.org/docs/spec/06-vocabularies#units). Mass converts
gram⇄ounce, temperature celsius⇄fahrenheit and altitude meter⇄foot. Brew water
in ``milliliter`` counts 1 mL as 1 g where a mass is needed, and is shown as
written in every unit system; ``bar`` passes through as the one pressure unit.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Final, Literal

GRAMS_PER_OUNCE: Final = 28.349523125
METERS_PER_FOOT: Final = 0.3048

UnitSystem = Literal["as-authored", "metric", "imperial"]


@dataclass(frozen=True)
class Measurement:
    """A quantity: a single ``value``, or a ``min``/``max`` window when the
    source published one. At least one magnitude is present. As ``normalize``
    reads one it holds one or the other: beside a ``value``, the bounds are
    dropped."""

    unit: str
    value: float | None = None
    min: float | None = None
    max: float | None = None


def round1(n: float) -> float:
    """Round to one decimal as ECMAScript's ``Math.round(n * 10) / 10`` does:
    half rounds toward positive infinity, never to even."""
    scaled = n * 10
    if not math.isfinite(scaled):
        return scaled
    whole = math.floor(scaled)
    return (whole + 1 if scaled - whole >= 0.5 else whole) / 10


def magnitude(m: Measurement | None) -> float | None:
    """A single number to compute with — a window yields its midpoint, a
    one-sided window its stated bound. Never for display."""
    if m is None:
        return None
    if m.value is not None:
        return m.value
    if m.min is not None and m.max is not None:
        return (m.min + m.max) / 2
    return m.min if m.min is not None else m.max


def convert_mass_value(value: float, from_unit: str, to_unit: str) -> float | None:
    """Convert a mass magnitude, unrounded. ``None`` when either unit is not a
    mass the format defines."""
    if from_unit == to_unit:
        return value
    if from_unit == "gram" and to_unit == "ounce":
        return value / GRAMS_PER_OUNCE
    if from_unit == "ounce" and to_unit == "gram":
        return value * GRAMS_PER_OUNCE
    return None


def convert_water_value(value: float, from_unit: str, to_unit: str) -> float | None:
    """Convert a magnitude of brew water, unrounded, counting 1 mL as 1 g: the
    format's nominal conversion, for ``water`` and ``to_water`` and nothing else."""
    # Not a branch of `convert_mass_value`, which also reads a dose, a yield and
    # an addition: there a volume would then derive a ratio the format refuses.
    if from_unit == to_unit:
        return value

    def as_mass(unit: str) -> str:
        return "gram" if unit == "milliliter" else unit

    return convert_mass_value(value, as_mass(from_unit), as_mass(to_unit))


def _as_double(n: float) -> float:
    # Not `float(n)` alone: an integer past the double range raises there.
    try:
        return float(n)
    except OverflowError:
        return math.inf if n > 0 else -math.inf


def map_magnitudes(m: Measurement, f: Callable[[float], float], unit: str) -> Measurement:
    """Apply ``f`` bound by bound, rounding each to one decimal, so a window
    stays a window."""
    return Measurement(
        unit=unit,
        value=None if m.value is None else round1(f(_as_double(m.value))),
        min=None if m.min is None else round1(f(_as_double(m.min))),
        max=None if m.max is None else round1(f(_as_double(m.max))),
    )


def round_measurement(m: Measurement) -> Measurement:
    """Each magnitude rounded to one decimal, unit unchanged."""
    return map_magnitudes(m, lambda n: n, m.unit)


def convert_measurement(m: Measurement, system: UnitSystem) -> Measurement:
    """Express ``m`` in ``system``. Every unit without a conversion passes
    through untouched."""
    if system == "as-authored":
        return m
    to_metric = system == "metric"
    if m.unit == "ounce":
        return map_magnitudes(m, lambda n: n * GRAMS_PER_OUNCE, "gram") if to_metric else m
    if m.unit == "gram":
        return m if to_metric else map_magnitudes(m, lambda n: n / GRAMS_PER_OUNCE, "ounce")
    if m.unit == "fahrenheit":
        return map_magnitudes(m, lambda n: (n - 32) * 5 / 9, "celsius") if to_metric else m
    if m.unit == "celsius":
        return m if to_metric else map_magnitudes(m, lambda n: n * 9 / 5 + 32, "fahrenheit")
    if m.unit == "foot":
        return map_magnitudes(m, lambda n: n * METERS_PER_FOOT, "meter") if to_metric else m
    if m.unit == "meter":
        return m if to_metric else map_magnitudes(m, lambda n: n / METERS_PER_FOOT, "foot")
    return m
