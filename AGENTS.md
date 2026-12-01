# coffeejson-python

The CoffeeJSON codec for Python: the open JSON format for a coffee brew and the
coffee it was made from, <https://coffeejson.org>. It is a reference
implementation beside `@coffeejson/core` (TypeScript) and `coffeejson-swift`, and
it behaves as they do, down to the failure names. `README.md` shows the API and
the measured conformance; `NOTES.md` records each decision with its reason.

## Toolchain

`uv` for everything.

    uv sync
    uv run pytest -q
    uv run ruff check . && uv run ruff format --check .
    uv run mypy src

## Format rules the code keeps

- **Absence is the null.** Encoders drop `None` members at every depth.
- **The schema is a producer gate, never an import gate.** Decoding and
  `normalize` never validate. Unknown members and enum values are carried or
  mapped to the vocabulary's fallback, never rejected.
- **Gate on the major only.** A `1.7` document imports; a `2.0` does not.
- **Association is a byte-exact match** on `id`; linking members are emitted in
  NFC and compared without folding.
- **Units are identifiers** (`gram`, `celsius`), never symbols.
- **A `format: date` member naming no real day projects as `None`.**
- **The 8192-byte cap** is on the JSON document, enforced while inflating.
- **One payload form is chosen by the first decoded byte**, once. Never parse
  first and fall back.
- **`coffeejson.__all__` is the public surface**; submodule names are not.
- **No compatibility shims.** The package reads exactly the wire it defines.
- **`normalize` follows the specification repository's
  `packages/core/src/normalize.ts`**, rounding included. Where this code and the
  reference differ on purpose, `NOTES.md` says so.
- **Every closed set, failure name and label has one source**; tests compare it
  to the specification.
- **The vendored data in `src/coffeejson/data/` is changed only by copying from
  the specification**; a test fails on drift.

## Conformance

A change keeps every line of the README's Conformance table passing.

## Writing

American English. Public links only. A comment carries only a rejected
alternative and what breaks under it.
