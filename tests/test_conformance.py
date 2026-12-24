"""The fixture corpus and the recipe corpus against the shipped schemas.

Lines 1, 2, 3, 7 and 11 of README § Conformance: every valid fixture validates;
every invalid fixture fails for the reason its catalog row states and still
decodes; every corpus document validates; the authoring schema is strict where
the runtime is open; every repair vector reads as the document it states.
"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from importlib import metadata
from pathlib import Path
from typing import Any

import pytest
from conftest import (
    CORPUS,
    INVALID_FIXTURES,
    REPAIR_VECTORS,
    REPO_ROOT,
    SPEC_DIR,
    VALID_FIXTURES,
    declared_reasons,
    load_json,
    names,
    reason_matches,
)

from coffeejson import (
    DecodeError,
    Issue,
    check_envelope,
    decode_document_bytes,
    document_warnings,
    gear_registry_issues,
    is_valid,
    normalize,
    schema,
    validate,
)
from coffeejson.schema import leaf_of

DECLARED_REASONS = declared_reasons((SPEC_DIR / "fixtures" / "README.md").read_text("utf-8"))

# An invalid fixture breaks the producer gate, not intake — except these, whose
# envelope the decoder itself rejects, each for a named reason.
ENVELOPE_REJECTED = {
    "missing-version.json": "not_a_document",
    "version-not-string.json": "not_a_document",
    "version-wrong-major.json": "unsupported_version",
    "version-prefixed.json": "unsupported_version",
    "no-collections.json": "empty_document",
    "empty-collections.json": "empty_document",
    "recipes-element-not-an-object.json": "empty_document",
}

# Fixtures that exist to prove runtime leniency, exempt from the strict pass by
# name, as `tools/validate-fixtures.mjs` exempts them.
AUTHORING_EXEMPT = {
    "forward-compat-unknown-fields.json",
    "newer-minor-version.json",
    "forward-compat-unknown-registry-values.json",
    "images-empty.json",
}


def _summary(issues: list[Any]) -> list[str]:
    return sorted({f"{i.keyword}:{i.leaf}" for i in issues})


# -- Line 1 ------------------------------------------------------------------


@pytest.mark.parametrize("path", VALID_FIXTURES, ids=names)
def test_valid_fixture_validates(path: Path) -> None:
    doc = load_json(path)
    assert validate(doc) == []
    assert is_valid(doc)


# -- Line 2 ------------------------------------------------------------------


def test_every_invalid_fixture_has_a_declared_reason() -> None:
    assert set(DECLARED_REASONS) == {p.name for p in INVALID_FIXTURES}


@pytest.mark.parametrize("path", INVALID_FIXTURES, ids=names)
def test_invalid_fixture_fails_for_its_declared_reason(path: Path) -> None:
    doc = load_json(path)
    issues = validate(doc)
    assert issues, "validated, but this fixture must be rejected"
    assert not is_valid(doc)
    declared = DECLARED_REASONS[path.name]
    assert reason_matches(declared, issues), f"not rejected on {declared}: {_summary(issues)}"


@pytest.mark.parametrize("path", INVALID_FIXTURES, ids=names)
def test_invalid_fixture_still_decodes(path: Path) -> None:
    data = path.read_bytes()
    expected_kind = ENVELOPE_REJECTED.get(path.name)
    if expected_kind is None:
        assert decode_document_bytes(data) == json.loads(data)
    else:
        with pytest.raises(DecodeError) as caught:
            decode_document_bytes(data)
        assert caught.value.kind == expected_kind


@pytest.mark.parametrize("name", ["title-blank.json", "localizations-title-blank.json"])
@pytest.mark.parametrize("strict", [False, True], ids=["runtime", "authoring"])
def test_a_title_of_whitespace_alone_is_rejected(name: str, strict: bool) -> None:
    doc = load_json(SPEC_DIR / "fixtures" / "invalid" / name)
    assert not is_valid(doc, strict=strict)
    assert any(issue.keyword == "pattern" for issue in validate(doc, strict=strict))


@pytest.mark.parametrize(
    "blank",
    ["\u00a0", "\ufeff", "\u3000", "\u2028", "\u2009 \u00a0"],
    ids=lambda t: t.encode("unicode_escape").decode(),
)
def test_a_title_of_ecmascript_whitespace_is_rejected(blank: str) -> None:
    # `\S` is ECMAScript's whitespace set (no-break space, byte-order mark,
    # ideographic space), which a Python ASCII-mode `\S` does not exclude.
    doc = {"coffeejson": "1.1", "recipes": [{"title": blank}]}
    assert any(i.keyword == "pattern" for i in validate(doc))


def test_a_title_with_a_character_that_is_not_whitespace_is_accepted() -> None:
    for title in ["\u200b", "\u001c", "\u0085", "\u00a0V60\u00a0"]:
        doc = {"coffeejson": "1.1", "recipes": [{"title": title}]}
        assert not any(i.keyword == "pattern" for i in validate(doc))


@pytest.mark.parametrize("strict", [False, True], ids=["runtime", "authoring"])
def test_the_smallest_valid_document_is_one_empty_bean(strict: bool) -> None:
    assert validate({"coffeejson": "1.3", "beans": [{}]}, strict=strict) == []


def test_envelope_rejections_name_real_fixtures() -> None:
    assert set(ENVELOPE_REJECTED) <= {p.name for p in INVALID_FIXTURES}


# -- Line 3 ------------------------------------------------------------------


@pytest.mark.parametrize("path", CORPUS, ids=names)
def test_corpus_document_validates(path: Path) -> None:
    assert validate(load_json(path)) == []


# -- Line 7 ------------------------------------------------------------------

AUTHORING_CASES = [p for p in VALID_FIXTURES + CORPUS if p.name not in AUTHORING_EXEMPT]


def test_authoring_exemptions_name_real_fixtures() -> None:
    assert {p.name for p in VALID_FIXTURES} >= AUTHORING_EXEMPT


@pytest.mark.parametrize("path", AUTHORING_CASES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_authoring_schema_accepts(path: Path) -> None:
    issues = validate(load_json(path), strict=True)
    assert issues == [], _summary(issues)


def _recipe(**extra: Any) -> dict[str, Any]:
    return {
        "title": "x",
        "coffee": {"value": 15, "unit": "gram"},
        "water": {"value": 250, "unit": "gram"},
        **extra,
    }


def _bean(bean_id: str) -> dict[str, Any]:
    return {"id": bean_id, "name": bean_id, "roaster": {"name": "Bench Roasters"}}


# Documents the open runtime schema accepts and the authoring lint refuses, from
# `tools/validate-fixtures.mjs`.
STRICT_ONLY_PROBES: dict[str, dict[str, Any]] = {
    "typo-member": {
        "coffeejson": "1.0",
        "recipes": [_recipe(watter_temp={"value": 93, "unit": "celsius"})],
    },
    "typo-beside-vendor-member": {
        "coffeejson": "1.0",
        "beans": [
            {
                "name": "Kirinyaga AA",
                "roaster": {"name": "Example Roastery"},
                "ext": {"app.example": {"shelf": "top"}},
                "roaster_note": "Blackcurrant, cane sugar",
            }
        ],
    },
    "quantity-in-localization": {
        "coffeejson": "1.0",
        "recipes": [
            _recipe(
                lang="ja",
                localizations={"en": {"title": "4:6", "coffee": {"value": 18, "unit": "gram"}}},
            )
        ],
    },
    "vendor-member-in-localization": {
        "coffeejson": "1.0",
        "recipes": [
            _recipe(
                lang="ja",
                localizations={"en": {"title": "4:6", "ext": {"app.example": {"tone": "casual"}}}},
            )
        ],
    },
    "unreferenced-recipe-beside-two-beans": {
        "coffeejson": "1.0",
        "beans": [_bean("a"), _bean("b")],
        "recipes": [_recipe()],
    },
}

STRICT_ACCEPTED_PROBES: dict[str, dict[str, Any]] = {
    "referenced-recipe-beside-two-beans": {
        "coffeejson": "1.0",
        "beans": [_bean("a"), _bean("b")],
        "recipes": [_recipe(bean_ref="a")],
    },
    "bag-to-brew": {"coffeejson": "1.0", "beans": [_bean("a")], "recipes": [_recipe()]},
    "gear-id-no-registry-carries": {
        "coffeejson": "1.0",
        "recipes": [_recipe(brewer={"id": "brand-new-dripper", "label": "Brand New Dripper"})],
    },
    "registered-gear-id-with-brand-and-model": {
        "coffeejson": "1.0",
        "recipes": [_recipe(brewer={"id": "hario-v60", "brand": "Hario", "model": "V60"})],
    },
}


@pytest.mark.parametrize("name", STRICT_ONLY_PROBES)
def test_authoring_rejects_what_runtime_accepts(name: str) -> None:
    doc = STRICT_ONLY_PROBES[name]
    assert validate(doc) == []
    assert validate(doc, strict=True) != []
    assert not is_valid(doc, strict=True)


@pytest.mark.parametrize("name", STRICT_ACCEPTED_PROBES)
def test_authoring_accepts_probe(name: str) -> None:
    assert validate(STRICT_ACCEPTED_PROBES[name], strict=True) == []


# -- The gear registry lookup --------------------------------------------------


def _with_brewer(brewer: object) -> dict[str, Any]:
    return {"coffeejson": "1.3", "recipes": [_recipe(brewer=brewer)]}


@pytest.mark.parametrize("path", AUTHORING_CASES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_the_registry_lookup_accepts(path: Path) -> None:
    assert gear_registry_issues(load_json(path)) == []


@pytest.mark.parametrize(
    "brewer",
    [
        {"id": "not-a-product"},
        {"id": "modbar-av", "label": "Modbar AV", "brand": "Modbar", "model": "AV"},
        {"id": "hario-v60", "label": "Hario V60", "variant": "02"},
        {"id": "sage-bambino"},
        {"id": "custom", "label": "Modbar AV", "brand": "Modbar", "model": "AV"},
    ],
    ids=["unknown-id", "unknown-id-with-brand", "registered-id", "alias", "custom"],
)
def test_the_registry_lookup_passes_gear_that_repeats_nothing(brewer: dict[str, str]) -> None:
    assert gear_registry_issues(_with_brewer(brewer)) == []


@pytest.mark.parametrize("member", ["brand", "model"])
@pytest.mark.parametrize("gear_id", ["hario-v60", "sage-bambino"], ids=["id", "alias"])
def test_brand_or_model_beside_a_registered_id_is_reported(gear_id: str, member: str) -> None:
    assert gear_registry_issues(_with_brewer({"id": gear_id, member: "x"})) == [
        Issue(
            keyword="registry",
            path=("recipes", 0, "brewer"),
            leaf="brewer",
            message="brand and model belong to gear the registry lacks, "
            f'and the registry supplies them for "{gear_id}"',
        )
    ]


def test_the_grinder_and_the_basket_are_looked_up_too() -> None:
    doc = {
        "coffeejson": "1.3",
        "recipes": [
            _recipe(),
            _recipe(
                brewer={"id": "hario-v60"},
                basket={"id": "vst-precision", "brand": "VST"},
                grind={"grinder": {"id": "comandante-c40", "model": "C40"}},
            ),
        ],
    }
    assert [i.path for i in gear_registry_issues(doc)] == [
        ("recipes", 1, "basket"),
        ("recipes", 1, "grind", "grinder"),
    ]


def test_a_newer_registry_can_be_passed_in() -> None:
    doc = _with_brewer({"id": "brand-new-dripper", "label": "Brand New Dripper", "brand": "New"})
    assert gear_registry_issues(doc) == []
    newer = {"gear": [{"id": "brand-new-dripper", "label": "Brand New Dripper"}]}
    assert [i.path for i in gear_registry_issues(doc, newer)] == [("recipes", 0, "brewer")]


@pytest.mark.parametrize(
    "value",
    [
        None,
        42,
        [],
        {"recipes": 5},
        {"recipes": [None, 7, {"brewer": "x", "grind": 3}, {"brewer": {"id": 9, "brand": "x"}}]},
    ],
)
def test_the_registry_lookup_is_total(value: object) -> None:
    assert gear_registry_issues(value) == []


# -- The repair vectors -------------------------------------------------------


@pytest.mark.parametrize("vector", REPAIR_VECTORS, ids=lambda v: str(v["name"]))
def test_a_repair_vector_reads_as_it_states_or_is_refused_for_its_reason(
    vector: dict[str, Any],
) -> None:
    document = vector["document"]
    accepted = vector.get("document_conformant") is True
    assert is_valid(document, strict=True) is accepted
    if "refuse" in vector:
        with pytest.raises(DecodeError) as caught:
            check_envelope(document)
        assert caught.value.kind == vector["refuse"]
        return
    if "extraction_yields" in vector:
        derived = [t.extraction_yield for t in normalize(document).tastings]
        assert derived == vector["extraction_yields"]
        return
    reads_as = vector["reads_as"]
    assert is_valid(reads_as) is (vector.get("reads_as_conformant") is not False)
    assert check_envelope(document) is document
    assert normalize(document) == normalize(reads_as)


def test_reading_a_document_that_breaks_a_rule_leaves_it_as_it_was() -> None:
    for vector in REPAIR_VECTORS:
        before = copy.deepcopy(vector["document"])
        normalize(vector["document"])
        document_warnings(vector["document"])
        assert vector["document"] == before, vector["name"]


# -- Issue reporting ---------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "missing", "leaf"),
    [
        (("recipes", 0), "title", "recipes.title"),
        (("recipes", 0), "yield", "yield"),
        ((), "coffeejson", "coffeejson"),
        (("recipes", 0, "coffee", "unit"), None, "coffee.unit"),
        (("beans", 0, "url"), None, "beans.url"),
        (("recipes", 0, "steps", 2, "at_s"), None, "at_s"),
        (("unit",), None, "unit"),
        ((), None, ""),
        (("ext", "123", "shelf"), None, "shelf"),
        (("ext", "a/b~c"), None, "a~1b~0c"),
        (("recipes", 0), "", "recipes"),
    ],
)
def test_leaf_follows_the_harness_rule(
    path: tuple[str | int, ...], missing: str | None, leaf: str
) -> None:
    assert leaf_of(path, missing) == leaf


def test_false_schema_reports_the_member_it_forbids() -> None:
    doc = load_json(SPEC_DIR / "fixtures" / "invalid" / "espresso-with-water.json")
    forbidden = [i for i in validate(doc) if i.keyword == "false schema"]
    assert [i.path[-1] for i in forbidden] == ["water"]


def test_required_reports_one_issue_per_missing_member() -> None:
    issues = validate({"coffeejson": "1.1", "recipes": [{}]})
    missing = sorted(i.leaf for i in issues if i.keyword == "required")
    # `title` is a generic name, so it is owner-qualified; `water` and `ratio`
    # are the two branches of the water-basis `anyOf`.
    assert missing == ["coffee", "ratio", "recipes.title", "water"]


def test_any_of_reports_its_branches_beside_itself() -> None:
    issues = validate({"coffeejson": "1.1", "beans": []})
    keywords = [(i.keyword, i.leaf) for i in issues]
    assert ("anyOf", "") in keywords
    assert ("minItems", "beans") in keywords
    assert ("required", "recipes") in keywords


def test_patterns_use_ecmascript_semantics() -> None:
    # Python's `$` matches before a trailing newline and its `\d` matches any
    # Unicode digit; the format's ECMA-262 patterns do neither.
    doc: dict[str, Any] = {"coffeejson": "1.1", "recipes": [_recipe(lang="en\n")]}
    assert any(i.keyword == "pattern" for i in validate(doc))
    arabic_indic_year = "".join(chr(0x0660 + int(d)) for d in "2026")
    doc = {"coffeejson": "1.1", "recipes": [_recipe(date_published=f"{arabic_indic_year}-06-20")]}
    assert any(i.keyword == "pattern" for i in validate(doc))


def test_date_format_follows_the_proleptic_calendar() -> None:
    def date_issues(day: str) -> list[str]:
        doc = {"coffeejson": "1.1", "beans": [{"name": "x", "roast_date": day}]}
        return [i.keyword for i in validate(doc)]

    assert date_issues("2024-02-29") == []
    assert date_issues("0000-02-29") == []
    assert date_issues("2023-02-29") == ["format"]
    assert date_issues("2026-04-31") == ["format"]


def _uri_issues(url: str) -> list[str]:
    doc = {"coffeejson": "1.1", "beans": [{"name": "x", "url": url}]}
    return [i.keyword for i in validate(doc)]


def test_a_uri_ends_where_the_string_ends() -> None:
    assert _uri_issues("https://example.org") == []
    assert _uri_issues("https://example.org\n") == ["format"]
    assert _uri_issues("https://example.org ") == ["format"]
    assert _uri_issues("not a uri") == ["format"]


@pytest.mark.parametrize(
    "magnitude", [float("inf"), float("nan"), 10**400], ids=["infinity", "nan", "huge-integer"]
)
def test_a_number_that_is_not_finite_fails_the_type_check(magnitude: float) -> None:
    doc = {"coffeejson": "1.1", "recipes": [_recipe(coffee={"value": magnitude, "unit": "gram"})]}
    assert ("type", "coffee.value") in [(i.keyword, i.leaf) for i in validate(doc)]
    assert not is_valid(doc)


def test_a_uri_is_judged_the_same_whatever_checker_jsonschema_found(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # jsonschema registers rfc3987's parser, which raises on a malformed URI,
    # when that package is installed, and rfc3986-validator's match otherwise.
    def raising(instance: object) -> bool:
        raise ValueError(f"{instance!r} is not a valid URI")

    monkeypatch.setitem(
        schema.Draft202012Validator.FORMAT_CHECKER.checkers, "uri", (raising, ValueError)
    )
    schema._validator.cache_clear()
    try:
        assert _uri_issues("not a uri") == ["format"]
        assert _uri_issues("https://example.org\n") == ["format"]
        assert _uri_issues("https://example.org") == []
        assert not is_valid({"coffeejson": "1.1", "beans": [{"name": "x", "url": "not a uri"}]})
    finally:
        schema._validator.cache_clear()


def test_the_uri_validator_floor_covers_the_rules_the_fixtures_need() -> None:
    assert "rfc3986-validator>=0.1.1" in (metadata.requires("coffeejson") or [])


# -- The suite itself --------------------------------------------------------


@pytest.mark.parametrize(
    "missing",
    [
        "recipes",
        "fixtures/valid",
        "fixtures/invalid",
        "fixtures/transport",
        "fixtures/repair",
        "fixtures/warning",
    ],
)
def test_a_checkout_missing_a_corpus_fails_the_run(missing: str, tmp_path: Path) -> None:
    partial = tmp_path / "spec"
    for name in ("docs", "registries", "packages", "recipes"):
        if name != missing:
            (partial / name).parent.mkdir(parents=True, exist_ok=True)
            (partial / name).symlink_to(SPEC_DIR / name)
    (partial / "fixtures").mkdir(parents=True, exist_ok=True)
    for entry in (SPEC_DIR / "fixtures").iterdir():
        if f"fixtures/{entry.name}" != missing:
            (partial / "fixtures" / entry.name).symlink_to(entry)
    env = {**os.environ, "COFFEEJSON_SPEC_DIR": str(partial)}
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_vendored.py"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode != 0
    assert missing in run.stdout + run.stderr


def test_an_empty_parameter_set_fails_collection(pytestconfig: pytest.Config) -> None:
    assert pytestconfig.getini("empty_parameter_set_mark") == "fail_at_collect"


def test_a_missing_spec_checkout_fails_the_run(tmp_path: Path) -> None:
    env = {**os.environ, "COFFEEJSON_SPEC_DIR": str(tmp_path / "no-checkout-here")}
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_vendored.py"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode != 0
    assert "no CoffeeJSON specification checkout" in run.stdout + run.stderr
    assert "skipped" not in run.stdout
