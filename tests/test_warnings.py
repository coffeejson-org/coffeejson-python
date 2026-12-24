"""``document_warnings`` reports what the format has a validator warn of and no
schema can state, and the command prints it without failing the document.

Line 12 of README § Conformance: a warning at each place a warning vector names,
and at no other."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import CORPUS, WARNING_VECTORS, load_json, pointer

from coffeejson import document_warnings, validate
from coffeejson.cli import main


def g(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "gram"}


def ml(value: float) -> dict[str, Any]:
    return {"value": value, "unit": "milliliter"}


def doc(**members: Any) -> dict[str, Any]:
    return {"coffeejson": "1.3", "recipes": [{"title": "T", "coffee": g(15), **members}]}


def steps(*to: dict[str, Any]) -> dict[str, Any]:
    return doc(ratio=16, steps=[{"to_water": t} for t in to])


def paths(document: object) -> list[tuple[str | int, ...]]:
    return [w.path for w in document_warnings(document)]


def message_at(document: object, path: tuple[str | int, ...]) -> str:
    [message] = [w.message for w in document_warnings(document) if w.path == path]
    return message


def same_places(warned: list[str], stated: list[str]) -> bool:
    return set(warned) == set(stated)


def test_places_are_compared_as_a_set() -> None:
    # A validator may warn of two things at one place, and a vector names it once.
    assert same_places(["/a", "/a"], ["/a"])
    assert not same_places(["/a", "/b"], ["/a"])
    assert not same_places([], ["/a"])


# Where a validator warns is in the specification's `fixtures/warning/`, for every
# validator to run. What follows it is this package's own: the words of each
# warning, and the documents a schema rejects, which no vector holds.
@pytest.mark.parametrize("vector", WARNING_VECTORS, ids=lambda v: str(v["name"]))
def test_a_warning_vector_warns_at_each_place_it_names_and_at_no_other(
    vector: dict[str, Any],
) -> None:
    document = vector["document"]
    assert validate(document) == []
    assert validate(document, strict=True) == []
    warned = [pointer(w.path) for w in document_warnings(document)]
    assert same_places(warned, vector["warnings"])


def test_a_ratio_beside_water_by_volume_is_no_warning() -> None:
    assert paths(doc(water=ml(225), ratio=15)) == []
    assert paths(doc(water=ml(225), ratio=16)) == []
    assert paths(doc(water=ml(225))) == []
    assert paths(doc(water=g(240), ratio=16)) == []


def test_espresso_without_a_yield_basis_warns_and_says_how_it_is_read() -> None:
    [bare] = document_warnings(doc(method="espresso", water=g(36)))
    assert bare.path == ("recipes", 0, "method")
    assert "reads a water-basis recipe" in bare.message
    [unknown] = document_warnings(doc(method="espresso", basis="espresso", **{"yield": g(36)}))
    assert "derives it from the quantities" in unknown.message
    assert paths(doc(method="espresso", basis="yield", **{"yield": g(36)})) == []


def test_an_espresso_recipe_whose_basis_is_not_text_is_read_on_the_water_basis() -> None:
    for basis in (5, None, ["yield"]):
        [warning] = document_warnings(doc(method="espresso", basis=basis, water=g(36)))
        assert "reads a water-basis recipe" in warning.message


def test_the_espresso_warning_ends_with_the_whole_mend_and_the_mend_ends_it() -> None:
    # The schema forbids both "water" and "ratio" on a yield basis, so a message
    # that named one of them would lead from this warning to an error.
    mend = (
        '; set "basis" to "yield", give the drink\'s mass as "yield", '
        'and remove any "water" and "ratio"'
    )
    as_written: list[dict[str, Any]] = [
        {"yield": g(36)},
        {"yield": g(36), "ratio": 2},
        {"water": g(36)},
        {"water": g(36), "ratio": 2, "basis": "water"},
        {"yield": g(36), "basis": "espresso"},
    ]
    for members in as_written:
        [warning] = document_warnings(doc(method="espresso", **members))
        assert warning.message.endswith(mend)
    mended = doc(method="espresso", basis="yield", **{"yield": g(36)})
    assert document_warnings(mended) == []
    assert validate(mended, strict=True) == []


def test_a_target_at_or_below_0_is_no_target() -> None:
    # Neither low, nor what a later one is held against.
    assert paths(steps(g(50), g(0), g(250))) == []
    assert paths(steps(g(50), g(-10), g(250))) == []
    assert paths(steps(g(50), {"min": 0, "max": 40, "unit": "gram"}, g(250))) == []
    assert paths(steps(g(50), g(0), g(40))) == [("recipes", 0, "steps", 2, "to_water")]


def test_a_target_below_an_earlier_one_warns_on_one_scale_for_mass_and_volume() -> None:
    second = [("recipes", 0, "steps", 1, "to_water")]
    assert paths(steps(g(50), g(40), g(60))) == second
    assert paths(steps({"value": 5, "unit": "ounce"}, g(100))) == second
    [warning] = document_warnings(steps(ml(150), g(100)))
    assert warning.path == second[0]
    assert warning.message == (
        "100 gram is lower than an earlier target, 150 milliliter; "
        "a target counts all the water so far, so add up a source's per-pour amounts"
    )
    [ounces] = document_warnings(steps({"value": 6, "unit": "ounce"}, ml(150)))
    assert ounces.message.startswith("150 milliliter is lower than an earlier target, 170.1 gram;")
    assert paths(steps(g(100), ml(90), ml(150))) == second
    assert paths(steps(g(100), ml(150), g(225))) == []
    assert paths(steps(g(50), g(50), g(120))) == []


def test_a_target_with_a_value_is_held_at_that_value_whatever_bounds_stand_beside_it() -> None:
    def beside(low: float, high: float) -> dict[str, Any]:
        return {"value": 250, "min": low, "max": high, "unit": "gram"}

    second = [("recipes", 0, "steps", 1, "to_water")]
    assert paths(steps(g(300), beside(0, 300))) == second
    assert paths(steps(beside(0, 300), g(200))) == second
    assert paths(steps(g(270), beside(260, 300))) == second


def test_an_empty_window_beside_a_value_still_warns() -> None:
    # Its bounds are not read, and the warning tells the producer of the slip.
    assert paths(doc(ratio=16, water={"value": 250, "min": 260, "max": 240, "unit": "gram"})) == [
        ("recipes", 0, "water")
    ]


def test_a_finish_time_outside_its_window_warns() -> None:
    def timed(finish_s: float, window: dict[str, float]) -> dict[str, Any]:
        return doc(ratio=16, finish_s=finish_s, finish_window_s=window)

    [warning] = document_warnings(timed(40, {"min": 25, "max": 30}))
    assert warning.path == ("recipes", 0, "finish_s")
    assert warning.message == (
        "40 lies outside finish_window_s, 25 to 30; "
        "one of the two was probably edited without the other"
    )
    assert paths(timed(20, {"min": 25})) == [("recipes", 0, "finish_s")]
    assert paths(timed(200, {"max": 180})) == [("recipes", 0, "finish_s")]
    [long] = document_warnings(timed(1209600.5, {"max": 1209600.0}))
    assert long.message.startswith("1209600.5 lies outside finish_window_s, at most 1209600;")
    for inside in (25, 27, 30):
        assert paths(timed(inside, {"min": 25, "max": 30})) == []
    assert paths(timed(40, {})) == []


def test_a_window_whose_min_is_above_its_max_warns_whatever_it_measures() -> None:
    assert paths(
        doc(
            water={"min": 260, "max": 240, "unit": "gram"},
            finish_window_s={"min": 30, "max": 25},
            steps=[{"to_water": {"min": 50, "max": 40, "unit": "gram"}}],
        )
    ) == [
        ("recipes", 0, "water"),
        ("recipes", 0, "finish_window_s"),
        ("recipes", 0, "steps", 0, "to_water"),
    ]
    assert paths({"beans": [{"rest_days": {"min": 30, "max": 14}}]}) == [("beans", 0, "rest_days")]
    # Another vendor's data, whose `min` and `max` are its own.
    assert paths(doc(ratio=16, ext={"a": {"min": 2, "max": 1}})) == []


def test_an_id_that_two_elements_share_is_named_at_each_of_them() -> None:
    document = {
        "coffeejson": "1.0",
        "recipes": [
            {"id": "v60", "title": "A"},
            {"id": "v60", "title": "B"},
            {"id": "v61", "title": "C"},
        ],
    }
    assert paths(document) == [("recipes", 0, "id"), ("recipes", 1, "id")]
    assert message_at(document, ("recipes", 1, "id")).startswith('"v60" is on 2 recipes; ')


def test_a_reference_that_matches_no_id_says_where_it_looked() -> None:
    document = {
        "coffeejson": "1.0",
        "beans": [{"id": "a", "name": "A"}],
        "recipes": [{"id": "r", "title": "T", "bean_ref": "b"}],
        "tastings": [{"recipe_ref": "s", "bean_ref": "a"}],
    }
    assert paths(document) == [("recipes", 0, "bean_ref"), ("tastings", 0, "recipe_ref")]
    assert message_at(document, ("recipes", 0, "bean_ref")).startswith(
        '"b" matches no id in beans, '
    )
    assert message_at(document, ("tastings", 0, "recipe_ref")).startswith(
        '"s" matches no id in recipes, '
    )


def test_localized_steps_of_another_length_say_both_counts() -> None:
    document = doc(
        lang="ja",
        steps=[{"at_s": 0}, {"at_s": 30}, {"at_s": 60}],
        localizations={
            "en": {"steps": [{"instruction": "a"}, {"instruction": "b"}]},
            "x/y~z": {"steps": [{}]},
            "fr": {"steps": []},
            "de": {"steps": [{}, {}, {}]},
        },
    )
    english = ("recipes", 0, "localizations", "en", "steps")
    assert paths(document) == [english, ("recipes", 0, "localizations", "x/y~z", "steps")]
    assert message_at(document, english).startswith("2 for a recipe of 3 steps; ")
    assert [pointer(path) for path in paths(document)] == [
        "/recipes/0/localizations/en/steps",
        "/recipes/0/localizations/x~1y~0z/steps",
    ]


def test_steps_are_counted_as_a_reader_matches_them_by_position() -> None:
    # An element that is no step still holds a place, in the recipe and in the wording.
    counted = doc(
        steps=[17, {"at_s": 0}, {"at_s": 30}],
        localizations={"en": {"steps": [None, {}, {}]}, "de": {"steps": [{}, {}]}},
    )
    assert paths(counted) == [("recipes", 0, "localizations", "de", "steps")]


@pytest.mark.parametrize(
    "value",
    [
        None,
        1,
        "x",
        [],
        {"recipes": {}},
        {"recipes": [None, 3, {"steps": [None, {"to_water": 5}]}]},
        {"recipes": [{"method": "espresso", "basis": []}]},
        {"beans": [1, {"origin": {"items": [2]}}], "tastings": [3, {"measured": 4}]},
        {
            "beans": "x",
            "recipes": [{"id": 5, "bean_ref": {}, "localizations": 5, "steps": "x"}],
            "tastings": [None, {"id": [], "recipe_ref": 7, "bean_ref": None}],
        },
        {"recipes": [{"localizations": {"en": 5, "ja": {"steps": "x"}}}]},
        {"beans": [{"id": ["a"]}, {"id": ["a"]}], "recipes": [{"bean_ref": ["a"]}]},
    ],
)
def test_document_warnings_is_total(value: object) -> None:
    assert all(w.path[-1] == "method" for w in document_warnings(value))


def test_no_corpus_document_warns() -> None:
    for path in CORPUS:
        assert document_warnings(load_json(path)) == [], path.name


@pytest.mark.parametrize("flags", [[], ["--strict"]])
def test_the_command_warns_and_the_document_stays_valid(
    flags: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "x.json"
    steps = [{"to_water": ml(150)}, {"to_water": g(100)}]
    source.write_text(json.dumps(doc(water=ml(225), ratio=16, steps=steps)), encoding="utf-8")
    assert main(["validate", *flags, str(source)]) == 0
    out, err = capsys.readouterr()
    assert out == f"{source}: valid\n"
    assert err.startswith(f"{source}: warning: /recipes/0/steps/1/to_water: 100 gram is lower")
    assert len(err.splitlines()) == 1


def test_the_command_prints_a_warning_s_place_as_a_json_pointer(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "x.json"
    wording = {"x/y~z": {"steps": [{}, {}]}}
    document = doc(ratio=16, lang="ja", steps=[{"at_s": 0}], localizations=wording)
    source.write_text(json.dumps(document), encoding="utf-8")
    main(["validate", str(source)])
    err = capsys.readouterr().err
    place = "/recipes/0/localizations/x~1y~0z/steps"
    assert f"{source}: warning: {place}: 2 for a recipe of 1 steps; " in err


def test_the_command_keeps_each_warning_on_one_line_whatever_the_file_holds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # A locale tag and an id are document data, and a warning quotes both.
    source = tmp_path / "x.json"
    shared = "a\u009b2J\u2028"
    document = {
        "coffeejson": "1.2",
        "recipes": [
            {
                "id": shared,
                "title": "T",
                "coffee": g(15),
                "ratio": 16,
                "steps": [{"at_s": 0}],
                "localizations": {"x\n\u001b[2Jy": {"steps": [{}, {}]}},
            },
            {"id": shared, "title": "U", "coffee": g(15), "ratio": 16},
        ],
    }
    source.write_text(json.dumps(document), encoding="utf-8")
    main(["validate", str(source)])
    lines = capsys.readouterr().err.splitlines(keepends=True)
    warned = [line for line in lines if ": warning: " in line]
    assert len(warned) == len(document_warnings(document)) == 3
    assert all(line.startswith(f"{source}: warning: /recipes/") for line in warned)
    place = "/recipes/0/localizations/x\\u000a\\u001b[2Jy/steps"
    assert warned[0].startswith(f"{source}: warning: {place}: 2 for a recipe of 1 steps; ")
    assert '"a\\u009b2J\\u2028" is on 2 recipes' in warned[1]
    for line in lines:
        assert not set(line[:-1]) & {"\n", "\u001b", "\u009b", "\u2028"}
