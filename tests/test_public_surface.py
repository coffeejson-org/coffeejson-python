"""``coffeejson.__all__`` is the public surface, and the README lists it. Its
samples state the version this build emits and print what they say they print."""

from __future__ import annotations

import re
from types import ModuleType

import pytest
from conftest import REPO_ROOT

import coffeejson

README = (REPO_ROOT / "README.md").read_text(encoding="utf-8")


def _documented() -> list[str]:
    readme = README
    section = re.search(r"^## Public API\n(.*?)^## ", readme, re.DOTALL | re.MULTILINE)
    assert section is not None
    _, _, names = section.group(1).partition("It holds:")
    return re.findall(r"`(\w+)`", names)


def test_the_readme_lists_every_public_name_once() -> None:
    documented = _documented()
    assert documented
    assert sorted(documented) == sorted(coffeejson.__all__)
    assert len(set(documented)) == len(documented)


def test_the_top_level_namespace_holds_only_public_names_and_submodules() -> None:
    names = {
        name
        for name, value in vars(coffeejson).items()
        if not name.startswith("_") and name != "annotations" and not isinstance(value, ModuleType)
    }
    assert names == set(coffeejson.__all__)


def test_the_helpers_the_package_keeps_to_itself_are_not_public() -> None:
    for name in (
        "associated_member",
        "associated_members",
        "convert_mass_value",
        "convert_water_value",
        "magnitude",
        "GRAMS_PER_OUNCE",
        "METERS_PER_FOOT",
    ):
        assert not hasattr(coffeejson, name)


def test_every_readme_sample_states_the_version_this_build_emits() -> None:
    stated = re.findall(r'"coffeejson": "([^"]*)"', README)
    assert len(stated) >= 5
    assert set(stated) == {coffeejson.FORMAT_VERSION}


def test_the_payload_sample_prints_what_its_comments_say(
    capsys: pytest.CaptureFixture[str],
) -> None:
    samples = re.findall(r"^```python\n(.*?)^```", README, re.DOTALL | re.MULTILINE)
    [sample] = [code for code in samples if "encode_payload(doc)" in code]
    exec(compile(sample, "README.md", "exec"), {})
    printed = capsys.readouterr().out.splitlines()
    promised = re.findall(r"^print\(.*\)  # (\S+)…", sample, re.MULTILINE)
    assert len(promised) == len(printed) == 2
    for line, start in zip(printed, promised, strict=True):
        assert line.startswith(start), (line, start)
