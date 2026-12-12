# Changelog

All notable changes to this package are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the package
follows [Semantic Versioning](https://semver.org/) independently of the
format's own version.

## [0.3.0] - 2026-12-11

Built for CoffeeJSON 1.3. Every 1.x document still reads.

### Added

- `gear_labels_for(lang)` gives the gear names to show a reader of a language:
  the name the maker publishes in it where the registry has one, else the
  label. `ja-JP` narrows to `ja`. Pass the result to `gear_label`.
- `gear_registry_issues(document)` reports `brand` or `model` beside a gear
  `id` the registry carries, as `Issue`s with the keyword `registry`. A newer
  `gear.json`, parsed, can be passed as the second argument.

### Changed

- `FORMAT_VERSION` is `"1.3"`, and the vendored schemas and gear registry are
  the 1.3 release's.
- `validate(document, strict=True)` and `is_valid(document, strict=True)` no
  longer reject `brand` or `model` beside a registered gear `id`, because the
  1.3 authoring schema lists no gear ids. Call `gear_registry_issues` for that
  check. `python -m coffeejson validate --strict` runs both, and reports it
  with the keyword `registry` where it was `not`.

### Fixed

- `dumps` and `dump` raise `TypeError` for an object key that is not a string,
  as `encode_payload` and `share_url` do. They wrote an integer key `1` as
  `"1"`, so an object holding both `1` and `"1"` came out with the key twice.

## [0.2.0] - 2026-12-01

Built for CoffeeJSON 1.2. Every 1.x document still reads.

### Changed

- `FORMAT_VERSION` is `"1.2"`, and the vendored schemas are the 1.2 release's.
  No validation result changes.

### Fixed

- `python -m coffeejson decode` refuses a bare payload that holds U+0085 or a
  no-break space as `malformed_base64`, as the library does.

## [0.1.0] - 2026-12-01

The first release, reading and writing CoffeeJSON 1.1.

### Added

- Decoding of the share-URL and file bindings as
  [Transport § Encoding](https://coffeejson.org/docs/transport#encoding) and
  § Compression state them: `decode_scanned`, `decode_payload`,
  `decode_document_text`, `decode_document_bytes` and `check_envelope`, raising
  `DecodeError` with one of the twelve `DECODE_ERROR_KINDS`. The first decoded
  byte selects plain JSON or zlib once; zlib output is bounded at the 8192-byte
  cap while inflating. A payload may use either Base64 alphabet and carry ASCII
  whitespace and any trailing `=`, which are removed before the payload is
  read; any other character is `malformed_base64`.
- Validation against the vendored runtime schema (`validate`, `is_valid`), and
  against the authoring schema with `strict=True`, reporting `Issue`s with the
  keyword, instance path and leaf the format's own harness uses, and a message
  from jsonschema.
  A recipe title, or a localized title, of whitespace alone is rejected.
- `normalize`: a total projection of any JSON value onto frozen dataclasses,
  with the reference implementation's derivations — `is_espresso` (an absent
  `basis` is `water`, only an unrecognized one is derived from the quantities
  present, and `method` never decides), ratio, water from ratio, per-pour deltas, extraction yield, association by
  `bean_ref` / `recipe_ref` and co-location, calendar-day checks and gear
  labels from the registry. A measurement in a unit outside the Units
  vocabulary reads as absent, as the
  [Measurement object](https://coffeejson.org/docs/spec/03-recipe#measurement-object)
  rules require of a consumer.
- Encoding: `encode_payload`, `share_url`, `dumps` and `dump`, dropping `None`
  members and writing the linking members in NFC.
- Every closed vocabulary the schema defines, read from the vendored schema;
  the gear registry's labels; `convert_measurement`; `FORMAT_VERSION`,
  `SUPPORTED_MAJOR`, `MEDIA_TYPE` and `MAX_PAYLOAD_BYTES`.
- `python -m coffeejson validate | decode | encode`.
