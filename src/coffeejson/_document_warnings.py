"""What the specification has a validator warn of and no schema can state."""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

from ._readers import arr, is_obj, num, positive_measurement, string
from ._units import Measurement, convert_water_value
from .schema import Issue, leaf_of


def document_warnings(document: object) -> list[Issue]:
    """``method: "espresso"`` without ``basis: "yield"``, a step's ``to_water``
    below an earlier one, a ``finish_s`` outside its ``finish_window_s``, a
    window whose ``min`` is above its ``max``, an ``id`` that two elements of
    one collection share, a ``bean_ref`` or ``recipe_ref`` that matches no
    ``id``, and a localization whose ``steps`` are not as many as the recipe's.
    Each issue's keyword is ``"warning"``.

    The document stays valid, so ``validate`` does not report these. Never an
    import gate.
    """
    found: list[Issue] = []

    def warn(path: tuple[str | int, ...], message: str) -> None:
        found.append(Issue(keyword="warning", path=path, leaf=leaf_of(path), message=message))

    for index, recipe in enumerate(arr(document.get("recipes")) if is_obj(document) else ()):
        if not is_obj(recipe):
            continue
        at = ("recipes", index)
        basis = string(recipe.get("basis"))
        if recipe.get("method") == "espresso" and basis != "yield":
            read = (
                "a consumer reads a water-basis recipe, and its ratio as water to coffee"
                if basis in (None, "water")
                else f"a consumer does not know basis {json.dumps(basis, ensure_ascii=False)} "
                "and derives it from the quantities"
            )
            warn(
                (*at, "method"),
                f'"espresso" without basis "yield": {read}; set "basis" to "yield", '
                'give the drink\'s mass as "yield", and remove any "water" and "ratio"',
            )
        outside = _outside_window(num(recipe.get("finish_s")), recipe.get("finish_window_s"))
        if outside is not None:
            warn((*at, "finish_s"), outside)
        for step, message in _falling_targets(recipe.get("steps")):
            warn((*at, "steps", step, "to_water"), message)
        step_count = len(arr(recipe.get("steps")))
        localizations = recipe.get("localizations")
        for tag, wording in localizations.items() if is_obj(localizations) else ():
            worded = len(arr(wording.get("steps"))) if is_obj(wording) else 0
            # An empty list words no step, so a reader has nothing to drop.
            if worded > 0 and worded != step_count:
                warn(
                    (*at, "localizations", tag, "steps"),
                    f"{worded} for a recipe of {step_count} steps; "
                    "step wording is matched by position, so a reader ignores all of it",
                )
    for path, window in _windows(document):
        low, high = num(window.get("min")), num(window.get("max"))
        if low is not None and high is not None and low > high:
            warn(path, f"min {_shown(low)} is above max {_shown(high)}, so the window is empty")
    if is_obj(document):
        for path, message in _links(document):
            warn(path, message)
    return found


_COLLECTIONS = ("beans", "recipes", "tastings")
# The collection each reference names an `id` in.
_REFERENCES = (
    ("recipes", "bean_ref", "beans"),
    ("tastings", "recipe_ref", "recipes"),
    ("tastings", "bean_ref", "beans"),
)


def _links(document: dict[str, Any]) -> Iterator[tuple[tuple[str | int, ...], str]]:
    # An id is unique in its collection, and a reader leaves a reference to a
    # shared or a missing one unresolved. A reference to a shared id is not
    # reported again: the ids are the fault.
    ids: dict[str, dict[str, list[int]]] = {}
    for collection in _COLLECTIONS:
        places: dict[str, list[int]] = {}
        for index, element in enumerate(arr(document.get(collection))):
            shared = string(element.get("id")) if is_obj(element) else None
            if shared is not None:
                places.setdefault(shared, []).append(index)
        ids[collection] = places
        for shared, at in places.items():
            for index in at if len(at) > 1 else ():
                yield (
                    (collection, index, "id"),
                    f"{json.dumps(shared, ensure_ascii=False)} is on {len(at)} {collection}; "
                    "an id is unique in its collection, and a reader leaves every "
                    "reference to a shared one unresolved",
                )
    for collection, key, target in _REFERENCES:
        for index, element in enumerate(arr(document.get(collection))):
            ref = string(element.get(key)) if is_obj(element) else None
            if ref is not None and ref not in ids[target]:
                yield (
                    (collection, index, key),
                    f"{json.dumps(ref, ensure_ascii=False)} matches no id in {target}, "
                    "so a reader leaves this unlinked",
                )


def _shown(n: float) -> str:
    # Not `:g`, which writes the 1209600 seconds of two weeks as 1.2096e+06.
    return str(int(n)) if float(n).is_integer() else str(n)


def _outside_window(finish: float | None, window: object) -> str | None:
    if finish is None or not is_obj(window):
        return None
    low, high = num(window.get("min")), num(window.get("max"))
    if low is not None and high is not None:
        stated = f"{_shown(low)} to {_shown(high)}"
        outside = low <= high and not low <= finish <= high
    elif low is not None:
        stated, outside = f"at least {_shown(low)}", finish < low
    elif high is not None:
        stated, outside = f"at most {_shown(high)}", finish > high
    else:
        return None
    return (
        f"{_shown(finish)} lies outside finish_window_s, {stated}; "
        "one of the two was probably edited without the other"
        if outside
        else None
    )


_RECIPE_WINDOWS = ("coffee", "water", "yield", "water_temp", "pressure", "finish_window_s")


def _windows(document: object) -> Iterator[tuple[tuple[str | int, ...], dict[str, object]]]:
    # Every member the format lets take a `min` and a `max`. Named and not
    # searched for, because the same two keys under `ext` are a vendor's own.
    def at(
        owner: object, path: tuple[str | int, ...], keys: tuple[str, ...]
    ) -> Iterator[tuple[tuple[str | int, ...], dict[str, object]]]:
        for key in keys if is_obj(owner) else ():
            window = owner.get(key) if is_obj(owner) else None
            if is_obj(window):
                yield (*path, key), window

    def members(owner: object, key: str) -> list[object]:
        return arr(owner.get(key)) if is_obj(owner) else []

    for i, recipe in enumerate(members(document, "recipes")):
        path = ("recipes", i)
        yield from at(recipe, path, _RECIPE_WINDOWS)
        for j, addition in enumerate(members(recipe, "additions")):
            yield from at(addition, (*path, "additions", j), ("amount", "temperature"))
        for j, step in enumerate(members(recipe, "steps")):
            yield from at(step, (*path, "steps", j), ("to_water",))
    for i, bean in enumerate(members(document, "beans")):
        yield from at(bean, ("beans", i), ("rest_days",))
        origin = bean.get("origin") if is_obj(bean) else None
        for j, item in enumerate(members(origin, "items")):
            yield from at(item, ("beans", i, "origin", "items", j), ("altitude",))
    for i, tasting in enumerate(members(document, "tastings")):
        measured = tasting.get("measured") if is_obj(tasting) else None
        yield from at(measured, ("tastings", i, "measured"), ("yield",))


def _falling_targets(steps: object) -> list[tuple[int, str]]:
    # Mass and volume on one scale: for brew water the format counts 1 mL as 1 g.
    found: list[tuple[int, str]] = []
    highest: tuple[float, str] | None = None
    for index, step in enumerate(arr(steps)):
        target = positive_measurement(step.get("to_water")) if is_obj(step) else None
        bounds = None if target is None else _bounds_in_grams(target)
        if target is None or bounds is None:
            continue
        low, high = bounds
        unit = "milliliter" if target.unit == "milliliter" else "gram"
        if highest is not None and high < highest[0] - 1e-6:
            found.append(
                (
                    index,
                    f"{_shown(round(high, 1))} {unit} is lower than an earlier target, "
                    f"{highest[1]}; a target counts all the water so far, "
                    "so add up a source's per-pour amounts",
                )
            )
        if highest is None or low > highest[0]:
            highest = (low, f"{_shown(round(low, 1))} {unit}")
    return found


def _bounds_in_grams(m: Measurement) -> tuple[float, float] | None:
    low = m.value if m.value is not None else m.min
    high = m.value if m.value is not None else m.max
    if low is None or high is None:
        return None
    low, high = convert_water_value(low, m.unit, "gram"), convert_water_value(high, m.unit, "gram")
    return None if low is None or high is None else (low, high)
