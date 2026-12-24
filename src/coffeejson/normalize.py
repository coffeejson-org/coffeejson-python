"""The total projection from any JSON value to a typed, read-only view.

:func:`normalize` never raises and never validates: a fragment the format
repairs is read as repaired, any other invalid one is dropped, and code
downstream never re-checks. There is no version gate here either; that is the
codec's. Derived values — whether a recipe is an espresso, its ratio, water
derived from a ratio, per-pour deltas, extraction yield, association — follow
the reference implementation exactly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from ._association import associated_member
from ._readers import (
    calendar_day,
    is_obj,
    measurement,
    num,
    obj_items,
    party_name,
    positive_measurement,
    present,
    present_arr,
    str_arr,
    string,
)
from ._units import (
    Measurement,
    convert_mass_value,
    convert_water_value,
    magnitude,
    map_magnitudes,
)
from .gear_labels import gear_label


@dataclass(frozen=True)
class NormalizedStep:
    kind: str | None
    at_s: float | None
    to_water: Measurement | None
    pour_delta: Measurement | None
    """The per-pour increment: cumulative ``to_water`` against the last
    cumulative seen, so a non-pour step does not break the chain and the first
    targeted step fills from 0. ``None`` unless strictly positive. Unrounded."""
    text: str


@dataclass(frozen=True)
class NormalizedGrind:
    grinder_label: str
    setting: str | None
    microns_approx: float | None
    size: str | None
    """Qualitative coarseness as authored; an unrecognized token is carried."""


@dataclass(frozen=True)
class NormalizedParty:
    name: str
    role: str | None
    """An open registry, so an unrecognized role is carried for display."""
    url: str | None
    type: str | None


@dataclass(frozen=True)
class NormalizedOriginItem:
    name: str | None
    country: str | None
    region: str | None
    producers: tuple[NormalizedParty, ...]
    altitude: Measurement | None
    varietals: tuple[str, ...]
    process: tuple[str, ...]
    harvest_time: str | None
    percentage: float | None


@dataclass(frozen=True)
class NormalizedBean:
    id: str | None
    name: str | None
    roaster: NormalizedParty | None
    url: str | None
    origin_items: tuple[NormalizedOriginItem, ...]
    process: tuple[str, ...]
    drying_method: str | None
    varietals: tuple[str, ...]
    roast_level: str | None
    roast_agtron: float | None
    roast_date: str | None
    """``YYYY-MM-DD``, and ``None`` when the string names no real day."""
    roaster_notes: tuple[str, ...]
    description: str | None


@dataclass(frozen=True)
class NormalizedAddition:
    kind: Literal["ice", "other"]
    type: str | None
    """As authored. An open registry, so an unrecognized type is carried for display."""
    amount: Measurement | None
    temperature: Measurement | None
    note: str | None


@dataclass(frozen=True)
class NormalizedFilter:
    material: str
    label: str | None


@dataclass(frozen=True)
class NormalizedFinishWindow:
    """The whole brew's time as its source prints it, in seconds from brew
    start. At least one bound is stated."""

    min: float | None
    max: float | None


@dataclass(frozen=True)
class NormalizedRecipe:
    id: str | None
    title: str | None
    """``None`` where the document states no title, or one that is empty or
    blank: show a placeholder of your own."""
    method: str | None
    is_espresso: bool
    brewer_label: str
    coffee: Measurement | None
    water: Measurement | None
    """As stated, or derived from ``ratio`` and the dose."""
    yield_: Measurement | None
    """The wire member ``yield`` (a Python keyword)."""
    ratio: float | None
    """Water ÷ coffee by mass for a water-basis recipe, yield ÷ coffee for an
    espresso; measurements beat a stated ratio. Water by volume counts 1 mL as
    1 g. Unrounded."""
    ratio_derived: bool
    """Whether ``ratio`` comes from a window's midpoint, so a surface that shows
    it must mark it. ``False`` for a ratio the author stated."""
    water_temp: Measurement | None
    grind: NormalizedGrind | None
    pressure: Measurement | None
    preinfusion_s: float | None
    basket_label: str
    filter: NormalizedFilter | None
    steps: tuple[NormalizedStep, ...]
    finish_s: float | None
    finish_window_s: NormalizedFinishWindow | None
    """A surface that needs one time uses ``finish_s``, or derives one from this
    and says so."""
    recommended: bool
    bean: NormalizedBean | None
    notes: str | None
    additions: tuple[NormalizedAddition, ...]
    author: NormalizedParty | None
    based_on: str | None
    description: str | None
    lang: str | None
    date_published: str | None
    """``YYYY-MM-DD``, and ``None`` when the string names no real day."""


@dataclass(frozen=True)
class NormalizedGenerator:
    name: str
    version: str | None
    url: str | None


@dataclass(frozen=True)
class NormalizedPerceived:
    """How the cup was perceived; both axes run -1 to 1 with 0 "about right"."""

    extraction: float | None
    strength: float | None


@dataclass(frozen=True)
class NormalizedMeasured:
    """What an instrument read, kept apart from the impression."""

    tds: float | None
    yield_: Measurement | None
    """The beverage mass actually weighed, as authored (wire member ``yield``)."""


@dataclass(frozen=True)
class NormalizedTasting:
    id: str | None
    rating: float | None
    perceived: NormalizedPerceived | None
    descriptors: tuple[str, ...]
    note: str | None
    lang: str | None
    measured: NormalizedMeasured | None
    extraction_yield: float | None
    """Percent, derived and never carried on the wire. Unrounded."""
    recipe: NormalizedRecipe | None
    """Resolved by an exact ``recipe_ref`` match only; co-location links a
    coffee, never a recipe."""
    bean: NormalizedBean | None
    """By the tasting's own ``bean_ref`` first, co-location otherwise."""


@dataclass(frozen=True)
class NormalizedDoc:
    beans: tuple[NormalizedBean, ...]
    recipes: tuple[NormalizedRecipe, ...]
    tastings: tuple[NormalizedTasting, ...]
    generator: NormalizedGenerator | None


def _parties(v: object) -> list[NormalizedParty]:
    # An entry naming nobody credits nobody, so it is dropped. The role is
    # carried whatever it says.
    out: list[NormalizedParty] = []
    for p in obj_items(v):
        name = party_name(p)
        if name is not None:
            out.append(
                NormalizedParty(
                    name=name,
                    role=present(p.get("role")),
                    url=string(p.get("url")),
                    type=string(p.get("type")),
                )
            )
    return out


def _party(v: object) -> NormalizedParty | None:
    found = _parties([v])
    return found[0] if found else None


def _filter_of(v: object) -> NormalizedFilter | None:
    # The material is what changes the cup, so a filter without one is absent
    # rather than an empty row.
    if not is_obj(v):
        return None
    material = string(v.get("material"))
    return NormalizedFilter(material=material, label=present(v.get("label"))) if material else None


def _scale_magnitudes(m: Measurement, by: float) -> Measurement | None:
    # A window scales bound by bound and stays a window.
    if m.value is None and m.min is None and m.max is None:
        return None
    return map_magnitudes(m, lambda n: n * by, m.unit)


def _grams(m: Measurement | None) -> float | None:
    # `ratio` is water ÷ coffee BY MASS, so both operands come to grams. A dose
    # or a yield by volume, or an unrecognized unit, derives nothing.
    value = magnitude(m)
    return None if m is None or value is None else convert_mass_value(value, m.unit, "gram")


def _water_grams(m: Measurement | None) -> float | None:
    value = magnitude(m)
    return None if m is None or value is None else convert_water_value(value, m.unit, "gram")


def _finish_window_of(v: object) -> NormalizedFinishWindow | None:
    if not is_obj(v):
        return None
    low, high = num(v.get("min")), num(v.get("max"))
    return None if low is None and high is None else NormalizedFinishWindow(min=low, max=high)


def _is_window(m: Measurement | None) -> bool:
    return m is not None and m.value is None


def _plain_decimal(n: float) -> str:
    """The shortest decimal that reads back as ``n``, with no exponent: the text
    a number in a grind's ``setting`` reads as."""
    if isinstance(n, int):
        return int.__repr__(n)
    if n == 0:
        return "0"
    # Not `str(n)`: it writes 22.0 for an integral float and an exponent from 1e16.
    # Not `Decimal.normalize()`: it rounds to the caller's decimal context.
    text = format(Decimal(float.__repr__(n)), "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def _setting(v: object) -> str | None:
    # Read through `num` first, and never `str(v)`: an integer past the double
    # range is no number, and past 4300 digits its conversion to text raises.
    n = num(v)
    return present(v) if n is None else _plain_decimal(n)


def _additions(v: object) -> tuple[NormalizedAddition, ...]:
    return tuple(
        NormalizedAddition(
            kind="ice" if string(a.get("type")) == "ice" else "other",
            type=present(a.get("type")),
            amount=positive_measurement(a.get("amount")),
            temperature=measurement(a.get("temperature")),
            note=present(a.get("note")),
        )
        for a in obj_items(v)
    )


def _pour_delta(to_water: Measurement | None, last: Measurement | None) -> Measurement | None:
    if to_water is None:
        return None
    # With no prior cumulative, the first targeted step fills from an implicit 0.
    prev_magnitude = magnitude(last)
    prev: float | None
    if last is None:
        prev = 0
    elif prev_magnitude is None:
        prev = None
    else:
        prev = convert_water_value(prev_magnitude, last.unit, to_water.unit)
    if prev is None:
        return None
    current = magnitude(to_water)
    if current is None:
        return None
    delta = current - prev
    return Measurement(unit=to_water.unit, value=delta) if delta > 0 else None


def _steps(raw_steps: object) -> tuple[NormalizedStep, ...]:
    # The delta depends on the sequence of steps, so this is a stateful pass.
    last: Measurement | None = None
    out: list[NormalizedStep] = []
    for raw in obj_items(raw_steps):
        to_water = positive_measurement(raw.get("to_water"))
        label = present(raw.get("label"))
        instruction = present(raw.get("instruction"))
        out.append(
            NormalizedStep(
                kind=string(raw.get("kind")),
                at_s=num(raw.get("at_s")),
                to_water=to_water,
                pour_delta=_pour_delta(to_water, last),
                text=label if label is not None else instruction if instruction is not None else "",
            )
        )
        # A usable to_water always moves the baseline, even when its own delta
        # was None (a decrease, a zero fill, or an incomparable unit).
        if to_water is not None:
            last = to_water
    return tuple(out)


def _bean(v: dict[str, Any]) -> NormalizedBean:
    origin = v.get("origin")
    items = obj_items(origin.get("items")) if is_obj(origin) else []
    return NormalizedBean(
        id=string(v.get("id")),
        name=present(v.get("name")),
        roaster=_party(v.get("roaster")),
        url=string(v.get("url")),
        origin_items=tuple(
            NormalizedOriginItem(
                name=present(it.get("name")),
                country=string(it.get("country")),
                region=present(it.get("region")),
                producers=tuple(_parties(it.get("producers"))),
                altitude=measurement(it.get("altitude")),
                varietals=tuple(present_arr(it.get("varietals"))),
                process=tuple(str_arr(it.get("process"))),
                harvest_time=present(it.get("harvest_time")),
                percentage=num(it.get("percentage")),
            )
            for it in items
        ),
        process=tuple(str_arr(v.get("process"))),
        drying_method=present(v.get("drying_method")),
        varietals=tuple(present_arr(v.get("varietals"))),
        roast_level=string(v.get("roast_level")),
        roast_agtron=num(v.get("roast_agtron")),
        roast_date=calendar_day(v.get("roast_date")),
        roaster_notes=tuple(present_arr(v.get("roaster_notes"))),
        description=present(v.get("description")),
    )


def _is_espresso(
    basis: str | None,
    water: Measurement | None,
    explicit_ratio: float | None,
    yield_: Measurement | None,
) -> bool:
    return basis == "yield" or (
        basis is not None
        and basis != "water"
        and water is None
        and explicit_ratio is None
        and yield_ is not None
    )


def _recipe(v: dict[str, Any], beans: tuple[NormalizedBean, ...]) -> NormalizedRecipe:
    method = string(v.get("method"))
    coffee = positive_measurement(v.get("coffee"))
    stated_water = positive_measurement(v.get("water"))
    yield_ = positive_measurement(v.get("yield"))
    stated_ratio = num(v.get("ratio"))
    is_espresso = _is_espresso(string(v.get("basis")), stated_water, stated_ratio, yield_)
    # A yield-basis recipe carries neither `water` nor `ratio`. A document that
    # states one there breaks a producer rule, and the reader ignores it.
    water = None if is_espresso else stated_water
    explicit_ratio = None if is_espresso else stated_ratio
    dose_grams = _grams(coffee)
    dose = dose_grams if dose_grams is not None and dose_grams > 0 else None
    yield_grams = _grams(yield_)
    water_grams = _water_grams(water)
    # The measurements are authoritative and `ratio` is a convenience, so a
    # stated ratio stands only where `coffee` and `water` state none of their own.
    raw_ratio: float | None
    if is_espresso:
        raw_ratio = yield_grams / dose if yield_grams is not None and dose is not None else None
    else:
        measured = water_grams / dose if water_grams is not None and dose is not None else None
        raw_ratio = measured if measured is not None else explicit_ratio
    # A non-finite or non-positive ratio would render as "1 : Infinity".
    ratio = (
        raw_ratio if raw_ratio is not None and math.isfinite(raw_ratio) and raw_ratio > 0 else None
    )
    # A stated ratio that couples two windows is the author's number, even where
    # the midpoints give the same one.
    ratio_derived = (
        ratio is not None
        and ratio != explicit_ratio
        and (_is_window(coffee) or _is_window(yield_ if is_espresso else water))
    )
    # A recipe states its water or the ratio it follows from, so each fixes the
    # other. A windowed dose derives a windowed water, because a midpoint would
    # publish a number the author never wrote. The dose's unit carries, but only
    # a unit the ratio is defined against: one that converts to a mass.
    water_from_ratio = (
        _scale_magnitudes(coffee, ratio)
        if not is_espresso
        and water is None
        and ratio is not None
        and coffee is not None
        and dose_grams is not None
        else None
    )
    grind = v.get("grind")
    return NormalizedRecipe(
        id=string(v.get("id")),
        title=present(v.get("title")),
        method=method,
        is_espresso=is_espresso,
        brewer_label=gear_label(v.get("brewer")),
        coffee=coffee,
        water=water if water is not None else water_from_ratio,
        yield_=yield_,
        ratio=ratio,
        ratio_derived=ratio_derived,
        water_temp=measurement(v.get("water_temp")),
        grind=NormalizedGrind(
            grinder_label=gear_label(grind.get("grinder")),
            setting=_setting(grind.get("setting")),
            microns_approx=num(grind.get("microns_approx")),
            size=string(grind.get("size")),
        )
        if is_obj(grind)
        else None,
        pressure=positive_measurement(v.get("pressure")),
        preinfusion_s=num(v.get("preinfusion_s")),
        basket_label=gear_label(v.get("basket")),
        filter=_filter_of(v.get("filter")),
        steps=_steps(v.get("steps")),
        finish_s=num(v.get("finish_s")),
        finish_window_s=_finish_window_of(v.get("finish_window_s")),
        recommended=v.get("recommended") is True,
        bean=associated_member(beans, string(v.get("bean_ref")), lambda b: b.id),
        notes=present(v.get("notes")),
        additions=_additions(v.get("additions")),
        author=_party(v.get("author")),
        based_on=string(v.get("based_on")),
        description=present(v.get("description")),
        lang=string(v.get("lang")),
        date_published=calendar_day(v.get("date_published")),
    )


def _perceived_of(v: object) -> NormalizedPerceived | None:
    # Stating neither axis says nothing, so it is absent, not a row of Nones.
    if not is_obj(v):
        return None
    extraction = num(v.get("extraction"))
    strength = num(v.get("strength"))
    if extraction is None and strength is None:
        return None
    return NormalizedPerceived(extraction=extraction, strength=strength)


def _measured_of(v: object) -> NormalizedMeasured | None:
    if not is_obj(v):
        return None
    tds = num(v.get("tds"))
    yield_ = positive_measurement(v.get("yield"))
    if tds is None and yield_ is None:
        return None
    return NormalizedMeasured(tds=tds, yield_=yield_)


def _extraction_yield(
    measured: NormalizedMeasured | None, states_weighed: bool, recipe: NormalizedRecipe | None
) -> float | None:
    # (beverage mass * TDS %) / dose. Beverage mass is the tasting's own
    # `measured.yield`, and the recipe's target `yield` only where the document
    # states none: a target in place of a reading that cannot be used gives a
    # figure the cup did not have. Windows collapse to midpoints. Unrounded.
    tds = measured.tds if measured is not None else None
    if tds is None or tds <= 0 or recipe is None:
        return None
    dose = recipe.coffee
    dose_magnitude = magnitude(dose)
    if dose is None or dose_magnitude is None or dose_magnitude <= 0:
        return None
    weighed = measured.yield_ if measured is not None else None
    beverage = weighed if states_weighed else recipe.yield_
    beverage_magnitude = magnitude(beverage)
    if beverage is None or beverage_magnitude is None or beverage_magnitude <= 0:
        return None
    beverage_in_dose_unit = convert_mass_value(beverage_magnitude, beverage.unit, dose.unit)
    if beverage_in_dose_unit is None:
        return None
    # In floats, so an overflow is infinite (and dropped) rather than raised.
    ey = float(beverage_in_dose_unit) * tds / dose_magnitude
    return ey if math.isfinite(ey) and ey > 0 else None


def _tasting(
    v: dict[str, Any],
    recipes: tuple[NormalizedRecipe, ...],
    beans: tuple[NormalizedBean, ...],
) -> NormalizedTasting:
    # The two references resolve independently, and the tasting's own
    # `bean_ref` wins over its recipe's: brewing someone else's recipe with
    # your own bag is a case the format expresses, not a conflict.
    recipe_ref = string(v.get("recipe_ref"))
    recipe = None if recipe_ref is None else associated_member(recipes, recipe_ref, lambda r: r.id)
    stated = v.get("measured")
    measured = _measured_of(stated)
    states_weighed = is_obj(stated) and "yield" in stated
    return NormalizedTasting(
        id=string(v.get("id")),
        rating=num(v.get("rating")),
        perceived=_perceived_of(v.get("perceived")),
        descriptors=tuple(present_arr(v.get("descriptors"))),
        note=present(v.get("note")),
        lang=string(v.get("lang")),
        measured=measured,
        extraction_yield=_extraction_yield(measured, states_weighed, recipe),
        recipe=recipe,
        bean=associated_member(beans, string(v.get("bean_ref")), lambda b: b.id),
    )


def _generator_of(v: object) -> NormalizedGenerator | None:
    # A generator naming no software states nothing, so it is absent.
    if not is_obj(v):
        return None
    name = present(v.get("name"))
    if name is None:
        return None
    return NormalizedGenerator(
        name=name, version=present(v.get("version")), url=string(v.get("url"))
    )


def normalize(value: object) -> NormalizedDoc:
    """Project any JSON value onto a :class:`NormalizedDoc`. Total: it accepts
    anything and never raises."""
    if not is_obj(value):
        return NormalizedDoc(beans=(), recipes=(), tastings=(), generator=None)
    beans = tuple(_bean(b) for b in obj_items(value.get("beans")))
    recipes = tuple(_recipe(r, beans) for r in obj_items(value.get("recipes")))
    tastings = tuple(_tasting(t, recipes, beans) for t in obj_items(value.get("tastings")))
    return NormalizedDoc(
        beans=beans,
        recipes=recipes,
        tastings=tastings,
        generator=_generator_of(value.get("generator")),
    )
