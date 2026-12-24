"""Line 10 of README § Conformance: ``normalize`` derives what the reference
implementation derives."""

from __future__ import annotations

import decimal
from typing import Any

import pytest
from conftest import CORPUS, SPEC_DIR, VALID_FIXTURES, load_json

from coffeejson import (
    GEAR_LABELS,
    Measurement,
    NormalizedAddition,
    NormalizedFilter,
    NormalizedFinishWindow,
    NormalizedMeasured,
    NormalizedOriginItem,
    NormalizedRecipe,
    NormalizedStep,
    convert_measurement,
    gear_label,
    gear_labels_for,
    normalize,
)
from coffeejson._units import GRAMS_PER_OUNCE, convert_mass_value, convert_water_value

REGISTRY = load_json(SPEC_DIR / "registries" / "gear.json")["gear"]
REGISTRY_LABELS = {e["id"]: e["label"] for e in REGISTRY}


def g(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "gram"}


def ml(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "milliliter"}


def recipe(**members: Any) -> NormalizedRecipe:
    return normalize({"coffeejson": "1.1", "recipes": [{"title": "x", **members}]}).recipes[0]


# -- is_espresso --------------------------------------------------------------


def test_is_espresso_from_basis() -> None:
    # A stated basis decides, whatever the quantities and the method say.
    assert recipe(basis="yield", coffee=g(18), water=g(250)).is_espresso is True
    assert (
        recipe(basis="water", coffee=g(18), **{"yield": g(36)}, method="espresso").is_espresso
        is False
    )


def test_an_unrecognized_basis_is_derived_from_the_quantities_present() -> None:
    assert recipe(basis="cup", coffee=g(18), **{"yield": g(36)}).is_espresso is True
    assert recipe(basis="cup", coffee=g(15), water=g(250), **{"yield": g(220)}).is_espresso is False
    assert recipe(basis="cup", coffee=g(20), ratio=15).is_espresso is False
    assert recipe(basis="cup", coffee=g(20), ratio=15, **{"yield": g(36)}).is_espresso is False


def test_an_unrecognized_basis_with_no_quantity_ignores_the_method() -> None:
    assert recipe(basis="cup", method="espresso", coffee=g(18)).is_espresso is False


def test_an_absent_basis_is_water() -> None:
    r = recipe(coffee=g(18), **{"yield": g(36)})
    assert r.is_espresso is False
    assert r.ratio is None
    assert recipe(coffee=g(15), water=g(250), **{"yield": g(220)}).is_espresso is False
    assert recipe(coffee=g(20), ratio=15).is_espresso is False


def test_the_method_is_descriptive_and_never_decides_the_basis() -> None:
    assert recipe(method="espresso", coffee=g(18)).is_espresso is False
    assert recipe(method="espresso", coffee=g(18), **{"yield": g(36)}).is_espresso is False
    assert recipe(method="pour_over", coffee=g(18)).is_espresso is False


# -- ratio ----------------------------------------------------------------------


def test_ratio_from_measurements_beats_a_stated_ratio() -> None:
    assert recipe(coffee=g(15), water=g(250), ratio=99).ratio == pytest.approx(250 / 15)
    assert recipe(basis="yield", coffee=g(18), **{"yield": g(36)}).ratio == 2


def test_ratio_converts_both_operands_to_grams() -> None:
    r = recipe(coffee={"value": 1, "unit": "ounce"}, water=g(15 * GRAMS_PER_OUNCE))
    assert r.ratio == pytest.approx(15)


def test_brew_water_by_volume_counts_1_ml_as_1_g_and_keeps_its_unit() -> None:
    r = recipe(coffee=g(15), water=ml(225))
    assert r.ratio == 15
    assert r.ratio_derived is False
    assert r.water == Measurement(unit="milliliter", value=225)
    ounces = recipe(coffee={"value": 0.5, "unit": "ounce"}, water=ml(225))
    assert ounces.ratio == pytest.approx(225 / (0.5 * GRAMS_PER_OUNCE))


def test_a_ratio_stated_beside_water_by_volume_is_read_as_one_beside_a_mass() -> None:
    assert recipe(coffee=g(15), water=ml(225), ratio=15).ratio == 15
    # The measurements are authoritative, by volume as by mass.
    assert recipe(coffee=g(15), water=ml(225), ratio=16).ratio == 15
    assert recipe(water=ml(225), ratio=16).ratio == 16
    coupled = recipe(
        coffee={"min": 25, "max": 45, "unit": "gram"},
        water={"min": 375, "max": 675, "unit": "milliliter"},
        ratio=15,
    )
    assert coupled.ratio == 15
    assert coupled.ratio_derived is False


def test_a_window_of_water_by_volume_reduces_as_a_window_of_mass_does() -> None:
    r = recipe(coffee=g(15), water={"min": 200, "max": 250, "unit": "milliliter"})
    assert r.ratio == 15
    assert r.ratio_derived is True
    assert r.water == Measurement(unit="milliliter", min=200, max=250)


def test_the_conversion_is_for_brew_water_alone() -> None:
    assert recipe(coffee=ml(15), water=g(225)).ratio is None
    assert recipe(coffee=ml(15), water=ml(225)).ratio is None
    assert recipe(basis="yield", coffee=g(18), **{"yield": ml(36)}).ratio is None
    doc = tasting_doc({"coffee": g(18)}, {"measured": {"tds": 9, "yield": ml(36)}})
    assert normalize(doc).tastings[0].extraction_yield is None
    assert convert_water_value(225, "milliliter", "gram") == 225
    assert convert_water_value(225, "gram", "milliliter") == 225
    assert convert_water_value(8, "ounce", "milliliter") == pytest.approx(8 * GRAMS_PER_OUNCE)
    assert convert_water_value(225, "milliliter", "celsius") is None
    assert convert_mass_value(225, "milliliter", "gram") is None


def test_a_yield_basis_recipe_has_no_water_stated_or_not() -> None:
    r = recipe(basis="yield", coffee=g(15), water=g(50), ratio=3, **{"yield": g(36)})
    assert r.water is None
    assert r.ratio == 2.4


def test_a_ratio_taken_from_a_window_s_midpoint_says_it_is_derived() -> None:
    window = {"min": 240, "max": 260, "unit": "gram"}
    assert recipe(coffee=g(15), water=window).ratio_derived is True
    assert recipe(coffee=g(15), water=g(250)).ratio_derived is False
    assert recipe(basis="yield", coffee=g(18), **{"yield": window}).ratio_derived is True
    # The author's number, even where the midpoints give the same one.
    coupled = {"min": 25, "max": 45, "unit": "gram"}
    water = {"min": 375, "max": 675, "unit": "gram"}
    assert recipe(coffee=coupled, water=water, ratio=15).ratio_derived is False


def test_an_addition_keeps_what_the_document_states() -> None:
    milk = {
        "type": "milk",
        "amount": g(60),
        "temperature": {"value": 65, "unit": "celsius"},
        "note": "steamed",
    }
    ice, other, hollow = recipe(additions=[{"type": "ice"}, milk, {}]).additions
    assert (ice.kind, ice.type, ice.amount) == ("ice", "ice", None)
    assert other.kind == "other"
    assert other.type == "milk"
    assert other.amount == Measurement(unit="gram", value=60)
    assert other.temperature == Measurement(unit="celsius", value=65)
    assert other.note == "steamed"
    assert (hollow.kind, hollow.type, hollow.note) == ("other", None, None)


def test_a_measurement_in_a_unit_outside_the_units_vocabulary_reads_as_absent() -> None:
    r = recipe(
        coffee=g(15),
        water={"value": 250, "unit": "g"},
        steps=[{"at_s": 0, "to_water": {"value": 250, "unit": "g"}}],
    )
    assert r.coffee == Measurement(unit="gram", value=15)
    assert r.water is None
    assert r.steps[0].to_water is None
    assert r.ratio is None


def test_non_positive_ratio_is_dropped() -> None:
    assert recipe(coffee=g(15), ratio=0).ratio is None
    assert recipe(coffee=g(15), ratio=-3).ratio is None


# -- water from ratio -----------------------------------------------------------


def test_water_derived_from_ratio() -> None:
    assert recipe(coffee=g(20), ratio=15).water == Measurement(unit="gram", value=300)
    assert recipe(coffee={"value": 1, "unit": "ounce"}, ratio=16).water == Measurement(
        unit="ounce", value=16
    )


def test_derived_water_rounds_half_up_like_math_round() -> None:
    # 0.25 rounds to 0.3, as ECMAScript's Math.round rounds; Python's round() says 0.2.
    assert recipe(coffee=g(0.25), ratio=1).water == Measurement(unit="gram", value=0.3)
    assert recipe(coffee=g(15.55), ratio=10).water == Measurement(unit="gram", value=155.5)


def test_windowed_dose_gives_windowed_water() -> None:
    r = recipe(coffee={"min": 18, "max": 20, "unit": "gram"}, ratio=15)
    assert r.water == Measurement(unit="gram", min=270, max=300)


def test_no_water_derived_for_an_espresso_or_a_dose_that_is_not_a_mass() -> None:
    assert recipe(basis="yield", coffee=g(18), ratio=2, **{"yield": g(36)}).water is None
    assert recipe(coffee={"value": 15, "unit": "milliliter"}, ratio=15).water is None
    assert recipe(coffee={"value": 15, "unit": "spoon"}, ratio=15).water is None


# -- pour_delta -------------------------------------------------------------------


def test_pour_delta_across_non_pour_steps_and_unit_changes() -> None:
    steps = [
        {"kind": "bloom", "to_water": g(50), "label": "Bloom", "instruction": "ignored"},
        {"kind": "wait", "at_s": 45},
        {"to_water": g(150), "instruction": "Pour to 150"},
        {"kind": "stir", "label": ""},
        {"to_water": {"value": 8, "unit": "ounce"}},
        {"to_water": {"value": 7, "unit": "ounce"}},
        {"to_water": {"value": 9, "unit": "ounce"}},
        {"to_water": {"value": 300, "unit": "milliliter"}},
        {"to_water": {"value": 350, "unit": "milliliter"}},
        "not a step",
    ]
    r = recipe(coffee=g(20), water=g(300), steps=steps)
    deltas = [s.pour_delta for s in r.steps]
    assert deltas[0] == Measurement(unit="gram", value=50)  # the first fills from 0
    assert deltas[1] is None  # a step with no target
    assert deltas[2] == Measurement(unit="gram", value=100)  # the wait did not break the chain
    assert deltas[3] is None
    assert deltas[4] is not None and deltas[4].unit == "ounce"
    assert deltas[4].value == pytest.approx(8 - 150 / GRAMS_PER_OUNCE)  # unrounded
    assert deltas[5] is None  # a decrease is no pour...
    assert deltas[6] == Measurement(unit="ounce", value=2)  # ...but it moved the baseline
    assert deltas[7] is not None and deltas[7].unit == "milliliter"
    assert deltas[7].value == pytest.approx(300 - 9 * GRAMS_PER_OUNCE)  # 1 mL counts as 1 g
    assert deltas[8] == Measurement(unit="milliliter", value=50)
    assert len(r.steps) == 9
    assert [s.text for s in r.steps[:4]] == ["Bloom", "", "Pour to 150", ""]
    assert r.steps[1].kind == "wait" and r.steps[1].at_s == 45 and r.steps[2].kind is None


def test_targets_by_mass_and_by_volume_count_on_one_scale() -> None:
    r = recipe(
        coffee=g(15),
        water=ml(225),
        ratio=15,
        steps=[
            {"kind": "bloom", "at_s": 0, "to_water": g(45)},
            {"at_s": 45, "to_water": ml(225)},
            {"at_s": 90, "to_water": g(300)},
        ],
    )
    assert [s.pour_delta for s in r.steps] == [
        Measurement(unit="gram", value=45),
        Measurement(unit="milliliter", value=180),
        Measurement(unit="gram", value=75),
    ]
    assert r.steps[1].to_water == Measurement(unit="milliliter", value=225)


def test_a_target_in_a_unit_that_is_no_quantity_of_water_still_moves_the_baseline() -> None:
    celsius = [{"value": n, "unit": "celsius"} for n in (200, 300)]
    r = recipe(steps=[{"to_water": g(60)}, {"to_water": celsius[0]}, {"to_water": celsius[1]}])
    assert [s.pour_delta for s in r.steps] == [
        Measurement(unit="gram", value=60),
        None,
        Measurement(unit="celsius", value=100),
    ]


# -- a mass, brew water or a pressure at or below 0 -------------------------------


def test_a_target_of_0_keeps_its_step_in_place_and_takes_no_pour() -> None:
    bloom, pour = recipe(
        coffee=g(15),
        water=g(250),
        steps=[
            {"kind": "bloom", "at_s": 0, "to_water": g(0), "instruction": "wet the bed"},
            {"at_s": 45, "to_water": g(250)},
        ],
    ).steps
    assert bloom == NormalizedStep(
        kind="bloom", at_s=0, to_water=None, pour_delta=None, text="wet the bed"
    )
    assert pour.pour_delta == Measurement(unit="gram", value=250)


def test_a_0_after_a_pour_does_not_move_the_baseline_the_next_pour_counts_from() -> None:
    steps = recipe(
        coffee=g(15),
        water=g(250),
        steps=[
            {"kind": "bloom", "at_s": 0, "to_water": g(50)},
            {"at_s": 30, "to_water": g(0)},
            {"at_s": 60, "to_water": g(250)},
        ],
    ).steps
    assert [s.pour_delta for s in steps] == [
        Measurement(unit="gram", value=50),
        None,
        Measurement(unit="gram", value=200),
    ]


def test_a_target_below_0_and_a_window_with_one_bound_at_0_are_absent_whole() -> None:
    steps = recipe(
        steps=[
            {"to_water": g(-10)},
            {"to_water": {"min": 0, "max": 50, "unit": "gram"}},
            {"to_water": {"min": 40, "max": 0, "unit": "milliliter"}},
        ]
    ).steps
    assert [s.to_water for s in steps] == [None, None, None]


def test_a_dose_the_water_a_yield_and_a_pressure_at_or_below_0_read_as_absent() -> None:
    r = recipe(
        coffee=g(0),
        water=g(-250),
        pressure={"value": 0, "unit": "bar"},
        **{"yield": {"min": 0, "max": 40, "unit": "gram"}},
    )
    assert (r.coffee, r.water, r.yield_, r.pressure, r.ratio) == (None, None, None, None, None)


def test_water_of_0_beside_a_stated_ratio_leaves_the_ratio_to_give_the_water() -> None:
    r = recipe(coffee=g(15), water=g(0), ratio=16)
    assert r.ratio == 16
    assert r.water == Measurement(unit="gram", value=240)


def test_an_unrecognized_basis_is_derived_from_the_quantities_a_reader_takes() -> None:
    assert recipe(basis="cup", coffee=g(18), water=g(0), **{"yield": g(36)}).is_espresso is True
    assert recipe(basis="cup", coffee=g(18), **{"yield": g(0)}).is_espresso is False


def test_an_addition_s_amount_and_the_cup_a_tasting_weighed_at_0_read_as_absent() -> None:
    ice = {"type": "ice", "amount": g(0), "temperature": {"value": 0, "unit": "celsius"}}
    n = normalize(
        {
            "coffeejson": "1.0",
            "recipes": [{"title": "x", "coffee": g(15), "water": g(250), "additions": [ice]}],
            "tastings": [{"measured": {"tds": 1.35, "yield": g(0)}}],
        }
    )
    assert n.recipes[0].additions == (
        NormalizedAddition(
            kind="ice",
            type="ice",
            amount=None,
            temperature=Measurement(unit="celsius", value=0),
            note=None,
        ),
    )
    assert n.tastings[0].measured == NormalizedMeasured(tds=1.35, yield_=None)


def test_a_temperature_and_an_altitude_at_or_below_0_are_read_as_written() -> None:
    n = normalize(
        {
            "coffeejson": "1.0",
            "beans": [
                {
                    "name": "Sea level",
                    "origin": {
                        "items": [
                            {"altitude": {"value": 0, "unit": "meter"}},
                            {"altitude": {"min": -5, "max": 10, "unit": "meter"}},
                        ]
                    },
                }
            ],
            "recipes": [
                {
                    "title": "Cold drip",
                    "coffee": g(40),
                    "water": g(500),
                    "water_temp": {"value": -2, "unit": "celsius"},
                }
            ],
        }
    )
    assert n.recipes[0].water_temp == Measurement(unit="celsius", value=-2)
    assert [item.altitude for item in n.beans[0].origin_items] == [
        Measurement(unit="meter", value=0),
        Measurement(unit="meter", min=-5, max=10),
    ]


# -- a value beside a window -----------------------------------------------------


def test_the_bounds_beside_a_value_are_not_read() -> None:
    r = recipe(
        coffee={"value": 15, "min": 14, "max": 16, "unit": "gram"},
        water=g(250),
        water_temp={"value": 93, "min": 92, "unit": "celsius"},
    )
    assert r.coffee == Measurement(unit="gram", value=15)
    assert r.water_temp == Measurement(unit="celsius", value=93)


def test_a_bound_at_or_below_0_beside_a_value_leaves_the_value_standing() -> None:
    r = recipe(
        coffee={"value": 15, "min": 0, "unit": "gram"},
        water=g(250),
        pressure={"value": 9, "min": -1, "max": 10, "unit": "bar"},
        steps=[{"at_s": 0, "to_water": {"value": 250, "min": 0, "max": 300, "unit": "gram"}}],
    )
    assert r.coffee == Measurement(unit="gram", value=15)
    assert r.pressure == Measurement(unit="bar", value=9)
    assert r.steps[0].to_water == Measurement(unit="gram", value=250)
    assert r.steps[0].pour_delta == Measurement(unit="gram", value=250)


def test_a_value_of_the_wrong_type_is_ignored_first_so_the_window_beside_it_stands() -> None:
    r = recipe(coffee={"value": "15", "min": 14, "max": 16, "unit": "gram"}, water=g(250))
    assert r.coffee == Measurement(unit="gram", min=14, max=16)


def test_a_value_at_0_beside_a_window_above_it_is_absent_whole() -> None:
    assert recipe(coffee={"value": 0, "min": 14, "max": 16, "unit": "gram"}).coffee is None


# -- a number in a grind's setting ------------------------------------------------


def setting(value: object) -> str | None:
    grind = recipe(grind={"setting": value}).grind
    assert grind is not None
    return grind.setting


@pytest.mark.parametrize(
    ("number", "text"),
    [
        (22, "22"),
        (22.0, "22"),
        (6.5, "6.5"),
        (100.0, "100"),
        (0.1, "0.1"),
        (-3.5, "-3.5"),
        (0, "0"),
        (-0.0, "0"),
        (1e16, "10000000000000000"),
        (10**16, "10000000000000000"),
        (1e21, "1000000000000000000000"),
        (-1.5e21, "-1500000000000000000000"),
        (1e-7, "0.0000001"),
        (1.25e-7, "0.000000125"),
        (2**53 + 1, "9007199254740992"),
        (12345678901234567890, "12345678901234567000"),
    ],
)
def test_a_number_in_a_setting_reads_as_its_shortest_plain_decimal(
    number: float, text: str
) -> None:
    assert setting(number) == text
    assert float(text) == float(number)


def test_a_setting_of_text_stays_as_written_and_no_other_type_is_a_setting() -> None:
    assert setting("22 clicks") == "22 clicks"
    assert setting("22.0") == "22.0"
    for other in (True, None, [22], {"clicks": 22}, float("inf"), float("nan")):
        assert setting(other) is None


def test_a_setting_s_text_does_not_depend_on_the_caller_s_decimal_context() -> None:
    with decimal.localcontext() as context:
        context.prec = 3
        assert setting(12345.678) == "12345.678"
        assert setting(1e21) == "1000000000000000000000"


def test_a_setting_past_the_double_range_is_no_number_and_never_raises() -> None:
    # `str()` of an integer past 4300 digits raises, so the number is read first.
    for huge in (10**400, -(10**400), 10**5000):
        assert setting(huge) is None


# -- a member of the wrong type on an origin item -----------------------------------


def origin_item(**members: Any) -> NormalizedOriginItem:
    bean = {"name": "Guji", "origin": {"items": [{"country": "ET", **members}]}}
    return normalize({"coffeejson": "1.0", "beans": [bean]}).beans[0].origin_items[0]


def test_a_string_in_producers_and_a_number_in_altitude_read_as_absent() -> None:
    item = origin_item(producers="Tesfaye Bekele", altitude=1950, region="Guji")
    assert item.producers == ()
    assert item.altitude is None
    assert (item.country, item.region) == ("ET", "Guji")


# -- text that is empty or blank ---------------------------------------------------


BLANKS = ["", " ", "\n", "\t\u00a0\u3000\ufeff"]


def blank_id(blank: str) -> str:
    return blank.encode("unicode_escape").decode() or "empty"


@pytest.mark.parametrize("blank", BLANKS, ids=blank_id)
def test_human_text_that_is_empty_or_blank_reads_as_absent(blank: str) -> None:
    party = {"name": "Ana", "role": blank}
    doc = {
        "coffeejson": "1.3",
        "beans": [
            {
                "name": blank,
                "drying_method": blank,
                "description": blank,
                "varietals": [blank, "Gesha"],
                "roaster_notes": [blank, "Bergamot"],
                "origin": {
                    "items": [
                        {
                            "name": blank,
                            "region": blank,
                            "harvest_time": blank,
                            "varietals": [blank],
                            "producers": [party],
                        }
                    ]
                },
            }
        ],
        "recipes": [
            {
                "id": "r",
                "coffee": g(15),
                "notes": blank,
                "description": blank,
                "author": party,
                "grind": {"setting": blank},
                "filter": {"material": "paper", "label": blank},
                "additions": [{"type": blank, "note": blank}],
                "steps": [{"label": blank, "instruction": "Pour"}, {"instruction": blank}],
            }
        ],
        "tastings": [{"note": blank, "descriptors": [blank, "plum"]}],
        "generator": {"name": "Bench", "version": blank},
    }
    n = normalize(doc)
    bean, r, tasting = n.beans[0], n.recipes[0], n.tastings[0]
    item = bean.origin_items[0]
    assert (bean.name, bean.drying_method, bean.description) == (None, None, None)
    assert (bean.varietals, bean.roaster_notes) == (("Gesha",), ("Bergamot",))
    assert (item.name, item.region, item.harvest_time, item.varietals) == (None, None, None, ())
    assert item.producers[0].role is None
    assert (r.notes, r.description) == (None, None)
    assert r.author is not None and r.author.role is None
    assert r.grind is not None and r.grind.setting is None
    assert r.filter == NormalizedFilter(material="paper", label=None)
    assert (r.additions[0].type, r.additions[0].note) == (None, None)
    assert [step.text for step in r.steps] == ["Pour", ""]
    assert (tasting.note, tasting.descriptors) == (None, ("plum",))
    assert n.generator is not None and n.generator.version is None


@pytest.mark.parametrize("blank", BLANKS, ids=blank_id)
def test_a_generator_of_a_blank_name_is_absent(blank: str) -> None:
    assert normalize({"generator": {"name": blank, "version": "1"}}).generator is None


@pytest.mark.parametrize("blank", BLANKS, ids=blank_id)
def test_a_blank_gear_name_falls_back_to_the_next_one(blank: str) -> None:
    custom = {"id": "custom", "brand": blank, "model": "Mill", "variant": blank}
    assert gear_label(custom) == "Mill"
    assert gear_label({"id": "custom", "label": "One", "variant": blank}) == "One"
    assert gear_label({"id": "custom", "brand": blank, "model": blank}) == ""


def test_text_with_a_character_that_is_not_whitespace_keeps_its_spaces() -> None:
    r = recipe(notes=" Stir ", steps=[{"label": " Bloom ", "instruction": "Pour"}])
    assert (r.notes, r.steps[0].text) == (" Stir ", " Bloom ")
    assert gear_label({"id": "custom", "label": " One "}) == " One "


# -- a title that is empty or blank -----------------------------------------------


def title(**members: Any) -> str | None:
    doc = {"coffeejson": "1.0", "recipes": [{"coffee": g(15), **members}]}
    return normalize(doc).recipes[0].title


@pytest.mark.parametrize(
    "blank",
    ["", " ", "\n", "\t\u00a0\u3000\ufeff"],
    ids=lambda t: t.encode("unicode_escape").decode() or "empty",
)
def test_a_title_that_is_empty_or_blank_reads_as_none(blank: str) -> None:
    assert title(title=blank) is None


def test_a_title_of_another_type_and_no_title_read_the_same_way() -> None:
    for other in (5, None, ["Sunday V60"]):
        assert title(title=other) is None
    assert title() is None


def test_a_title_with_text_keeps_the_space_around_it() -> None:
    assert title(title=" Sunday V60 ") == " Sunday V60 "


def test_a_title_is_blank_by_the_schema_s_whitespace_and_not_by_python_s() -> None:
    # `str.strip()` and `str.isspace()` count U+001C and U+0085 as space; `\S` does not.
    for text in ("\u001c", "\u0085", "\u200b"):
        assert title(title=text) == text


# -- extraction yield -------------------------------------------------------------


def tasting_doc(recipe_members: dict[str, Any], tasting: dict[str, Any]) -> dict[str, Any]:
    return {
        "coffeejson": "1.1",
        "recipes": [{"id": "r", "title": "x", **recipe_members}],
        "tastings": [{"recipe_ref": "r", **tasting}],
    }


def test_extraction_yield_from_measured_yield() -> None:
    doc = tasting_doc(
        {"coffee": g(15), "water": g(250), "yield": g(230)},
        {"measured": {"tds": 1.4, "yield": g(200)}},
    )
    assert normalize(doc).tastings[0].extraction_yield == pytest.approx(200 * 1.4 / 15)


def test_extraction_yield_from_recipe_yield() -> None:
    doc = tasting_doc({"basis": "yield", "coffee": g(18), "yield": g(36)}, {"measured": {"tds": 9}})
    assert normalize(doc).tastings[0].extraction_yield == pytest.approx(18.0)


def test_extraction_yield_converts_the_beverage_to_the_dose_unit() -> None:
    doc = tasting_doc(
        {"coffee": g(15), "water": g(250)},
        {"measured": {"tds": 1.5, "yield": {"value": 7, "unit": "ounce"}}},
    )
    expected = 7 * GRAMS_PER_OUNCE * 1.5 / 15
    assert normalize(doc).tastings[0].extraction_yield == pytest.approx(expected)


def test_extraction_yield_needs_all_three_inputs() -> None:
    no_beverage = tasting_doc({"coffee": g(15), "water": g(250)}, {"measured": {"tds": 1.4}})
    assert normalize(no_beverage).tastings[0].extraction_yield is None
    no_recipe = tasting_doc({"coffee": g(15), "yield": g(36)}, {"measured": {"tds": 9}})
    del no_recipe["tastings"][0]["recipe_ref"]
    assert normalize(no_recipe).tastings[0].extraction_yield is None
    zero_tds = tasting_doc({"coffee": g(15), "yield": g(36)}, {"measured": {"tds": 0}})
    assert normalize(zero_tds).tastings[0].extraction_yield is None


@pytest.mark.parametrize(
    "weighed",
    [g(0), {"value": 36, "unit": "g"}, ml(36), "40 g", None, {}],
    ids=["zero", "unknown-unit", "volume", "text", "null", "hollow"],
)
def test_a_weighed_yield_that_cannot_be_used_gives_no_extraction_yield(weighed: object) -> None:
    doc = tasting_doc(
        {"basis": "yield", "coffee": g(18), "yield": g(36)},
        {"measured": {"tds": 9, "yield": weighed}},
    )
    assert normalize(doc).tastings[0].extraction_yield is None


@pytest.mark.parametrize("measured", [{"tds": 9}, {"tds": 9, "yeild": g(30)}])
def test_the_recipe_s_yield_stands_in_where_measured_has_no_yield(
    measured: dict[str, Any],
) -> None:
    doc = tasting_doc({"basis": "yield", "coffee": g(18), "yield": g(36)}, {"measured": measured})
    assert normalize(doc).tastings[0].extraction_yield == pytest.approx(18.0)


# -- association ------------------------------------------------------------------


def test_bean_ref_resolving_and_failing() -> None:
    doc = {
        "coffeejson": "1.1",
        "beans": [{"id": "a", "name": "A"}, {"id": "b", "name": "B"}, {"id": "d"}, {"id": "d"}],
        "recipes": [
            {"title": "1", "bean_ref": "b"},
            {"title": "2", "bean_ref": "zzz"},
            {"title": "3", "bean_ref": "B"},
            {"title": "4", "bean_ref": "d"},
            {"title": "5"},
        ],
    }
    beans = [r.bean for r in normalize(doc).recipes]
    assert beans[0] is not None and beans[0].name == "B"
    assert beans[1:] == [None, None, None, None]  # unresolved, case-sensitive, duplicate, unlinked


def test_unresolved_reference_never_falls_back_to_co_location() -> None:
    doc = {
        "coffeejson": "1.1",
        "beans": [{"id": "a"}],
        "recipes": [{"title": "x", "bean_ref": "b"}],
    }
    assert normalize(doc).recipes[0].bean is None


def test_co_location_on_a_single_bean() -> None:
    doc = {
        "coffeejson": "1.1",
        "beans": [{"name": "Nano Challa"}],
        "recipes": [{"title": "V60"}, {"title": "AeroPress"}],
        "tastings": [{"rating": 4}],
    }
    n = normalize(doc)
    assert all(r.bean is n.beans[0] for r in n.recipes)
    assert n.tastings[0].bean is n.beans[0]
    assert n.tastings[0].recipe is None  # co-location links a coffee, never a recipe
    doc["beans"].append({"name": "Las Brisas"})
    assert all(r.bean is None for r in normalize(doc).recipes)


def test_a_tasting_s_own_bean_ref_wins_over_its_recipe_s() -> None:
    doc = load_json(SPEC_DIR / "fixtures" / "valid" / "tasting-bean-substitution.json")
    n = normalize(doc)
    tasting = n.tastings[0]
    assert tasting.recipe is not None and tasting.recipe.bean is not None
    assert tasting.bean is not None
    assert tasting.bean.id != tasting.recipe.bean.id


# -- dates, filters, parties ------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "projected"),
    [
        ("2026-06-20", "2026-06-20"),
        ("2024-02-29", "2024-02-29"),
        ("0000-02-29", "0000-02-29"),
        ("2023-02-29", None),
        ("2026-02-30", None),
        ("2026-13-01", None),
        ("2026-00-10", None),
        ("2026-6-1", None),
        ("20/06/2026", None),
        (20260620, None),
    ],
)
def test_a_date_naming_no_real_day_projects_to_none(day: object, projected: str | None) -> None:
    doc = {
        "coffeejson": "1.1",
        "beans": [{"roast_date": day}],
        "recipes": [{"date_published": day}],
    }
    n = normalize(doc)
    assert n.beans[0].roast_date == projected
    assert n.recipes[0].date_published == projected


def test_a_brew_time_window_keeps_its_bounds_and_is_no_finish_time() -> None:
    shot = recipe(finish_window_s={"min": 25, "max": 30})
    assert shot.finish_window_s == NormalizedFinishWindow(min=25, max=30)
    assert shot.finish_s is None
    ceiling = recipe(finish_window_s={"max": 180}).finish_window_s
    assert ceiling == NormalizedFinishWindow(min=None, max=180)
    both = recipe(finish_s=27, finish_window_s={"min": 25, "max": 30})
    assert (both.finish_s, both.finish_window_s) == (27, NormalizedFinishWindow(min=25, max=30))


@pytest.mark.parametrize("value", [None, {}, {"min": "25"}, [], 25, "25-30"])
def test_a_window_that_states_no_bound_is_absent(value: object) -> None:
    assert recipe(finish_window_s=value).finish_window_s is None


def test_a_hollow_filter_projects_to_none() -> None:
    assert recipe(filter={}).filter is None
    assert recipe(filter={"material": ""}).filter is None
    assert recipe(filter={"label": "V60-02"}).filter is None
    assert recipe(filter="paper").filter is None
    assert recipe(filter={"material": "paper", "label": "V60-02"}).filter == NormalizedFilter(
        material="paper", label="V60-02"
    )


def test_parties_naming_nobody_are_dropped() -> None:
    doc = {
        "coffeejson": "1.1",
        "beans": [
            {
                "roaster": {"name": "  "},
                "origin": {
                    "items": [
                        {"producers": [{"name": " Ana "}, {"name": ""}, {"role": "farm"}, "x"]}
                    ]
                },
            }
        ],
    }
    bean = normalize(doc).beans[0]
    assert bean.roaster is None
    assert [p.name for p in bean.origin_items[0].producers] == ["Ana"]


# -- gear labels ------------------------------------------------------------------


def test_gear_label_resolves_a_registry_id() -> None:
    assert gear_label({"id": "hario-v60"}) == REGISTRY_LABELS["hario-v60"]
    assert (
        gear_label({"id": "hario-v60", "label": "Something else"}) == REGISTRY_LABELS["hario-v60"]
    )
    assert gear_label({"id": "hario-v60", "variant": "02"}) == f"{REGISTRY_LABELS['hario-v60']} 02"
    assert gear_label({"id": "sage-bambino"}) == REGISTRY_LABELS["breville-bambino"]
    assert recipe(brewer={"id": "chemex"}).brewer_label == REGISTRY_LABELS["chemex"]


def test_gear_label_honors_custom_and_label() -> None:
    assert gear_label({"id": "custom", "label": "Kitchen funnel"}) == "Kitchen funnel"
    assert gear_label({"id": "custom", "label": "Kitchen funnel", "variant": "XL"}) == (
        "Kitchen funnel XL"
    )
    assert gear_label({"id": "custom", "label": "Switch S", "variant": "S"}) == "Switch S"
    assert gear_label({"id": "custom", "label": "Switch", "variant": "S"}) == "Switch S"
    assert gear_label({"id": "custom", "brand": "Modbar", "model": "AV"}) == "Modbar AV"
    assert gear_label({"id": "custom"}) == ""
    assert gear_label({"id": "custom", "label": ""}) == ""
    assert gear_label({"id": "not-registered"}) == "not-registered"
    assert gear_label({"id": "not-registered", "label": "Prototype"}) == "Prototype"
    assert gear_label("hario-v60") == ""
    grind = recipe(grind={"grinder": {"id": "custom", "label": "Hand mill"}, "setting": "12"}).grind
    assert grind is not None and grind.grinder_label == "Hand mill" and grind.setting == "12"


@pytest.mark.parametrize("blank", ["", " ", "\u3000\n"])
def test_a_blank_label_states_nothing(blank: str) -> None:
    assert gear_label({"id": "custom", "label": blank}) == ""
    assert gear_label({"id": "custom", "label": blank, "brand": "Acme", "model": "Mill"}) == (
        "Acme Mill"
    )
    assert gear_label({"id": "not-registered", "label": blank}) == "not-registered"


def test_bundled_labels_match_the_registry_with_aliases() -> None:
    expected = dict(REGISTRY_LABELS)
    for entry in load_json(SPEC_DIR / "registries" / "gear.json")["gear"]:
        expected.update({alias: entry["label"] for alias in entry.get("aliases", ())})
    assert dict(GEAR_LABELS) == expected


def test_a_language_shows_the_makers_name_where_the_registry_has_one_else_the_label() -> None:
    languages = {lang for e in REGISTRY for lang in e.get("names", ())}
    assert "ja" in languages
    for lang in languages:
        expected = {
            gear_id: e.get("names", {}).get(lang, {}).get("name", e["label"])
            for e in REGISTRY
            for gear_id in (e["id"], *e.get("aliases", ()))
        }
        assert dict(gear_labels_for(lang)) == expected
        assert expected != dict(GEAR_LABELS)


def test_a_language_tag_narrows_before_it_falls_back_to_the_labels() -> None:
    assert gear_labels_for("ja-JP") == gear_labels_for("ja")
    for tag in (None, "", "en", "en-US", "fr", "-ja", "constructor"):
        assert gear_labels_for(tag) == GEAR_LABELS


def test_gear_label_composes_for_the_readers_language() -> None:
    japanese = gear_labels_for("ja")
    assert gear_label({"id": "hario-v60", "variant": "02"}, japanese) == "V60透過ドリッパー 02"
    assert gear_label({"id": "hario-v60-switch"}, japanese) == "浸漬式ドリッパー スイッチ"
    assert gear_label({"id": "comandante-c40"}, japanese) == REGISTRY_LABELS["comandante-c40"]
    assert gear_label({"id": "not-registered", "label": "Prototype"}, japanese) == "Prototype"


def test_gear_ids_follow_the_registry_renames_and_removals() -> None:
    renamed = {
        "lelit-mara-x": "lelit-marax",
        "mahlkonig-e80": "mahlkonig-e80s",
        "slayer-single-group": "slayer-espresso-single-group",
        "timemore-b75": "timemore-crystal-eye-b75",
        "timemore-c3": "timemore-chestnut-c3",
        "wafo-spirit": "wafo-soe-spirit",
    }
    for old, new in renamed.items():
        assert gear_label({"id": old}) == gear_label({"id": new}) == REGISTRY_LABELS[new]
    for removed in ("toddy", "wafo-basket"):
        assert removed not in GEAR_LABELS
        assert gear_label({"id": removed}) == removed


# -- totality ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        None,
        [],
        "coffee",
        1.5,
        {"recipes": "x", "beans": 3, "tastings": None, "generator": []},
        {"recipes": [1, None, {"coffee": "15 g", "ratio": True, "steps": [None, {"to_water": 5}]}]},
        {"recipes": [{"coffee": {"value": 10**400, "unit": "gram"}, "ratio": 1e308}]},
        {"tastings": [{"recipe_ref": 7, "measured": {"tds": "1.4"}, "perceived": {}}]},
        {"generator": {"name": ""}},
    ],
)
def test_normalize_is_total(value: object) -> None:
    n = normalize(value)
    assert n.generator is None


@pytest.mark.parametrize(
    "value",
    [2**53 + 1, 10**100, 10**308, 1e308, -(10**308), 5e-324],
    ids=["2^53+1", "1e100", "int-1e308", "float-1e308", "int-minus-1e308", "denormal"],
)
def test_normalize_is_total_over_finite_numbers(value: float) -> None:
    quantities: list[dict[str, Any]] = [
        {"value": value, "unit": "gram"},
        {"value": value, "unit": "ounce"},
        {"min": value, "max": value, "unit": "gram"},
    ]
    for coffee in quantities:
        for other in (value, 15, 0.5):
            recipes = [
                {"id": "r", "title": "x", "coffee": coffee, "ratio": other},
                {"title": "x", "coffee": coffee, "water": {"value": value, "unit": "ounce"}},
                {"title": "x", "basis": "yield", "coffee": coffee, "yield": coffee},
                {"title": "x", "steps": [{"to_water": coffee}, {"to_water": quantities[1]}]},
            ]
            tastings = [{"recipe_ref": "r", "measured": {"tds": other, "yield": coffee}}]
            doc = {"coffeejson": "1.1", "recipes": recipes, "tastings": tastings}
            assert len(normalize(doc).recipes) == 4


def test_an_integer_past_the_exact_double_range_reads_as_a_double() -> None:
    r = recipe(coffee={"value": 2**53 + 1, "unit": "gram"})
    assert r.coffee == Measurement(unit="gram", value=float(2**53))


@pytest.mark.parametrize("unit", ["gram", "ounce", "celsius", "fahrenheit", "meter", "foot"])
@pytest.mark.parametrize("system", ["metric", "imperial"])
def test_converting_a_huge_integer_never_raises(unit: str, system: Any) -> None:
    for value in (10**308, 10**400, -(10**400)):
        for bounds in ({"value": value}, {"min": value}, {"max": value}):
            converted = convert_measurement(Measurement(unit=unit, **bounds), system)
            stated = (converted.value, converted.min, converted.max)
            assert len([n for n in stated if n is not None]) == 1


def test_booleans_are_not_numbers() -> None:
    r = recipe(coffee={"value": True, "unit": "gram"}, ratio=True, finish_s=False)
    assert r.coffee is None and r.ratio is None and r.finish_s is None


def test_every_fixture_and_corpus_document_normalizes() -> None:
    for path in VALID_FIXTURES + CORPUS:
        doc = load_json(path)
        n = normalize(doc)
        assert len(n.recipes) == len(doc.get("recipes", []))
        assert len(n.beans) == len(doc.get("beans", []))


def test_tasting_projection() -> None:
    doc = load_json(SPEC_DIR / "fixtures" / "valid" / "tasting-measured-cup.json")
    tasting = normalize(doc).tastings[0]
    raw = doc["tastings"][0]
    assert tasting.rating == raw["rating"]
    assert tasting.descriptors == tuple(raw["descriptors"])
    assert tasting.measured is not None and tasting.measured.tds == raw["measured"]["tds"]
    assert tasting.perceived is not None


def test_generator_projection() -> None:
    n = normalize({"generator": {"name": "Brew CLI", "version": "2", "url": 5}})
    assert n.generator is not None
    assert (n.generator.name, n.generator.version, n.generator.url) == ("Brew CLI", "2", None)


def test_unit_conversion() -> None:
    assert convert_measurement(Measurement(unit="fahrenheit", value=200), "metric") == Measurement(
        unit="celsius", value=93.3
    )
    assert convert_measurement(Measurement(unit="gram", min=32, max=34), "imperial") == Measurement(
        unit="ounce", min=1.1, max=1.2
    )
    assert convert_measurement(Measurement(unit="foot", value=6000), "metric") == Measurement(
        unit="meter", value=1828.8
    )
    volume = Measurement(unit="milliliter", value=225)
    for system in ("as-authored", "metric", "imperial"):
        assert convert_measurement(volume, system) is volume
    assert convert_measurement(Measurement(unit="bar", value=9), "imperial").unit == "bar"
