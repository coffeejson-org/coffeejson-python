"""Locate the CoffeeJSON specification checkout the conformance suite reads.

The fixtures and the corpus are read from a checkout of the format's repository
(https://github.com/coffeejson-org/coffeejson), found through the
``COFFEEJSON_SPEC_DIR`` environment variable and defaulting to ``../coffeejson``
beside this repository. A missing checkout fails the run: a skipped conformance
test is a green run that proves nothing.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

from coffeejson import Issue

REPO_ROOT = Path(__file__).resolve().parents[1]


def _spec_dir() -> Path:
    configured = os.environ.get("COFFEEJSON_SPEC_DIR")
    path = Path(configured).expanduser() if configured else REPO_ROOT.parent / "coffeejson"
    return path.resolve()


SPEC_DIR = _spec_dir()

if not (SPEC_DIR / "fixtures" / "README.md").is_file():
    raise pytest.UsageError(
        f"no CoffeeJSON specification checkout at {SPEC_DIR}: clone "
        "https://github.com/coffeejson-org/coffeejson there, or point "
        "COFFEEJSON_SPEC_DIR at one"
    )


def json_files(relative: str) -> list[Path]:
    return sorted((SPEC_DIR / relative).glob("*.json"))


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def required(files: list[Path], relative: str) -> list[Path]:
    if not files:
        raise pytest.UsageError(f"no documents in {relative} of the checkout at {SPEC_DIR}")
    return files


def names(path: Path) -> str:
    return path.name


VALID_FIXTURES = required(json_files("fixtures/valid"), "fixtures/valid")
INVALID_FIXTURES = required(json_files("fixtures/invalid"), "fixtures/invalid")
CORPUS = required([p for p in json_files("recipes") if p.name != "catalog.json"], "recipes")
SCAN_VECTORS: list[dict[str, Any]] = load_json(
    SPEC_DIR / "fixtures" / "transport" / "scan-vectors.json"
)["vectors"]
REPAIR_VECTORS: list[dict[str, Any]] = load_json(
    SPEC_DIR / "fixtures" / "repair" / "repair-vectors.json"
)["vectors"]
WARNING_VECTORS: list[dict[str, Any]] = load_json(
    SPEC_DIR / "fixtures" / "warning" / "warning-vectors.json"
)["vectors"]


def pointer(path: Iterable[str | int]) -> str:
    """An issue's path as the JSON Pointer (RFC 6901) the warning vectors state."""
    return "".join("/" + str(s).replace("~", "~0").replace("/", "~1") for s in path)


def declared_reasons(readme: str) -> dict[str, str]:
    """The ``Fails on`` cell of every row of the ``## invalid/`` table, read as
    ``tools/check-fixture-reasons.mjs`` ``declaredReasons`` reads it."""
    lines = readme.split("\n")
    start = next((i for i, line in enumerate(lines) if line.strip() == "## invalid/"), None)
    if start is None:
        return {}
    end = next(
        (i for i in range(start + 1, len(lines)) if re.match(r"#{1,6} ", lines[i])),
        len(lines),
    )
    reasons: dict[str, str] = {}
    for line in lines[start + 1 : end]:
        m = re.match(r"\| `([^`]+\.json)` \| `([^`]+)` \|", line)
        if m:
            reasons[m.group(1)] = m.group(2)
    return reasons


def reason_matches(declared: str, issues: Iterable[Issue]) -> bool:
    """Whether some issue matches a ``Fails on`` token — ``keyword`` or
    ``keyword:leaf`` — as ``check-fixture-reasons.mjs`` ``reasonMatches`` rules."""
    keyword, _, leaf = declared.partition(":")
    return any(i.keyword == keyword and (leaf == "" or i.leaf == leaf) for i in issues)
