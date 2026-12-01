"""Package data: the vendored schemas and the gear registry, read once."""

from __future__ import annotations

import json
from functools import cache
from importlib.resources import files
from typing import Any

RUNTIME_SCHEMA_FILE = "coffeejson-1.0.schema.json"
AUTHORING_SCHEMA_FILE = "coffeejson-1.0.authoring.schema.json"
GEAR_REGISTRY_FILE = "gear.json"


def data_bytes(name: str) -> bytes:
    """The bytes of one vendored file, exactly as shipped."""
    return files("coffeejson").joinpath("data").joinpath(name).read_bytes()


@cache
def _parsed(name: str) -> Any:
    return json.loads(data_bytes(name).decode("utf-8"))


def data_json(name: str) -> Any:
    """One vendored file, parsed. Shared; callers must not mutate it."""
    return _parsed(name)
