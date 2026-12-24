# coffeejson

The [CoffeeJSON](https://coffeejson.org) codec for Python.

CoffeeJSON is the open JSON format for a coffee brew and the coffee it was made
from. This package reads and writes it: it decodes share links, QR codes and
files, validates documents against the published schema, projects any document
onto a typed, read-only view, and encodes documents back into links and files.
It is a reference implementation beside `@coffeejson/core` (TypeScript) and
`coffeejson-swift`, and it behaves as they do, down to the failure names;
[`NOTES.md`](https://github.com/coffeejson-org/coffeejson-python/blob/main/NOTES.md)
lists the few places where it does not.

- Python 3.10 or later
- Runtime dependencies: `jsonschema` and `rfc3986-validator` (so `format: uri`
  is enforced). Everything else is the standard library.
- Fully typed (`py.typed`), checked with `mypy --strict`.

## Install

```sh
pip install coffeejson
# or
uv add coffeejson
```

## Decode

A share link carries the whole document in its `d` query parameter, plain or
zlib-compressed ([Transport § Encoding](https://coffeejson.org/docs/transport#encoding)).
`decode_scanned` takes whatever a QR scanner or link handler hands you and
accepts a link from any host:

```python
from coffeejson import DecodeError, decode_scanned

link = (
    "https://coffeejson.org/r?d=eyJjb2ZmZWVqc29uIjoiMS4wIiwicmVjaXBlcyI6W3sidGl0bGUiOiJF"
    "dmVyeWRheSBWNjAiLCJjb2ZmZWUiOnsidmFsdWUiOjE1LCJ1bml0IjoiZ3JhbSJ9LCJ3YXRlciI6eyJ2YWx1"
    "ZSI6MjUwLCJ1bml0IjoiZ3JhbSJ9fV19"
)
doc = decode_scanned(link)
print(doc["recipes"][0]["title"])  # Everyday V60

try:
    decode_scanned("Everyday V60 — 15 g / 250 g")
except DecodeError as e:
    print(e.kind)  # not_a_url
```

The other entry points share the same rules and the same failure names:

| Function | Reads |
| --- | --- |
| `decode_scanned(text)` | scanned or pasted text: requires an `http(s)` URL, reads the first `d` query item, never the fragment |
| `decode_payload(raw)` | the bare `d` value |
| `decode_document_text(text)` | the text of a file; one leading U+FEFF is discarded |
| `decode_document_bytes(data)` | the bytes of a file, `.json` or `.coffeejson`; strict UTF-8, one leading byte-order mark discarded |
| `check_envelope(value)` | already-parsed JSON, such as an HTTP body |

Each returns the document as a `dict` once it is past the envelope check: a JSON
object with a `coffeejson` version of major 1 and at least one object in `beans`
or in `recipes`. An element that is not an object does not count. A decode never
reads inside a recipe or a bean and never validates — the schema is a producer
gate, not an import gate.

## Validate

```python
from coffeejson import is_valid, validate

doc = {
    "coffeejson": "1.4",
    "recipes": [{"title": "Weekday V60", "coffee": {"value": 15, "unit": "g"}, "ratio": 16}],
}
print(is_valid(doc))  # False
for issue in validate(doc):
    # enum coffee.unit ('recipes', 0, 'coffee', 'unit')
    print(issue.keyword, issue.leaf, issue.path)
```

`validate` checks against the shipped runtime schema
(`https://coffeejson.org/schema/1.0`, JSON Schema 2020-12) with `format: uri` and
`format: date` enforced. Each `Issue` carries `keyword` (in the spelling the
format's own harness uses: a `false` subschema is `"false schema"`), `path`,
`leaf` (the member the issue fired on, owner-qualified when its name is generic,
such as `coffee.unit` or `author.name`) and `message`. Pass `strict=True` to lint
with the [authoring schema](https://coffeejson.org/schema/authoring/1.0), which
closes every object so a typo'd member fails loudly.

`ounce` is a weight, so `{"value": 32, "unit": "ounce"}` of water is valid and is
907 g. Write fluid ounces of water as `milliliter`, about 29.6 to the fluid ounce.

Neither schema lists gear ids. `gear_registry_issues` looks them up in the
[gear registry](https://coffeejson.org/docs/spec/06-vocabularies#gear-registry)
and reports `brand` or `model` beside an `id` the registry carries, since the
registry supplies both:

```python
from coffeejson import gear_registry_issues

doc = {
    "coffeejson": "1.4",
    "recipes": [
        {
            "title": "Weekday V60",
            "brewer": {"id": "hario-v60", "label": "Hario V60", "brand": "Hario"},
            "coffee": {"value": 15, "unit": "gram"},
            "ratio": 16,
        }
    ],
}
for issue in gear_registry_issues(doc):
    print(issue.keyword, issue.path)  # registry ('recipes', 0, 'brewer')
```

It reads the registry this release ships; pass a newer `gear.json`, parsed, as
the second argument. Like the authoring schema, it is a check for what you
write, never for what you import.

`document_warnings` reports what the format has a validator warn of and no schema
can state: `method: "espresso"` without `basis: "yield"`, a step's `to_water`
below an earlier one, a `finish_s` outside its `finish_window_s`, a window
whose `min` is above its `max`, an `id` that two elements of one collection
share, a `bean_ref` or `recipe_ref` that matches no `id`, and a localization
whose `steps` are not as many as the recipe's. Targets in grams and in
milliliters compare on one scale, at 1 mL to 1 g. The document stays valid:

```python
from coffeejson import document_warnings

doc = {
    "coffeejson": "1.4",
    "recipes": [
        {
            "title": "Pour-over",
            "coffee": {"value": 15, "unit": "gram"},
            "water": {"value": 225, "unit": "milliliter"},
            "steps": [
                {"to_water": {"value": 150, "unit": "milliliter"}},
                {"to_water": {"value": 100, "unit": "gram"}},
            ],
        }
    ],
}
for warning in document_warnings(doc):
    print(warning.keyword, warning.path)  # warning ('recipes', 0, 'steps', 1, 'to_water')
```

## Normalize

`normalize` projects any JSON value onto frozen dataclasses. It never raises and
never validates: what it cannot read it drops, and every derivation follows the
reference implementation. A document that breaks a producer rule is read as
[Versioning § Repairs](https://coffeejson.org/docs/spec/07-versioning#repairs)
says: a member of the wrong JSON type is ignored, a mass, brew water or a
pressure at or below 0 is absent, a number in a grind's `setting` is its text,
and text shown to a person that is empty or blank is absent. A recipe with no
title has a `title` of `None`, for which you show a placeholder of your own.

```python
from coffeejson import normalize

view = normalize(
    {
        "coffeejson": "1.4",
        "beans": [{"name": "Nano Challa", "roast_date": "2026-02-30"}],
        "recipes": [
            {
                "title": "Roaster's V60",
                "brewer": {"id": "hario-v60", "variant": "02"},
                "coffee": {"value": 20, "unit": "gram"},
                "ratio": 15,
                "steps": [
                    {"kind": "bloom", "to_water": {"value": 60, "unit": "gram"}},
                    {"kind": "wait"},
                    {"to_water": {"value": 300, "unit": "gram"}},
                ],
            }
        ],
    }
)
recipe = view.recipes[0]
print(recipe.water)  # Measurement(unit='gram', value=300.0, min=None, max=None) — from the ratio
print(recipe.brewer_label)  # Hario V60 02
print([s.pour_delta.value for s in recipe.steps if s.pour_delta])  # [60, 240]
print(recipe.bean.name)  # Nano Challa — the single bean, by co-location
print(view.beans[0].roast_date)  # None — February has no 30th
```

The view names gear by the registry's `label`. To name it in your reader's
language, compose the name from the document's own Gear object when you show it.
Where the registry has the name the maker publishes in that language you get
that, and the `label` otherwise:

```python
from coffeejson import gear_label, gear_labels_for

brewer = {"id": "hario-v60", "variant": "02"}
print(gear_label(brewer))  # Hario V60 02
print(gear_label(brewer, gear_labels_for("ja-JP")))  # V60透過ドリッパー 02
```

## Encode

```python
from coffeejson import dumps, encode_payload, share_url

doc = {
    "coffeejson": "1.4",
    "recipes": [
        {
            "title": "Everyday V60",
            "coffee": {"value": 15, "unit": "gram"},
            "water": {"value": 250, "unit": "gram"},
        }
    ],
}
print(share_url(doc))  # https://coffeejson.org/r?d=eN… (zlib-compressed by default)
print(encode_payload(doc))  # eyJjb2ZmZWVqc29uIjoiMS40Ii… (plain)
text = dumps(doc)  # the File binding: UTF-8 JSON, no byte-order mark
```

Encoding works on a copy: members whose value is `None` are dropped (absence is
the null), the linking members `id`, `bean_ref` and `recipe_ref` are written in
Unicode NFC so byte-exact association holds, and `encode_payload` spells numbers
up to 2^53 as the reference encoder spells them, so a document makes the same
plain payload as `@coffeejson/core`, with two exceptions: a null member, which that
encoder keeps, and a member name that is a whole number, which JavaScript orders
first. An integer past 2^53 keeps every digit. `share_url` compresses by default,
which that encoder does not.
`dumps` spells floats as Python does, such as `1.5e-07`. `encode_payload` refuses
a document past the 8192-byte cap, since every conformant consumer would reject
the link. Both refuse a document nested too deeply to write, and an object key
that is not a string. `dump(doc, fp)`
writes the same bytes to a binary file.

The package also vends every closed vocabulary the schema defines
(`BREW_METHODS`, `STEP_KINDS`, `PROCESSES`, `ROAST_LEVELS`, the unit sets, …),
the gear registry's names (`GEAR_LABELS`, `gear_labels_for`, `gear_label`), the
unit conversions (`convert_measurement`), and `FORMAT_VERSION`, `SUPPORTED_MAJOR`, `MEDIA_TYPE`
and `MAX_PAYLOAD_BYTES`.

## Public API

`coffeejson.__all__` is the public surface; submodule names are not, and may move.
It holds:

- Decode: `decode_scanned`, `decode_payload`, `decode_document_text`,
  `decode_document_bytes`, `check_envelope`, `DecodeError`, `DecodeErrorKind`,
  `DECODE_ERROR_KINDS`, `MAX_PAYLOAD_BYTES`
- Validate: `validate`, `is_valid`, `gear_registry_issues`,
  `document_warnings`, `load_schema`, `Issue`
- Normalize: `normalize`, `NormalizedDoc`, `NormalizedRecipe`, `NormalizedBean`,
  `NormalizedTasting`, `NormalizedStep`, `NormalizedGrind`, `NormalizedParty`,
  `NormalizedOriginItem`, `NormalizedAddition`, `NormalizedFilter`,
  `NormalizedFinishWindow`,
  `NormalizedGenerator`, `NormalizedPerceived`, `NormalizedMeasured`,
  `Measurement`
- Encode: `encode_payload`, `share_url`, `dumps`, `dump`
- Units and gear: `convert_measurement`, `UnitSystem`, `gear_label`,
  `gear_labels_for`, `GEAR_LABELS`
- Version: `FORMAT_VERSION`, `SUPPORTED_MAJOR`, `MEDIA_TYPE`
- Vocabularies: `BREW_METHODS`, `STEP_KINDS`, `DEFAULT_STEP_KIND`, `PROCESSES`,
  `ROAST_LEVELS`, `BEAN_FORMS`, `FILTER_MATERIALS`, `GRIND_SIZES`,
  `QUANTITY_BASES`, `DEFAULT_QUANTITY_BASIS`, `ORIGIN_TYPES`, `PARTY_TYPES`,
  `PREFERRED_EXTRACTIONS`, `MASS_UNITS`, `WATER_UNITS`, `TEMPERATURE_UNITS`,
  `PRESSURE_UNITS`, `ALTITUDE_UNITS`, `UNITS`, `RECOMMENDED_ADDITION_TYPES`,
  `RECOMMENDED_PRODUCER_ROLES`

## Command line

```sh
python -m coffeejson validate recipe.json [--strict]
python -m coffeejson decode 'https://coffeejson.org/r?d=…'
python -m coffeejson encode recipe.json [--compress] [--url] [--host apps.example]
```

`validate --strict` uses the authoring schema and reports what
`gear_registry_issues` does. Both print what `document_warnings` finds on stderr,
as `<file>: warning: <path>: <message>` with the path as a JSON Pointer, and a
warning does not change the exit status. A file that is no document prints
`error: <kind> (<detail>)`, such as `error: not_a_document (no "coffeejson" member)`,
and a version outside `MAJOR.MINOR`, such as `1.3.0`, is told how to write it. A
detail, a warning and the place of an issue are each printed on one line, with a
control character written as an escape.
`decode` prints the decoded document as indented JSON with its members, order,
`null`s and ids unchanged; only `encode` rewrites, as `dumps` does. Each command
exits 0 on success, 1 when the document or the file fails, and 2 on a usage error.

## Error vocabulary

`DecodeError.kind` is always one of `DECODE_ERROR_KINDS`, the twelve names the
[integration guide](https://coffeejson.org/docs/integration-guide) tabulates;
`DecodeError.detail` is optional prose that says what was found, such as the
parser's message for `not_json`, and its words can change between releases.

| `kind` | Meaning |
| --- | --- |
| `no_payload` | no `d` parameter, or an empty one |
| `malformed_base64` | characters outside the Base64 alphabet |
| `unrecognized_encoding` | the first decoded byte is neither `{` nor a zlib header |
| `damaged_compression` | a zlib stream that did not survive the wire |
| `too_large` | the JSON document is past 8192 bytes, plain or after inflating |
| `not_utf8` | the bytes are not UTF-8 text |
| `not_json` | text, but not JSON (`NaN` and `Infinity` are not JSON) |
| `not_a_document` | JSON, but not an object with a string `coffeejson` member |
| `unsupported_version` | a major other than 1, or a version outside the `MAJOR.MINOR` grammar |
| `empty_document` | neither `beans` nor `recipes` holds an object |
| `not_a_url` | scanned text that is not a URL at all |
| `not_http` | a URL of another scheme, such as `javascript:` or `data:` |

## Conformance

Measured against the specification repository at tag `1.4` (commit `4e684dd`),
with `uv run pytest -q` (1142 tests, all passing, none skipped):

| Line | What | Result |
| --- | --- | --- |
| 1 | every `fixtures/valid/*.json` validates | 53 / 53 |
| 2 | every `fixtures/invalid/*.json` fails on the `Fails on` token its `fixtures/README.md` row declares | 66 / 66 |
| 2 | …and still decodes, or is refused by the envelope check with the right kind (7 fixtures) | 66 / 66 |
| 3 | every `recipes/*.json` corpus document validates (`catalog.json` is the index, not a document) | 91 / 91 |
| 4 | every scan vector in `fixtures/transport/scan-vectors.json` decodes to its document or rejects with its `kind` | 44 / 44 |
| 5 | every `document` vector round-trips plain, compressed and through `share_url` | 57 / 57 (19 × 3) |
| 6 | `fixtures/transport/bom-prefixed-file.json` keeps its mark, decodes and validates | 1 / 1 |
| 7 | the authoring schema accepts every valid fixture and corpus document but the four runtime-leniency fixtures | 140 / 140 |
| 7 | …and rejects what the runtime schema accepts (a typo'd member, and four more probes) | 5 / 5 |
| 7 | the gear registry lookup reports nothing on the same documents | 140 / 140 |
| 8 | the vendored schemas and gear registry are byte-identical to the specification's | 3 / 3 |
| 9 | every closed set vended equals the schema's `enum` for its member, in order | 16 / 16 |
| 10 | `normalize` derivation tests | 153 / 153 |
| 11 | every repair vector in `fixtures/repair/repair-vectors.json` reads as the document it states, gives the extraction yields it states, or is refused for the reason it states | 34 / 34 |
| 12 | every warning vector in `fixtures/warning/warning-vectors.json` draws a warning at each place it names, and at no other | 28 / 28 |

The plain payloads of all 13 plain `document` vectors are also reproduced byte
for byte by `encode_payload`. Reproduce with:

```sh
git clone https://github.com/coffeejson-org/coffeejson ../coffeejson
git -C ../coffeejson checkout 1.4
uv run pytest -q
```

## Development

```sh
uv sync
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
uv run mypy src
```

The suite reads the fixtures and the corpus from a checkout of the
[specification repository](https://github.com/coffeejson-org/coffeejson), found
through `COFFEEJSON_SPEC_DIR` and defaulting to `../coffeejson` beside this
repository. Without a checkout, or with one whose fixtures or corpus are missing,
the run fails; it never skips. The schemas and
the gear registry under `src/coffeejson/data/` are vendored byte for byte from
that repository, and a test fails the moment they drift.

## License

Apache-2.0. The format itself — specification, schema, fixtures and
registries — is CC0.
