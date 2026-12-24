"""Tolerant readers: any JSON value in, a typed value or ``None`` out.

``normalize`` reads documents that were only checked at the envelope, so every
member it touches goes through one of these and never raises.
"""

from __future__ import annotations

import math
import re
from typing import Any, TypeGuard

from ._units import Measurement
from .vocabularies import UNITS

# ECMAScript's WhiteSpace and LineTerminator sets, which `String.prototype.trim`
# strips. Python's `str.strip()` uses a different set (it strips U+001C-U+001F
# and keeps U+FEFF), so a name would trim differently across implementations.
_JS_WHITESPACE = "\t\n\v\f\r " + "".join(
    chr(c)
    for c in (0xA0, 0x1680, *range(0x2000, 0x200B), 0x2028, 0x2029, 0x202F, 0x205F, 0x3000, 0xFEFF)
)

_CALENDAR_DAY = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})")


def is_obj(v: object) -> TypeGuard[dict[str, Any]]:
    return isinstance(v, dict)


def string(v: object) -> str | None:
    return v if isinstance(v, str) else None


def num(v: object) -> float | None:
    """A finite JSON number. A boolean is not a number, though Python says so."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    try:
        finite = math.isfinite(v)
    except OverflowError:  # an integer past the double range reads as infinite
        return None
    if not finite:
        return None
    # Past 2^53 an integer is not a double, so the arithmetic downstream could overflow.
    return v if abs(v) <= 2**53 else float(v)


def arr(v: object) -> list[Any]:
    return v if isinstance(v, list) else []


def obj_items(v: object) -> list[dict[str, Any]]:
    return [x for x in arr(v) if is_obj(x)]


def str_arr(v: object) -> list[str]:
    return [x for x in arr(v) if isinstance(x, str)]


def is_leap_year(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def names_real_day(s: str) -> bool:
    """Whether ``s`` is ``YYYY-MM-DD`` naming a day the proleptic Gregorian
    calendar has. Year 0000 is such a year; ``datetime.date`` cannot hold it."""
    m = _CALENDAR_DAY.fullmatch(s)
    if m is None:
        return False
    year, month, day = (int(g) for g in m.groups())
    if not 1 <= month <= 12:
        return False
    days = (31, 29 if is_leap_year(year) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
    return 1 <= day <= days[month - 1]


def calendar_day(v: object) -> str | None:
    """A date-only member naming a real day. A string outside that states no
    day, so a consumer that showed it would be asserting one."""
    s = string(v)
    return s if s is not None and names_real_day(s) else None


def js_trim(s: str) -> str:
    return s.strip(_JS_WHITESPACE)


def present(v: object) -> str | None:
    """Text shown to a person. One that is empty or whitespace alone reads as
    absent, and any other keeps its spaces:
    https://coffeejson.org/docs/spec/07-versioning#repairs

    Not for an ``id`` or a reference, which are compared exactly.
    """
    text = string(v)
    return text if text is not None and js_trim(text) else None


def present_arr(v: object) -> list[str]:
    return [x for x in str_arr(v) if present(x) is not None]


def party_name(v: object) -> str | None:
    """A party's display name; whitespace-only counts as absent."""
    if not is_obj(v):
        return None
    name = string(v.get("name"))
    if name is None:
        return None
    trimmed = js_trim(name)
    return trimmed or None


_KNOWN_UNITS = frozenset(UNITS)


def measurement(v: object) -> Measurement | None:
    """A recognized unit plus at least one magnitude; missing either, it states nothing.

    A unit outside the Units vocabulary is treated as absent, never guessed:
    https://coffeejson.org/docs/spec/03-recipe#measurement-object
    """
    if not is_obj(v):
        return None
    unit = string(v.get("unit"))
    if unit is None or unit not in _KNOWN_UNITS:
        return None
    value = num(v.get("value"))
    # Beside a `value` the bounds are dropped here, not left to each caller:
    # kept, a bound at 0 hid a value the author wrote.
    if value is not None:
        return Measurement(unit=unit, value=value)
    low = num(v.get("min"))
    high = num(v.get("max"))
    if low is None and high is None:
        return None
    return Measurement(unit=unit, min=low, max=high)


def positive_measurement(v: object) -> Measurement | None:
    """A mass, a quantity of brew water or a pressure. One whose ``value``, or
    with no ``value`` its ``min`` or ``max``, is 0 or below states nothing, so
    the whole quantity reads as absent:
    https://coffeejson.org/docs/spec/03-recipe#water-quantity

    The view and the falling-target warning share this reader: apart, one target
    of 0 would be absent in the view and too low in a warning. Not for a
    temperature or an altitude, which can be 0 or below.
    """
    read = measurement(v)
    if read is None:
        return None
    stated = (read.value, read.min, read.max)
    return read if all(n is None or n > 0 for n in stated) else None
