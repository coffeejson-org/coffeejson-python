"""Line 10 of README § Conformance: ``normalize`` derives what the reference
implementation derives."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import CORPUS, SPEC_DIR, VALID_FIXTURES, load_json

from coffeejson import (
    GEAR_LABELS,
    Measurement,
    NormalizedFilter,
    NormalizedRecipe,
    convert_measurement,
    gear_label,
    gear_labels_for,
    normalize,
)
from coffeejson._units import GRAMS_PER_OUNCE

REGISTRY = load_json(SPEC_DIR / "registries" / "gear.json")["gear"]
REGISTRY_LABELS = {e["id"]: e["label"] for e in REGISTRY}


def g(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "gram"}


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


def test_stated_ratio_stands_where_water_has_no_mass() -> None:
    r = recipe(coffee=g(15), water={"value": 250, "unit": "milliliter"}, ratio=16)
    assert r.ratio == 16
    assert r.water == Measurement(unit="milliliter", value=250)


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
    assert deltas[7] is None  # mass to volume does not compare...
    assert deltas[8] == Measurement(unit="milliliter", value=50)  # ...and still moved it
    assert len(r.steps) == 9
    assert [s.text for s in r.steps[:4]] == ["Bloom", "", "Pour to 150", ""]
    assert r.steps[1].kind == "wait" and r.steps[1].at_s == 45 and r.steps[2].kind is None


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
    ml = Measurement(unit="milliliter", value=225)
    assert convert_measurement(ml, "imperial") is ml
    assert convert_measurement(Measurement(unit="bar", value=9), "imperial").unit == "bar"
