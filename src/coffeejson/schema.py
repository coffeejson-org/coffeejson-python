"""Validation against the shipped JSON Schemas — the producer gate.

The runtime schema (``https://coffeejson.org/schema/1.0``) is what a producer
lints its output with, and it is never an import gate: it rejects vocabulary
values a newer minor may define
(https://coffeejson.org/docs/spec/07-versioning#the-published-schema). The
authoring schema is its strict variant, which closes every object.

Issues are reported the way the format's own harness reports them (ajv,
``allErrors``): keywords in ajv's spelling, every branch of a failed ``anyOf``
beside the composite, one ``required`` issue per missing member, and a ``leaf``
naming the member the issue fired on.
"""

from __future__ import annotations

import copy
import math
import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker, ValidationError, validators
from jsonschema.protocols import Validator
from rfc3986_validator import validate_rfc3986  # type: ignore[import-untyped]

from ._data import AUTHORING_SCHEMA_FILE, RUNTIME_SCHEMA_FILE, data_json
from ._readers import _JS_WHITESPACE, names_real_day

GENERIC_LEAVES: frozenset[str] = frozenset(
    {"value", "min", "max", "unit", "name", "id", "url", "type", "label", "role", "title"}
)
"""Member names common enough that a bare one would be ambiguous, so a leaf
naming one is qualified with its owner (``author.name``, ``roaster.name``)."""

_ALL_DIGITS = re.compile(r"[0-9]+")


@dataclass(frozen=True)
class Issue:
    """One schema violation."""

    keyword: str
    """The JSON Schema keyword, in ajv's spelling (a ``false`` subschema is
    ``"false schema"``)."""
    path: tuple[str | int, ...]
    """The instance path: member names and array indices from the root."""
    leaf: str
    """The member the issue fired on, owner-qualified when its name is generic;
    for ``required`` and ``dependentRequired``, the missing member."""
    message: str


def load_schema(*, strict: bool = False) -> dict[str, Any]:
    """A fresh copy of the vendored runtime schema, or the authoring schema
    when ``strict`` is true."""
    name = AUTHORING_SCHEMA_FILE if strict else RUNTIME_SCHEMA_FILE
    result: dict[str, Any] = copy.deepcopy(data_json(name))
    return result


_ECMA_SPACE = "".join(f"\\u{ord(ch):04x}" for ch in _JS_WHITESPACE)


@cache
def _ecma_regex(pattern: str) -> re.Pattern[str]:
    """Compile a schema ``pattern`` with ECMA-262 semantics where Python's
    differ: ``\\d`` is ASCII only, ``\\s`` and ``\\S`` are ECMAScript's whitespace
    set (``re.ASCII`` leaves out the no-break space and the byte-order mark), and
    ``$`` matches only at the very end (in Python it also matches before a
    trailing newline)."""
    out: list[str] = []
    i = 0
    in_class = False
    while i < len(pattern):
        c = pattern[i]
        if c == "\\":
            escape = pattern[i : i + 2]
            if escape == "\\s":
                out.append(_ECMA_SPACE if in_class else f"[{_ECMA_SPACE}]")
            elif escape == "\\S" and not in_class:
                out.append(f"[^{_ECMA_SPACE}]")
            else:
                out.append(escape)
            i += 2
            continue
        if in_class:
            in_class = c != "]"
        elif c == "[":
            in_class = True
        elif c == "$":
            c = r"\Z"
        out.append(c)
        i += 1
    return re.compile("".join(out), re.ASCII)


def _pattern(
    validator: Any, pattern: str, instance: object, schema: Mapping[str, Any]
) -> Iterator[ValidationError]:
    if isinstance(instance, str) and not _ecma_regex(pattern).search(instance):
        yield ValidationError(f"{instance!r} does not match {pattern!r}")


def _properties(
    validator: Any,
    properties: Mapping[str, Any],
    instance: object,
    schema: Mapping[str, Any],
) -> Iterator[ValidationError]:
    # As jsonschema's own, except that a `false` subschema keeps the member's
    # name in the instance path, where ajv reports it.
    if not isinstance(instance, dict):
        return
    for name, subschema in properties.items():
        if name not in instance:
            continue
        if subschema is False:
            yield ValidationError(
                f"False schema does not allow {instance[name]!r}",
                validator=None,  # type: ignore[arg-type]
                validator_value=None,
                instance=instance[name],
                schema=False,
                path=[name],
                schema_path=[name],
            )
        else:
            yield from validator.descend(instance[name], subschema, path=name, schema_path=name)


def _format_checker() -> FormatChecker:
    checker = FormatChecker(formats=())
    checker.checkers = dict(Draft202012Validator.FORMAT_CHECKER.checkers)
    # `date` as ajv-formats checks it: YYYY-MM-DD naming a real proleptic
    # Gregorian day, year 0000 included.
    checker.checks("date")(
        lambda instance: not isinstance(instance, str) or names_real_day(instance)
    )
    # Not jsonschema's own `uri`, which is rfc3987's parser where that package is
    # installed: it raises on a malformed URI, and a verdict would depend on the
    # environment. The pattern's `$` also matches before a trailing newline.
    checker.checks("uri")(
        lambda instance: (
            not isinstance(instance, str)
            or (not instance.endswith("\n") and bool(validate_rfc3986(instance, rule="URI")))
        )
    )
    return checker


def _is_finite(instance: Any) -> bool:
    try:
        return math.isfinite(instance)
    except OverflowError:  # an integer past the double range reads as infinite
        return False


def _finite_type(name: str) -> Callable[[Any, Any], bool]:
    base = Draft202012Validator.TYPE_CHECKER
    return lambda _, instance: base.is_type(instance, name) and _is_finite(instance)


# ajv checks `number` and `integer` with strict numbers, so neither holds an infinity.
_TYPE_CHECKER = Draft202012Validator.TYPE_CHECKER.redefine_many(
    {name: _finite_type(name) for name in ("number", "integer")}
)

_CoffeeJSONValidator: Any = validators.extend(  # type: ignore[no-untyped-call]
    Draft202012Validator,
    {"pattern": _pattern, "properties": _properties},
    type_checker=_TYPE_CHECKER,
)


@cache
def _validator(strict: bool) -> Validator:
    schema = data_json(AUTHORING_SCHEMA_FILE if strict else RUNTIME_SCHEMA_FILE)
    validator: Validator = _CoffeeJSONValidator(schema, format_checker=_format_checker())
    return validator


def pointer_of(path: Sequence[str | int]) -> str:
    """An issue's path as a JSON Pointer (RFC 6901), the form the format's
    warning vectors and its own command line state a place in."""
    return "".join("/" + str(s).replace("~", "~0").replace("/", "~1") for s in path)


def _named_segments(path: Sequence[str | int]) -> list[str]:
    # The segments of the ajv instance path (a JSON Pointer) that name
    # something: array indices, and any all-digit member name, dropped.
    return [s for s in pointer_of(path).split("/") if s and not _ALL_DIGITS.fullmatch(s)]


def leaf_of(path: Sequence[str | int], missing: str | None = None) -> str:
    """The member an issue fired on, owner-qualified when the name recurs —
    the rule the format's fixture harness applies to ajv errors."""
    segs = _named_segments(path)
    if missing:
        owner = segs[-1] if segs else ""
        return f"{owner}.{missing}" if missing in GENERIC_LEAVES and owner else missing
    if not segs:
        return ""
    last = segs[-1]
    owner = segs[-2] if len(segs) > 1 else ""
    return f"{owner}.{last}" if last in GENERIC_LEAVES and owner else last


def _missing_member(error: ValidationError) -> str | None:
    # jsonschema reports one error per missing member but does not name it
    # apart from the message, so the message identifies which one it is.
    value: Any = error.validator_value
    if error.validator == "required":
        for name in value:
            if error.message == f"{name!r} is a required property":
                return str(name)
    elif error.validator == "dependentRequired":
        for name, needed in value.items():
            for each in needed:
                if error.message == f"{each!r} is a dependency of {name!r}":
                    return str(each)
    return None


def _issues(error: ValidationError) -> Iterator[Issue]:
    # ajv with `allErrors` reports every branch a failed composite tried, then
    # the composite itself; jsonschema nests the branches in `context`.
    if error.validator in ("anyOf", "oneOf"):
        for branch in error.context:
            yield from _issues(branch)
    path = tuple(error.absolute_path)
    yield Issue(
        keyword="false schema" if error.validator is None else str(error.validator),
        path=path,
        leaf=leaf_of(path, _missing_member(error)),
        message=error.message,
    )


def validate(value: object, *, strict: bool = False) -> list[Issue]:
    """Every violation of the runtime schema, or of the authoring schema when
    ``strict`` is true. An empty list means the value validates. Neither schema
    lists gear ids: :func:`coffeejson.gear_registry_issues` looks those up."""
    instance: Any = value
    return [i for e in _validator(strict).iter_errors(instance) for i in _issues(e)]


def is_valid(value: object, *, strict: bool = False) -> bool:
    """Whether the value validates against the runtime (or authoring) schema."""
    instance: Any = value
    return bool(_validator(strict).is_valid(instance))
