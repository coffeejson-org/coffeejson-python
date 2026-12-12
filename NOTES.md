# Notes

Decisions taken while building this package, one per line, with the reason.
The specification checkout is at tag `1.3`, commit `1c2ae95`. "The reference"
below means `packages/core/src/` in it.

## Decisions

### Packaging

- `authors` is "CoffeeJSON contributors", because the repository is published under the organization.
- Ruff's line length is 100, not 88, because the reference's derivations read better unbroken and the formatter keeps them consistent either way.
- The public surface is `coffeejson.__all__`, pinned to the README by a test, because a name that ships cannot be taken back; the association and unit helpers `normalize` uses live in private modules.
- tagpr opens a release pull request and tags when it merges; `CHANGELOG.md` stays written by hand and no GitHub Release is made, because GitHub's generated notes list pull requests and commits here go straight to `main`.
- A `coffeejson` console script points at the same `main` as `python -m coffeejson`, because it costs one line and is what a CLI user types.
- `.python-version` pins 3.15 for development only; `requires-python` stays `>=3.10` and mypy checks against 3.10.

### Decoding

- Base64 is decoded as WHATWG forgiving-base64 (`atob`), after removing ASCII whitespace and trailing `=`, the `-_` → `+/` translation and re-padding, because that is the reference's behavior and the format's rule: either alphabet and ASCII whitespace are read, trailing `=` is ignored, and any other character is `malformed_base64`. A decoder that discards unknown characters, as `base64.b64decode` does without `validate`, would accept the `stray-character` vector, so the characters are checked first.
- Bytes after a zlib stream's checksum are `damaged_compression`, mirroring the reference inflater ("trailing bytes mean a damaged payload").
- A byte-order mark at the start of an inflated payload is discarded before parsing, because the reference's `TextDecoder` discards it.
- JSON nested deeper than the interpreter's parser can hold (`RecursionError`) is `not_json`, because the decoder must not raise anything else; an ECMAScript parser would accept it. An 8192-byte share payload nests about 4000 deep: Python 3.12 and later parse that, older versions report `not_json` — a known divergence for documents no producer writes.
- An integer literal past Python's 4300-digit limit parses as a float, as every ECMAScript JSON parser reads it, instead of failing the parse.
- Scanned-text parsing approximates the WHATWG URL parser rather than using `urllib.parse.urlsplit`: it trims C0 controls and spaces, drops tabs and newlines, applies RFC 3986's scheme grammar, requires a non-empty host free of forbidden code points for http(s), reads a backslash as a slash in the authority only, and parses the query with `parse_qsl` (the `URLSearchParams` rules). `urlsplit` accepts and rejects differently (for example `http:example.org`). It is more lenient than the WHATWG parser on hosts and ports: a malformed IPv4 or IPv6 literal, a bad percent sequence or a lone surrogate in the host, each `not_a_url` there, is accepted, and an invalid port on another scheme is `not_http`. The host is never read, so a payload behind such a host decodes.
- `not_http`'s detail is the scheme with its colon (`javascript:`), as the reference reports `url.protocol`.

### Validation

- The schema's `pattern` keyword is compiled with ECMA-262 semantics (`$` matches only at the end, `\d` is ASCII, `\s` and `\S` are ECMAScript's whitespace set, which includes the no-break space and the byte-order mark), because Python's `re` accepts `"en\n"` as a language tag and Arabic-Indic digits as a date, which ajv rejects.
- jsonschema's `properties` keyword is overridden so a `false` subschema's error keeps the member name in its path; jsonschema drops it, and `false schema:water` could not otherwise match.
- `format: date` uses an ajv-formats-equivalent checker (a real proleptic Gregorian day, year 0000 included) instead of jsonschema's `date.fromisoformat`, which cannot represent year 0; `format: uri` calls `rfc3986-validator` directly, because jsonschema uses rfc3987 where that is installed and its parser raises; it also rejects a trailing newline, which the pattern's `$` lets through; a bare scheme such as `x:` is a URI by RFC 3986 and passes here, where ajv rejects it. Every other format is `Draft202012Validator.FORMAT_CHECKER`'s.
- `number` and `integer` hold no infinity or NaN, because ajv checks numbers strictly; an integer past the double range counts as infinite.
- The missing member of a `required` or `dependentRequired` error is recovered from jsonschema's message, because jsonschema reports one error per missing member but does not expose its name otherwise.
- ajv's wrapper errors for `if` (`failingKeyword`) and `propertyNames` are not synthesized, and `additionalProperties` is one issue per object rather than one per extra member; no `Fails on` token depends on these.
- `gear_registry_issues` stands beside `validate(strict=True)` rather than inside it, because the authoring schema accepts `brand` beside a registered id and the reference keeps the lookup apart; `validate --strict` on the command line runs both, as the reference's command does. The registry is an optional argument, where the reference requires it, because this package holds its own copy.
- The lookup's `Issue` has the keyword `registry`, the word the reference's command prints in that place.
- `load_schema()` returns a deep copy of a vendored schema, so callers can inspect it without mutating the validator's.

### Normalize

- Collections in the view are tuples, not lists, so the frozen dataclasses are immutable and hashable.
- The wire member `yield` is the field `yield_`, because `yield` is a Python keyword.
- `round1` reproduces ECMAScript's `Math.round` (half toward positive infinity), not Python's banker's `round`, because derived water is rounded and must agree with the reference (0.25 g at 1:1 is 0.3, not 0.2).
- Party names are trimmed with ECMAScript's whitespace set, not `str.strip()`'s, which differ on U+FEFF and U+001C-U+001F.
- A boolean is not a number, an integer past 2^53 reads as the nearest double, and one beyond the double range counts as non-finite, matching the reference's `typeof v === "number" && Number.isFinite(v)`.
- Extraction yield is computed in floats so an overflow is infinite and dropped, never an `OverflowError` from Python's exact integer division.
- `GEAR_LABELS` is the registry's labels alone, not a map keyed by language as the reference's is; `gear_labels_for` gives the map for a reader's language, and `gear_label` takes it as the reference does.
- `gear_labels_for("ja")` gives the registry's Japanese `names`, where the reference at this tag still answers with the labels, because the gear-registry chapter asks a consumer to show `names[<locale>].name` where the entry has one.
- The view keeps `brewer_label`, `grinder_label` and `basket_label` in the registry's labels, as the reference does; the document's Gear object is what a caller composes another language from.
- `convert_measurement` (from `units.ts`) is included because unit conversion is a consumer MUST; formatting and labels are not.

### Vocabularies

- The two open registries (`RECOMMENDED_ADDITION_TYPES`, `RECOMMENDED_PRODUCER_ROLES`) are read from the schema's `examples`, keeping the vendored schema the single source; the registry files they mirror are not vendored.

### Encoding

- `encode_payload` drops `None` member values at every depth, as `dumps` does, because "absence is the null" binds every emitter; a `None` inside an array is kept (as `null`) because dropping it would shift positional arrays such as localized steps.
- Integral floats are written as integers and other floats as ECMAScript's `Number.prototype.toString` spells them, so a document with numbers up to 2^53 and no null member or member name that is a whole number (the reference keeps the first and orders the second first) encodes to the same plain payload as the reference encoder (all 13 plain scan vectors reproduce byte for byte); the reference does not compress. Past 2^53 an integer, or an integral float below 1e21, keeps every digit, where the reference writes the shortest round-trip form; `dumps` keeps Python's float spelling (`1.5e-07`), which is JSON.
- A lone surrogate is written as a `\uXXXX` escape, as `JSON.stringify` does, so the output stays valid UTF-8; `NaN` and `Infinity` raise `ValueError`.
- `encode_payload` raises `ValueError` past 8192 bytes of JSON, which the reference does not check, because such a link is rejected by every conformant consumer. `encode_payload` and `dumps` raise `ValueError`, not `RecursionError`, on a document nested too deeply to write.
- Every writer raises `TypeError` for an object key that is not a string, because `json.dumps` writes `1` as `"1"` and an object holding both would carry the key twice.
- Compression uses zlib level 9, the smallest output, since the payload's length is the whole point of compressing.
- `dumps` defaults to two-space indentation and a trailing newline (the File binding is read by people); `indent=None` gives compact output. `dump` writes UTF-8 bytes to a binary file so the encoding cannot be the caller's locale.
- `share_url` does not validate `host`; it is the producer's own domain.

- No encoder writes a `label` beside a registered gear `id` that states none, though a producer should, because the reference encoder writes the document it is given and the two make the same payload.

### CLI

- `decode` prints the parsed document, as the reference's `decodePayload` returns it: nulls, member order and unnormalized ids stay, and only layout changes. A document nested past 500 levels is an error, since its indentation would dwarf it.
- `decode` treats input with a URL scheme as scanned text (the whole binding, scheme checks included) and anything else as a bare payload, since base64url never contains a colon.
- `decode` leaves a bare payload untrimmed, because `str.strip()` also removes U+0085 and the no-break space, which the payload rule refuses.
- `validate --strict` (authoring schema) and `encode --host` are here because a producer lints with the authoring schema and shares from its own domain.

### Tests

- Test modules import the spec location and the harness rules (`declared_reasons`, `reason_matches`) from `conftest.py`, so they are written once.
- The missing-checkout rule is itself tested by running pytest in a subprocess against a nonexistent `COFFEEJSON_SPEC_DIR`.
- CLI tests live in `test_transport.py`, beside the bindings the CLI exposes.
- The authoring-schema line includes the strict-only and strict-accepted probes the spec repository's harness runs, not only the typo probe.

## Run result

All checks pass: `uv run pytest -q` reports 916 passed, 0 failed, 0 skipped
on Python 3.15; `uv run ruff check .`, `uv run ruff format --check .`
and `uv run mypy src` (strict) are clean.

| Line (README § Conformance) | Pass / total |
| --- | --- |
| 1. valid fixtures validate | 50 / 50 |
| 2. invalid fixtures fail on their declared `Fails on` token | 62 / 62 |
| 2. invalid fixtures still decode (6 refused by the envelope with the right kind) | 62 / 62 |
| 3. corpus documents validate | 91 / 91 |
| 4. scan vectors | 43 / 43 |
| 5. transport round trips (19 document vectors × plain, compressed, `share_url`) | 57 / 57 |
| 6. byte-order-mark file | 1 / 1 |
| 7. authoring schema accepts valid fixtures and corpus, minus 4 exempt | 137 / 137 |
| 7. authoring schema rejects what the runtime accepts (typo probe + 4) | 5 / 5 |
| 7. gear registry lookup reports nothing on the same documents | 137 / 137 |
| 8. vendored data byte-identical | 3 / 3 |
| 9. closed sets equal the schema's enums | 16 / 16 |
| 10. normalize derivations | 75 / 75 |

Limits of this result:

- The corpus holds 91 documents: `recipes/` at `1c2ae95` has 92 JSON files, one of which is `catalog.json`, the index the spec repository's own harness also excludes.
- The suite passes on Python 3.10 through 3.15, and the `ci` workflow lists each; mypy checks the source against 3.10.
- The vendored files and `LICENSE` are copies; the byte-identity tests keep them in step.
