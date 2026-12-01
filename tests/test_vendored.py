"""Line 8 of README § Conformance: the vendored data is byte-identical to the
specification's, so drift is a failing test and never a silent fork."""

from __future__ import annotations

import pytest
from conftest import REPO_ROOT, SPEC_DIR

from coffeejson._data import (
    AUTHORING_SCHEMA_FILE,
    GEAR_REGISTRY_FILE,
    RUNTIME_SCHEMA_FILE,
    data_bytes,
)

VENDORED = {
    RUNTIME_SCHEMA_FILE: "docs/schema/coffeejson-1.0.schema.json",
    AUTHORING_SCHEMA_FILE: "docs/schema/coffeejson-1.0.authoring.schema.json",
    GEAR_REGISTRY_FILE: "registries/gear.json",
}


@pytest.mark.parametrize("vendored", VENDORED)
def test_vendored_file_is_byte_identical(vendored: str) -> None:
    assert data_bytes(vendored) == (SPEC_DIR / VENDORED[vendored]).read_bytes()


def test_license_matches_the_reference_package() -> None:
    upstream = SPEC_DIR / "packages" / "core" / "LICENSE"
    assert (REPO_ROOT / "LICENSE").read_bytes() == upstream.read_bytes()
