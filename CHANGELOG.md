# Changelog

All notable changes to this package are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the package
follows [Semantic Versioning](https://semver.org/) independently of the
format's own version.

## [0.4.1] - 2026-12-25

### Changed

- The `document_warnings` message for `method: "espresso"` without
  `basis: "yield"` ends with what to do: set the basis, give the yield, and
  remove `water` and `ratio`. Without it, adding the `ratio` that `validate`
  asks for made a valid recipe that reads its yield as brew water.
- The README says that `ounce` is a weight, and how to write fluid ounces of
  water.

## [0.4.0] - 2026-12-24

Built for CoffeeJSON 1.4. Every 1.x document still reads.

### Added

- `document_warnings(document)` reports what the format has a validator warn of
  and no schema can state, as `Issue`s with the keyword `warning`:
  `method: "espresso"` without `basis: "yield"`, a step's `to_water` below an
  earlier one, a `finish_s` outside its `finish_window_s`, a window whose
  `min` is above its `max`, an `id` that two elements of one collection share,
  a `bean_ref` or `recipe_ref` that matches no `id`, and a localization whose
  `steps` are not as many as the recipe's. Targets in grams and in milliliters
  compare on one scale. `python -m coffeejson validate` prints them on stderr
  with each place as a JSON Pointer, and they change neither the result line
  nor the exit status. Where it warns is pinned by
  `fixtures/warning/warning-vectors.json` in the format's repository.
- `NormalizedRecipe.finish_window_s` carries a whole brew's time that its source
  prints as a window, with `min` and `max` in seconds. Format 1.4 defines the
  member, and the schemas this package ships define it too.
- `NormalizedRecipe.ratio_derived` is true when `ratio` comes from a window's
  midpoint, so a surface that shows it can mark it.

### Changed

- `normalize` counts brew water in `milliliter` as 1 g to the milliliter, as
  format 1.4 defines. A recipe of 15 g of coffee and 225 mL of
  water has a `ratio` of 15, where it had none. A `ratio` stated beside such
  water is read as one beside a mass, so the measurements decide it. A step's
  `pour_delta` is given from a target in grams to one in milliliters and back.
  `water` and `to_water` keep the unit the document states, and
  `convert_measurement` shows a volume as written in every unit system. A dose,
  a yield or an addition in `milliliter` still derives nothing.
- `normalize` reads a document that breaks a producer rule as format 1.4 says
  a consumer reads it
  ([Versioning § Repairs](https://coffeejson.org/docs/spec/07-versioning#repairs)).
  `fixtures/repair/repair-vectors.json` in the format's repository pins these
  readings:
  - A mass, a quantity of brew water or a pressure reads as absent where its
    `value`, or with no `value` its `min` or `max`, is 0 or below: `coffee`,
    `water`, `yield`, `pressure`, a step's `to_water`, an addition's `amount`
    and a tasting's `measured.yield`. A step whose target is 0 keeps its place
    with no target, and the next pour counts from the target before it.
  - A `value` beside `min` or `max` reads as the value alone: the
    `Measurement` that `normalize` gives holds no bounds beside a `value`.
  - A number in a grind's `setting` reads as its text, as a plain decimal:
    `22` and `22.0` as `"22"`, and `6.5` as `"6.5"`. It read as absent.
  - Text shown to a person that is empty or whitespace alone reads as absent,
    and a list of such text drops the blank entries. It was carried as written.
    A step with a blank `label` gives its `instruction` as its `text`, a recipe
    with a blank `title` has a `title` of `None`, and `gear_label` falls back to
    the next name a Gear object has, where a blank `label`, `brand`, `model` or
    `variant` stood in the name. `id`, `bean_ref` and `recipe_ref` are compared
    as written.
- A tasting's `extraction_yield` takes the recipe's `yield` only where
  `measured` has no `yield` member. One that is there and cannot be used, such
  as a mass in an unknown unit, text or `null`, gives `None`, where the recipe's
  target stood in for it.
- `FORMAT_VERSION` is `"1.4"`, and the vendored schemas are the 1.4 release's.
  `validate` and `is_valid` now reject `custom` gear whose `label` is empty or
  whitespace alone.
- A collection element that is not an object is ignored and does not count, as
  the format now reads one. `check_envelope`, and with it every decode
  function, raises `empty_document` for `{"recipes": [17]}`, where it decoded
  and `normalize` gave nothing to show.
- `DecodeError.detail` says what was found for `not_a_document` (the JSON is
  not an object, it has no `coffeejson` member, or that member is not a string)
  and for `empty_document`, and `python -m coffeejson` prints it after the
  kind. No kind changes.
- `python -m coffeejson` says how to write a version that is outside
  `MAJOR.MINOR`, such as one with a patch number. It prints a detail, a warning
  and the place of an issue on one line each, with a control character written
  as an escape, because each can quote the file. A version, or the place of an
  issue, that held a line break printed on two lines.

### Fixed

- `normalize` keeps an addition's `type`, `temperature` and `note`. It kept the
  amount and whether it was ice, and the format says a reader shows the rest.
- `normalize` ignores `water` on a yield-basis recipe, as the format says a
  reader does.
- `encode_payload` and `share_url` raise `TypeError` for a value with no
  `coffeejson` version, such as `normalize`'s view turned into a `dict`. They
  gave a link that every reader refuses.
- `python -m coffeejson validate --strict` prints and counts an issue once. In a
  document with two beans or more it gave a recipe that is not an object twice,
  because two rules of the authoring schema find it.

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
