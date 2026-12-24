"""The share-URL and file bindings: lines 4, 5 and 6 of README § Conformance, and the
decoder's edges the scan vectors do not pin."""

from __future__ import annotations

import base64
import dataclasses
import io
import json
import os
import re
import subprocess
import sys
import unicodedata
import zlib
from typing import Any

import pytest
from conftest import SCAN_VECTORS, SPEC_DIR, load_json

from coffeejson import (
    DECODE_ERROR_KINDS,
    FORMAT_VERSION,
    MAX_PAYLOAD_BYTES,
    MEDIA_TYPE,
    SUPPORTED_MAJOR,
    DecodeError,
    check_envelope,
    decode_document_bytes,
    decode_document_text,
    decode_payload,
    decode_scanned,
    dump,
    dumps,
    encode_payload,
    normalize,
    share_url,
    validate,
)

DOCUMENT_VECTORS = [v for v in SCAN_VECTORS if v["expect"] == "document"]
BOM = chr(0xFEFF)


def _vector_id(vector: dict[str, Any]) -> str:
    return str(vector["name"])


def _ordered(doc: Any) -> str:
    # Equal and in the same member order, as the format's harness compares
    # with JSON.stringify.
    return json.dumps(doc, ensure_ascii=False)


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _payload_text(payload: str) -> str:
    return base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)).decode("utf-8")


def _kind(call: Any, *args: Any) -> str:
    with pytest.raises(DecodeError) as caught:
        call(*args)
    return caught.value.kind


# -- Line 4 ------------------------------------------------------------------


@pytest.mark.parametrize("vector", SCAN_VECTORS, ids=_vector_id)
def test_scan_vector(vector: dict[str, Any]) -> None:
    if vector["expect"] == "document":
        assert _ordered(decode_scanned(vector["input"])) == _ordered(vector["document"])
    else:
        assert vector["kind"] in DECODE_ERROR_KINDS
        assert _kind(decode_scanned, vector["input"]) == vector["kind"]


_MINIMAL = {"coffeejson": "1.1", "recipes": [{"title": "t"}]}


@pytest.mark.parametrize("whitespace", [" ", "\n", "\r\n", "\t", "\f"])
@pytest.mark.parametrize("at", [1, 2, 3, 4])
def test_ascii_whitespace_in_a_payload_is_ignored_wherever_it_falls(
    whitespace: str, at: int
) -> None:
    payload = encode_payload(_MINIMAL)
    assert decode_payload(payload[:at] + whitespace + payload[at:]) == _MINIMAL


def test_a_stray_character_in_a_payload_is_malformed_not_skipped() -> None:
    payload = encode_payload(_MINIMAL)
    assert _kind(decode_payload, f"{payload[:8]}.{payload[8:]}") == "malformed_base64"


def test_either_alphabet_reads_the_same_bytes() -> None:
    doc = {"coffeejson": "1.1", "recipes": [{"title": "Café ~ ¿V60?"}]}
    payload = encode_payload(doc)
    standard = payload.replace("-", "+").replace("_", "/")
    assert standard != payload
    assert decode_payload(standard) == doc
    assert decode_payload(standard + "=" * (-len(standard) % 4)) == doc


# -- Line 5 ------------------------------------------------------------------

ROUND_TRIPS = {
    "plain": lambda doc: decode_payload(encode_payload(doc)),
    "compressed": lambda doc: decode_payload(encode_payload(doc, compress=True)),
    "share_url": lambda doc: decode_scanned(share_url(doc)),
}


@pytest.mark.parametrize("form", ROUND_TRIPS)
@pytest.mark.parametrize("vector", DOCUMENT_VECTORS, ids=_vector_id)
def test_round_trip(vector: dict[str, Any], form: str) -> None:
    assert _ordered(ROUND_TRIPS[form](vector["document"])) == _ordered(vector["document"])


PLAIN_DOCUMENT_VECTORS = [
    v for v in DOCUMENT_VECTORS if re.search(r"[?&]d=eyJ[A-Za-z0-9_-]*=*(&|#|$)", v["input"])
]


@pytest.mark.parametrize("vector", PLAIN_DOCUMENT_VECTORS, ids=_vector_id)
def test_plain_encoding_matches_the_published_payload(vector: dict[str, Any]) -> None:
    # The same document makes the same link as the reference implementation's
    # JSON.stringify-based encoder.
    published = re.search(r"[?&]d=([^&#]*)", vector["input"])
    assert published is not None
    assert encode_payload(vector["document"]) == published.group(1).rstrip("=")


def test_share_url_shape() -> None:
    doc = DOCUMENT_VECTORS[0]["document"]
    assert share_url(doc).startswith("https://coffeejson.org/r?d=eN")
    assert share_url(doc, "apps.example", compress=False) == (
        f"https://apps.example/r?d={encode_payload(doc)}"
    )


# -- Line 6 ------------------------------------------------------------------


def test_bom_prefixed_file() -> None:
    data = (SPEC_DIR / "fixtures" / "transport" / "bom-prefixed-file.json").read_bytes()
    assert data.startswith(b"\xef\xbb\xbf")
    doc = decode_document_bytes(data)
    assert validate(doc) == []
    assert decode_document_text(data.decode("utf-8")) == doc


# -- The vocabulary and the constants ----------------------------------------


def test_error_kinds_match_the_integration_guide() -> None:
    guide = (SPEC_DIR / "docs" / "integration-guide.md").read_text("utf-8")
    table = re.findall(r"^\|[^|\n]+\|[^|\n]+\| `([a-z_0-9]+)` \| `\.[A-Za-z0-9]+` \|$", guide, re.M)
    assert tuple(table) == DECODE_ERROR_KINDS
    assert len(DECODE_ERROR_KINDS) == 12


def test_error_kinds_match_the_reference_implementation() -> None:
    source = (SPEC_DIR / "packages" / "core" / "src" / "codec.ts").read_text("utf-8")
    block = re.search(r"DECODE_ERROR_KINDS = \[(.*?)\] as const", source, re.DOTALL)
    assert block is not None
    assert tuple(re.findall(r'^\s*"([a-z_0-9]+)",', block.group(1), re.M)) == DECODE_ERROR_KINDS


def test_constants() -> None:
    assert FORMAT_VERSION == "1.4"
    assert SUPPORTED_MAJOR == "1"
    assert MEDIA_TYPE == "application/vnd.coffeejson+json"
    assert MAX_PAYLOAD_BYTES == 8192


# -- Decoding edges ----------------------------------------------------------

MINIMAL = {
    "coffeejson": "1.1",
    "recipes": [
        {
            "title": "x",
            "coffee": {"value": 15, "unit": "gram"},
            "water": {"value": 250, "unit": "gram"},
        }
    ],
}


def _json_of_length(n: int) -> bytes:
    head, tail = '{"coffeejson":"1.1","recipes":[{"title":"', '"}]}'
    return (head + "x" * (n - len(head) - len(tail)) + tail).encode("ascii")


def test_plain_cap_is_inclusive() -> None:
    assert decode_payload(_b64url(_json_of_length(MAX_PAYLOAD_BYTES)))["coffeejson"] == "1.1"
    assert _kind(decode_payload, _b64url(_json_of_length(MAX_PAYLOAD_BYTES + 1))) == "too_large"


def test_inflate_is_bounded_at_the_cap() -> None:
    at_cap = zlib.compress(_json_of_length(MAX_PAYLOAD_BYTES))
    past_cap = zlib.compress(_json_of_length(MAX_PAYLOAD_BYTES + 1))
    assert decode_payload(_b64url(at_cap))["coffeejson"] == "1.1"
    assert _kind(decode_payload, _b64url(past_cap)) == "too_large"
    bomb = zlib.compress(b"{" + b" " * 10_000_000 + b"}")
    assert _kind(decode_payload, _b64url(bomb)) == "too_large"


def test_every_zlib_window_size_dispatches() -> None:
    text = json.dumps(MINIMAL).encode("utf-8")
    for wbits in range(9, 16):
        packer = zlib.compressobj(wbits=wbits)
        stream = packer.compress(text) + packer.flush()
        assert stream[0] & 0x0F == 8
        assert decode_payload(_b64url(stream)) == MINIMAL


def test_damaged_streams() -> None:
    stream = zlib.compress(json.dumps(MINIMAL).encode("utf-8"))
    assert _kind(decode_payload, _b64url(stream[:-3])) == "damaged_compression"
    assert _kind(decode_payload, _b64url(stream + b"\x00")) == "damaged_compression"
    assert _kind(decode_payload, _b64url(stream[:2])) == "damaged_compression"


def test_preset_dictionary_is_not_a_payload_form() -> None:
    packer = zlib.compressobj(zdict=b'"coffeejson"')
    stream = packer.compress(json.dumps(MINIMAL).encode("utf-8")) + packer.flush()
    assert stream[1] & 0x20
    assert _kind(decode_payload, _b64url(stream)) == "unrecognized_encoding"


def test_base64_edges() -> None:
    assert _kind(decode_payload, "") == "no_payload"
    assert _kind(decode_payload, "a") == "malformed_base64"
    assert _kind(decode_payload, "eyJ9=x") == "malformed_base64"
    assert _kind(decode_payload, "AA") == "unrecognized_encoding"
    padded = base64.urlsafe_b64encode(json.dumps(MINIMAL).encode()).decode()
    assert decode_payload(padded) == MINIMAL


def test_only_json_is_json() -> None:
    nan_doc = '{"coffeejson":"1.1","recipes":[{"ratio":NaN}]}'
    assert _kind(decode_document_text, nan_doc) == "not_json"
    assert _kind(decode_payload, _b64url(nan_doc.encode())) == "not_json"
    assert _kind(decode_document_text, '{"coffeejson":"1.1","recipes":[Infinity]}') == "not_json"
    assert _kind(decode_payload, _b64url(zlib.compress(b""))) == "not_json"
    # Deep nesting decodes where the interpreter's parser can hold it and is
    # `not_json` where it cannot; it never escapes as anything but DecodeError.
    deep = b'{"coffeejson":"1.1","recipes":[{}],"x":' + b"[" * 4000 + b"]" * 4000 + b"}"
    assert len(deep) <= MAX_PAYLOAD_BYTES
    try:
        assert len(decode_payload(_b64url(deep))["recipes"]) == 1
    except DecodeError as e:
        assert e.kind == "not_json"
    assert _kind(decode_payload, _b64url(b"{" * 8000)) == "not_json"


def test_utf8_is_strict() -> None:
    assert _kind(decode_payload, _b64url(b'{"a":"\xed\xa0\x80"}')) == "not_utf8"
    assert _kind(decode_document_bytes, b'{"coffeejson":"1.1","t":"\xff"}') == "not_utf8"


def test_file_bindings_discard_one_byte_order_mark() -> None:
    text = json.dumps(MINIMAL)
    assert decode_document_text(BOM + text) == MINIMAL
    assert decode_document_bytes(b"\xef\xbb\xbf" + text.encode()) == MINIMAL
    assert _kind(decode_document_text, BOM + BOM + text) == "not_json"
    assert _kind(decode_document_bytes, b"") == "not_json"


@pytest.mark.parametrize(
    ("value", "kind"),
    [
        ([], "not_a_document"),
        ("1.1", "not_a_document"),
        ({"recipes": [{}]}, "not_a_document"),
        ({"coffeejson": 1.1, "recipes": [{}]}, "not_a_document"),
        ({"coffeejson": "2.0", "recipes": [{}]}, "unsupported_version"),
        ({"coffeejson": "1", "recipes": [{}]}, "unsupported_version"),
        ({"coffeejson": "01.0", "recipes": [{}]}, "unsupported_version"),
        ({"coffeejson": "1.0.0", "recipes": [{}]}, "unsupported_version"),
        ({"coffeejson": "v1.0", "recipes": [{}]}, "unsupported_version"),
        ({"coffeejson": "2.0"}, "unsupported_version"),
        ({"coffeejson": "1.1"}, "empty_document"),
        ({"coffeejson": "1.1", "beans": [], "recipes": []}, "empty_document"),
        ({"coffeejson": "1.1", "tastings": [{}]}, "empty_document"),
        ({"coffeejson": "1.1", "recipes": {"title": "x"}}, "empty_document"),
        ({"coffeejson": "1.1", "recipes": [17, None, "x", []]}, "empty_document"),
        ({"coffeejson": "1.1", "beans": [None], "recipes": ["Sunday V60"]}, "empty_document"),
    ],
)
def test_envelope_rejections(value: Any, kind: str) -> None:
    assert _kind(check_envelope, value) == kind


def test_a_collection_element_that_is_not_an_object_does_not_count() -> None:
    for doc in (
        {"coffeejson": "1.0", "recipes": [17, {"title": "t"}]},
        {"coffeejson": "1.0", "beans": [None, {"name": "b"}], "recipes": [17]},
        {"coffeejson": "1.0", "recipes": [17, {}]},
    ):
        assert check_envelope(doc) is doc
    assert _kind(decode_document_text, '{"coffeejson":"1.0","recipes":[17]}') == "empty_document"
    only_null = _b64url(b'{"coffeejson":"1.0","beans":[null]}')
    assert _kind(decode_payload, only_null) == "empty_document"


def _detail(call: Any, *args: Any) -> str | None:
    with pytest.raises(DecodeError) as caught:
        call(*args)
    return caught.value.detail


NOT_AN_OBJECT = "the JSON is not an object"
NO_VERSION = 'no "coffeejson" member'
VERSION_NOT_TEXT = '"coffeejson" is not a string'
NOTHING_CARRIED = 'neither "beans" nor "recipes" is an array that holds an object'


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ([{"title": "V60"}], NOT_AN_OBJECT),
        ("1.3", NOT_AN_OBJECT),
        ({"title": "V60"}, NO_VERSION),
        ({"coffeejson": 1.3}, VERSION_NOT_TEXT),
        ({"coffeejson": None}, VERSION_NOT_TEXT),
    ],
)
def test_not_a_document_says_which_of_three_things_it_found(value: Any, reason: str) -> None:
    assert _kind(check_envelope, value) == "not_a_document"
    assert _detail(check_envelope, value) == reason


@pytest.mark.parametrize(
    "rest",
    [{"recipe": {"title": "V60"}}, {"beans": [], "recipes": []}, {"recipes": [17]}],
    ids=["a-singular-recipe", "empty-arrays", "an-array-with-no-object"],
)
def test_empty_document_names_both_collections(rest: dict[str, Any]) -> None:
    value = {"coffeejson": "1.0", **rest}
    assert _kind(check_envelope, value) == "empty_document"
    assert _detail(check_envelope, value) == NOTHING_CARRIED


def test_an_unsupported_version_is_still_the_version_alone() -> None:
    assert _detail(check_envelope, {"coffeejson": "2.0", "recipes": [{}]}) == "2.0"


def test_a_refusal_s_reasons_are_the_reference_implementation_s() -> None:
    source = (SPEC_DIR / "packages" / "core" / "src" / "codec.ts").read_text("utf-8")
    for reason in (NOT_AN_OBJECT, NO_VERSION, VERSION_NOT_TEXT, NOTHING_CARRIED):
        assert json.dumps(reason) in source or f"'{reason}'" in source
    command = (SPEC_DIR / "packages" / "cli" / "src" / "cli.ts").read_text("utf-8")
    assert ": write the version as MAJOR.MINOR" in command


def test_envelope_gates_on_the_major_only() -> None:
    for version in ("1.0", "1.1", "1.7", "1.10"):
        doc = {"coffeejson": version, "beans": [{"no": "schema check here"}]}
        assert check_envelope(doc) is doc


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("", "not_a_url"),
        ("coffeejson.org/r?d=eyJ9", "not_a_url"),
        ("https://", "not_a_url"),
        ("https://exa mple.org/r?d=eyJ9", "not_a_url"),
        ("ftp://coffeejson.org/r?d=eyJ9", "not_http"),
        ("mailto:barista@example.org", "not_http"),
        ("https://coffeejson.org/r#d=eyJ9", "no_payload"),
        ("https://coffeejson.org/r?dd=eyJ9", "no_payload"),
    ],
)
def test_scanned_input_edges(text: str, kind: str) -> None:
    assert _kind(decode_scanned, text) == kind


def test_scanned_input_reads_the_first_d_and_tolerates_framing() -> None:
    payload = encode_payload(MINIMAL)
    assert decode_scanned(f"  HTTPS://Apps.Example:8443/r?d={payload}&d=garbage  ") == MINIMAL
    assert decode_scanned(f"https://[2001:db8::1]/r?d={payload}#d=garbage") == MINIMAL


HUGE_VERSION = {"coffeejson": "9" * 5000 + ".0", "recipes": [{}]}


def test_a_version_past_the_integer_conversion_limit_is_unsupported() -> None:
    assert _kind(check_envelope, HUGE_VERSION) == "unsupported_version"
    packed = zlib.compress(json.dumps(HUGE_VERSION).encode())
    assert _kind(decode_payload, _b64url(packed)) == "unsupported_version"


def test_a_port_past_the_integer_conversion_limit_is_not_a_url() -> None:
    assert _kind(decode_scanned, f"https://x:{'9' * 5000}/r?d=eyJ9") == "not_a_url"
    assert _kind(decode_scanned, "https://x:65536/r?d=eyJ9") == "not_a_url"
    payload = encode_payload(MINIMAL)
    assert decode_scanned(f"https://x:{'0' * 5000}443/r?d={payload}") == MINIMAL


def test_a_backslash_in_the_payload_is_malformed_not_a_slash() -> None:
    doc = {"coffeejson": "1.1", "recipes": [{"title": "???"}]}
    payload = encode_payload(doc)
    assert "_" in payload
    link = f"https://x/r?d={payload.replace('_', chr(92))}"
    assert _kind(decode_scanned, link) == "malformed_base64"


def test_a_backslash_still_ends_the_authority() -> None:
    payload = encode_payload(MINIMAL)
    assert decode_scanned(f"https:\\\\x\\r?d={payload}") == MINIMAL
    assert _kind(decode_scanned, f"https://x\\@y/r?e={payload}") == "no_payload"


# -- Encoding ----------------------------------------------------------------


class _PrefixedFloat(float):
    """A float subclass whose ``repr`` is not a number and survives ``abs``, as numpy's does."""

    def __abs__(self) -> float:
        return _PrefixedFloat(float.__abs__(self))

    def __repr__(self) -> str:
        return f"np.float64({float(self)})"


def test_a_float_subclass_is_spelled_as_its_number() -> None:
    doc = {"coffeejson": "1.1", "recipes": [{"v": _PrefixedFloat(1.25)}]}
    assert '"v":1.25' in _payload_text(encode_payload(doc))
    assert decode_payload(encode_payload(doc)) == doc


class _NamedInt(int):
    def __str__(self) -> str:
        return "named"


def test_an_int_subclass_is_spelled_as_its_number() -> None:
    doc = {"coffeejson": "1.1", "recipes": [{"v": _NamedInt(7)}]}
    assert '"v":7' in _payload_text(encode_payload(doc))


def _nested(depth: int) -> dict[str, Any]:
    value: Any = []
    for _ in range(depth):
        value = [value]
    return {"coffeejson": "1.1", "recipes": [{"title": value}]}


def test_a_document_nested_too_deeply_to_encode_is_a_value_error() -> None:
    doc = _nested(3000)
    for encode in (dumps, encode_payload, share_url):
        with pytest.raises(ValueError, match="nested"):
            encode(doc)


def test_linking_members_are_emitted_in_nfc_on_a_copy() -> None:
    decomposed = "Cafe" + chr(0x301)
    composed = unicodedata.normalize("NFC", decomposed)
    doc = {
        "coffeejson": "1.1",
        "beans": [{"id": decomposed, "name": decomposed}],
        "recipes": [{"title": decomposed, "bean_ref": decomposed, "id": decomposed}],
        "tastings": [{"recipe_ref": decomposed, "bean_ref": decomposed, "note": decomposed}],
    }
    for decoded in (decode_payload(encode_payload(doc)), json.loads(dumps(doc))):
        assert decoded["beans"][0] == {"id": composed, "name": decomposed}
        assert decoded["recipes"][0] == {"title": decomposed, "bean_ref": composed, "id": composed}
        assert decoded["tastings"][0]["recipe_ref"] == composed
        assert decoded["tastings"][0]["note"] == decomposed
    assert doc["beans"][0]["id"] == decomposed
    # A decomposed reference resolves once encoded, as it never would raw.
    assert normalize(decode_payload(encode_payload(doc))).recipes[0].bean is not None


def test_absence_is_the_null() -> None:
    doc = {"coffeejson": "1.1", "recipes": [{"title": "x", "notes": None, "grind": {"size": None}}]}
    expected = {"coffeejson": "1.1", "recipes": [{"title": "x", "grind": {}}]}
    assert json.loads(dumps(doc)) == expected
    assert _payload_text(encode_payload(doc)) == json.dumps(expected, separators=(",", ":"))


@pytest.mark.parametrize("key", [1, 1.5, True, None], ids=["int", "float", "bool", "none"])
def test_every_writer_refuses_a_key_that_is_not_a_string(key: Any) -> None:
    # `json.dumps` spells such a key as a string, which can repeat a key the object has.
    doc = {"coffeejson": "1.3", "beans": [{"ext": {"app.example": {key: "a", "1": "b"}}}]}
    out = io.BytesIO()
    message = f"^object keys must be strings, not {type(key).__name__}$"
    for write in (encode_payload, share_url, dumps, lambda d: dump(d, out)):
        with pytest.raises(TypeError, match=message):
            write(doc)
    assert out.getvalue() == b""


def test_numbers_are_spelled_as_ecmascript_spells_them() -> None:
    values = [15.0, 0.5, 1e-7, 1.5e-6, 0.000001, 123.456, 1e21, 2.5e22, -0.0, 7]
    doc = {"coffeejson": "1.1", "recipes": [{"title": "x", "v": values}]}
    text = _payload_text(encode_payload(doc))
    assert '"v":[15,0.5,1e-7,0.0000015,0.000001,123.456,1e+21,2.5e+22,0,7]' in text
    assert json.loads(text)["recipes"][0]["v"] == values


def test_lone_surrogates_are_escaped() -> None:
    doc = {"coffeejson": "1.1", "recipes": [{"title": "x" + chr(0xD800)}]}
    assert "\\ud800" in _payload_text(encode_payload(doc))
    assert "\\ud800" in dumps(doc)


@pytest.mark.parametrize(
    "value",
    [
        normalize({"coffeejson": "1.3", "recipes": [{"title": "x"}]}),
        dataclasses.asdict(normalize({"coffeejson": "1.3", "recipes": [{"title": "x"}]})),
        {},
        {"coffeejson": None, "recipes": []},
        {"coffeejson": 1.3, "recipes": []},
        [],
        "{}",
        None,
    ],
    ids=["view", "view-as-dict", "empty", "null", "number", "array", "text", "none"],
)
def test_a_value_that_is_not_a_document_is_refused_not_made_a_dead_link(value: Any) -> None:
    for encode in (encode_payload, share_url):
        with pytest.raises(TypeError, match="`coffeejson` version"):
            encode(value)


def test_encoder_refuses_a_payload_past_the_cap() -> None:
    doc = {"coffeejson": "1.1", "recipes": [{"title": "x" * MAX_PAYLOAD_BYTES}]}
    with pytest.raises(ValueError, match="8192"):
        encode_payload(doc, compress=True)


def test_file_binding_writes_utf8_without_a_byte_order_mark() -> None:
    doc = {"coffeejson": "1.1", "recipes": [{"title": "みんなの V60"}]}
    out = io.BytesIO()
    dump(doc, out)
    data = out.getvalue()
    assert not data.startswith(b"\xef\xbb\xbf")
    assert "みんなの".encode() in data
    assert data.endswith(b"}\n")
    assert decode_document_bytes(data) == doc
    assert dumps(doc, indent=None) == json.dumps(doc, ensure_ascii=False)


# -- The command line ---------------------------------------------------------


def test_cli_round_trip(tmp_path: Any, capsys: pytest.CaptureFixture[str]) -> None:
    from coffeejson.cli import main

    source = SPEC_DIR / "fixtures" / "valid" / "typical-pour-over.json"
    assert main(["validate", str(source)]) == 0
    assert main(["encode", str(source), "--compress", "--url"]) == 0
    link = capsys.readouterr().out.strip().splitlines()[-1]
    assert link.startswith("https://coffeejson.org/r?d=")
    assert main(["decode", link]) == 0
    assert json.loads(capsys.readouterr().out) == load_json(source)
    assert main(["encode", str(source)]) == 0
    payload = capsys.readouterr().out.strip()
    assert main(["decode", payload]) == 0
    assert json.loads(capsys.readouterr().out) == load_json(source)


def test_cli_failures(tmp_path: Any, capsys: pytest.CaptureFixture[str]) -> None:
    from coffeejson.cli import main

    invalid = SPEC_DIR / "fixtures" / "invalid" / "unknown-method.json"
    assert main(["validate", str(invalid)]) == 1
    assert "enum" in capsys.readouterr().out
    assert main(["validate", str(SPEC_DIR / "fixtures" / "invalid" / "no-collections.json")]) == 1
    assert "empty_document" in capsys.readouterr().err
    assert main(["decode", "javascript:alert(1)"]) == 1
    assert "not_http" in capsys.readouterr().err
    assert main(["validate", str(tmp_path / "missing.json")]) == 1


@pytest.mark.parametrize(
    ("text", "line"),
    [
        ('{ "title": "V60", "coffee": { "value": 15, "unit": "gram" } }', NO_VERSION),
        ('{ "coffeejson": 1.3, "recipes": [ { "title": "V60" } ] }', VERSION_NOT_TEXT),
        ('[ { "title": "V60" } ]', NOT_AN_OBJECT),
    ],
    ids=["no-envelope", "a-version-written-as-a-number", "a-list"],
)
def test_cli_says_what_makes_a_file_no_document(
    text: str, line: str, tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    from coffeejson.cli import main

    source = tmp_path / "x.json"
    source.write_text(text, encoding="utf-8")
    assert main(["validate", str(source)]) == 1
    printed = capsys.readouterr()
    assert (printed.out, printed.err) == ("", f"error: not_a_document ({line})\n")


def test_cli_says_why_a_document_is_empty_and_where_json_breaks(
    tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    from coffeejson.cli import main

    source = tmp_path / "x.json"
    source.write_text('{ "coffeejson": "1.3", "recipe": { "title": "V60" } }', encoding="utf-8")
    assert main(["validate", str(source)]) == 1
    printed = capsys.readouterr()
    assert (printed.out, printed.err) == ("", f"error: empty_document ({NOTHING_CARRIED})\n")
    source.write_text('{ "coffeejson": "1.3", "recipes": [ { "title": "V60" }, ] }', "utf-8")
    assert main(["validate", str(source)]) == 1
    assert re.fullmatch(r"error: not_json \(.+\)\n", capsys.readouterr().err)


@pytest.mark.parametrize(
    ("version", "reason"),
    [
        ("1.3.0", "1.3.0: write the version as MAJOR.MINOR"),
        ("v1.3", "v1.3: write the version as MAJOR.MINOR"),
        ("", ": write the version as MAJOR.MINOR"),
        ("2.0", "2.0"),
    ],
    ids=["a-patch-number", "a-prefix", "empty", "a-major-it-does-not-read"],
)
def test_cli_says_how_to_write_a_version_outside_major_minor(
    version: str, reason: str, tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    from coffeejson.cli import main

    source = tmp_path / "x.json"
    source.write_text(json.dumps({"coffeejson": version, "recipes": [{}]}), encoding="utf-8")
    assert main(["validate", str(source)]) == 1
    printed = capsys.readouterr()
    assert (printed.out, printed.err) == ("", f"error: unsupported_version ({reason})\n")


def test_cli_keeps_a_reason_on_one_line_whatever_the_file_holds(
    tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    from coffeejson.cli import main

    source = tmp_path / "x.json"
    source.write_text('{ "coffeejson": "1.3\\n\\u001b[2J\\u009bx\\u2028" }', encoding="utf-8")
    assert main(["validate", str(source)]) == 1
    err = capsys.readouterr().err
    assert err == (
        "error: unsupported_version "
        "(1.3\\u000a\\u001b[2J\\u009bx\\u2028: write the version as MAJOR.MINOR)\n"
    )


def test_cli_keeps_an_issue_on_one_line_whatever_key_the_file_holds(
    tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    from coffeejson.cli import main

    recipe = {**MINIMAL["recipes"][0], "lang": "ja"}
    doc = {"coffeejson": "1.2", "recipes": [recipe]}
    recipe["localizations"] = {"x\n\u001b[2Jy": {"title": 5}}
    source = tmp_path / "x.json"
    source.write_text(json.dumps(doc), encoding="utf-8")
    assert main(["validate", str(source)]) == 1
    out = capsys.readouterr().out
    assert "\u001b" not in out
    assert [line.partition(":")[0] for line in out.splitlines()] == [
        "/recipes/0/localizations",
        "/recipes/0/localizations/x\\u000a\\u001b[2Jy/title",
    ]


def test_cli_validate_strict_reports_what_the_registry_supplies(
    tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    from coffeejson.cli import main

    doc = load_json(SPEC_DIR / "fixtures" / "valid" / "typical-pour-over.json")
    doc["recipes"][0]["brewer"] = {"id": "hario-v60", "brand": "Hario"}
    source = tmp_path / "doc.json"
    source.write_text(dumps(doc), encoding="utf-8")
    assert main(["validate", str(source)]) == 0
    capsys.readouterr()
    assert main(["validate", "--strict", str(source)]) == 1
    printed = capsys.readouterr()
    assert printed.out == (
        "/recipes/0/brewer: registry: brand and model belong to gear the registry lacks, "
        'and the registry supplies them for "hario-v60"\n'
    )
    assert printed.err == f"{source}: 1 issue(s)\n"


def test_cli_validate_prints_an_issue_that_two_rules_find_once(
    tmp_path: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    from coffeejson.cli import main

    doc = load_json(SPEC_DIR / "fixtures" / "valid" / "typical-pour-over.json")
    # A second bean brings in the authoring rule that each recipe names its own.
    doc["beans"] = [{"id": "a", "name": "Nano Challa"}, {"id": "b", "name": "Chelbesa"}]
    doc["recipes"][0]["bean_ref"] = "a"
    doc["recipes"].insert(0, 17)
    source = tmp_path / "doc.json"
    source.write_text(json.dumps(doc), encoding="utf-8")
    assert main(["validate", "--strict", str(source)]) == 1
    printed = capsys.readouterr()
    assert printed.out == "/recipes/0: type: 17 is not of type 'object'\n"
    assert printed.err == f"{source}: 1 issue(s)\n"


def test_cli_reads_either_file_extension(tmp_path: Any, capsys: pytest.CaptureFixture[str]) -> None:
    from coffeejson.cli import main

    data = (SPEC_DIR / "fixtures" / "valid" / "typical-pour-over.json").read_bytes()
    encoded = []
    for name in ("doc.json", "doc.coffeejson"):
        (tmp_path / name).write_bytes(data)
        assert main(["validate", "--strict", str(tmp_path / name)]) == 0
        capsys.readouterr()
        assert main(["encode", str(tmp_path / name)]) == 0
        encoded.append(capsys.readouterr().out)
    assert encoded[0] == encoded[1]


def test_cli_decode_ignores_ascii_whitespace_only(capsys: pytest.CaptureFixture[str]) -> None:
    from coffeejson.cli import main

    payload = _b64url(b'{"coffeejson":"1.3","beans":[{}]}')
    assert main(["decode", f" \t{payload}\n"]) == 0
    capsys.readouterr()
    for mark in ("\u0085", "\u00a0", "\ufeff"):
        assert main(["decode", f"{mark}{payload}"]) == 1
        assert "malformed_base64" in capsys.readouterr().err


def _run_cli(*args: str, encoding: str = "utf-8") -> subprocess.CompletedProcess[bytes]:
    env = {**os.environ, "PYTHONIOENCODING": encoding, "PYTHONUTF8": "0"}
    return subprocess.run(
        [sys.executable, "-m", "coffeejson", *args], env=env, capture_output=True, check=False
    )


def _decode_payload_of(text: str, encoding: str = "utf-8") -> subprocess.CompletedProcess[bytes]:
    return _run_cli("decode", _b64url(text.encode()), encoding=encoding)


@pytest.mark.parametrize("encoding", ["cp1252", "ascii", "utf-8"])
def test_cli_decode_writes_utf8_whatever_the_stream_encoding(encoding: str) -> None:
    run = _decode_payload_of(
        '{"coffeejson":"1.1","recipes":[{"title":"みんなの V60"}]}', encoding=encoding
    )
    assert (run.returncode, run.stderr) == (0, b"")
    assert json.loads(run.stdout.decode("utf-8"))["recipes"][0]["title"] == "みんなの V60"


def test_cli_decode_escapes_a_lone_surrogate() -> None:
    run = _decode_payload_of('{"coffeejson":"1.1","recipes":[{"title":"\\ud800"}]}')
    assert (run.returncode, run.stderr) == (0, b"")
    assert b"\\ud800" in run.stdout


@pytest.mark.parametrize(
    "document",
    [
        '{"coffeejson":"1.1","recipes":[{"ratio":1e999}]}',
        json.dumps(HUGE_VERSION),
        '{"coffeejson":"1.1","recipes":[{"title":' + "[" * 3000 + "]" * 3000 + "}]}",
    ],
    ids=["infinite-number", "huge-version", "deep-array"],
)
def test_cli_decode_reports_a_hostile_document_in_one_line(document: str) -> None:
    run = _run_cli("decode", _b64url(document.encode()))
    assert run.returncode == 1
    assert run.stdout == b""
    assert run.stderr.startswith(b"error: ")
    assert run.stderr.count(b"\n") == 1


def test_cli_usage_errors_exit_2() -> None:
    assert _run_cli("nonsense").returncode == 2


def test_cli_decode_prints_the_document_as_it_decoded() -> None:
    recipe_text = '{"id":"Cafe\\u0301","title":"x","notes":null,"ratio":15.0}'
    run = _decode_payload_of(f'{{"coffeejson":"1.1","recipes":[{recipe_text}]}}')
    assert (run.returncode, run.stderr) == (0, b"")
    printed = run.stdout.decode("utf-8")
    recipe = json.loads(printed)["recipes"][0]
    assert list(recipe) == ["id", "title", "notes", "ratio"]
    assert recipe["id"] == "Cafe" + chr(0x301)  # not composed, as `dumps` would compose it
    assert recipe["notes"] is None
    assert '"ratio": 15.0' in printed


def test_cli_decode_prints_a_document_nested_below_the_limit() -> None:
    run = _decode_payload_of(json.dumps(_nested(450)))
    assert (run.returncode, run.stderr) == (0, b"")
    assert json.loads(run.stdout) == _nested(450)
