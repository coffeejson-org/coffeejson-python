"""The share-URL and file bindings: decode, envelope check and encode.

A decode reads the transport framing and the envelope and stops; it never reads
inside a recipe or a bean. A payload can decode cleanly and still be schema-invalid —
saying so is :func:`coffeejson.validate`'s job, and importing never depends on
it (https://coffeejson.org/docs/integration-guide#consuming--the-import-checklist).
"""

from __future__ import annotations

import base64
import json
import math
import re
import unicodedata
import zlib
from typing import IO, Any, Final, Literal, NoReturn, get_args
from urllib.parse import parse_qsl

from .version import SUPPORTED_MAJOR

MAX_PAYLOAD_BYTES: Final = 8192
"""The cap on the JSON document a share payload carries, as sent or inflated
(https://coffeejson.org/docs/transport#encoding)."""

DecodeErrorKind = Literal[
    "no_payload",
    "malformed_base64",
    "unrecognized_encoding",
    "damaged_compression",
    "too_large",
    "not_utf8",
    "not_json",
    "not_a_document",
    "unsupported_version",
    "empty_document",
    "not_a_url",
    "not_http",
]

DECODE_ERROR_KINDS: Final[tuple[DecodeErrorKind, ...]] = get_args(DecodeErrorKind)
"""Why a payload did not become a document, in decode order — the twelve names
https://coffeejson.org/docs/integration-guide tabulates and every reference
implementation reports."""


class DecodeError(ValueError):
    """A decode failure, named by one of :data:`DECODE_ERROR_KINDS`. ``detail``
    says what was found, in prose that can change between releases."""

    kind: DecodeErrorKind
    detail: str | None

    def __init__(self, kind: DecodeErrorKind, detail: str | None = None) -> None:
        super().__init__(kind if detail is None else f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


def _fail(kind: DecodeErrorKind, detail: str | None = None) -> NoReturn:
    raise DecodeError(kind, detail)


# ---------------------------------------------------------------------------
# Decode
# ---------------------------------------------------------------------------

_ASCII_WHITESPACE = "\t\n\f\r "
_BASE64_BODY = re.compile(r"[A-Za-z0-9+/]*")
_VERSION = re.compile(r"(0|[1-9][0-9]*)\.[0-9]+")
_UTF8_BOM = b"\xef\xbb\xbf"
_BOM = chr(0xFEFF)  # U+FEFF, the byte-order mark as text


def _base64_bytes(raw: str) -> bytes | None:
    """Base64 in either alphabet to bytes: remove ASCII whitespace and trailing
    ``=``, translate ``-_`` to ``+/``, re-pad to a multiple of four, then decode as the WHATWG
    forgiving-base64 algorithm does (https://coffeejson.org/docs/transport#encoding).
    ``None`` when the text is not Base64."""
    text = "".join(ch for ch in raw if ch not in _ASCII_WHITESPACE).rstrip("=")
    text = text.replace("-", "+").replace("_", "/")
    if len(text) % 4 == 1 or not _BASE64_BODY.fullmatch(text):
        return None
    return base64.b64decode(text + "=" * (-len(text) % 4))


def _inflate_bounded(data: bytes) -> bytes:
    """Inflate a zlib stream, refusing to produce more than the cap.

    The output is bounded while inflating, never measured afterwards: a kilobyte
    of payload can carry megabytes (https://coffeejson.org/docs/transport#encoding).
    """
    inflater = zlib.decompressobj()
    try:
        out = inflater.decompress(data, MAX_PAYLOAD_BYTES + 1)
    except zlib.error as e:
        _fail("damaged_compression", str(e))
    if len(out) > MAX_PAYLOAD_BYTES:
        _fail("too_large", f"inflates past {MAX_PAYLOAD_BYTES} bytes")
    # A stream cut short, or bytes after its checksum, did not survive the wire.
    if not inflater.eof:
        _fail("damaged_compression", "truncated stream")
    if inflater.unused_data:
        _fail("damaged_compression", "bytes after the checksum")
    return out


def _payload_body(data: bytes) -> bytes:
    """Dispatch on the first decoded byte, once, and commit
    (https://coffeejson.org/docs/transport#compression).

    A plain payload begins ``{``. A zlib stream carries CM 8 in the low nibble
    and passes zlib's own header check with no preset dictionary; ``0x7B``
    cannot. Testing for ``0x78`` exactly would reject a legal smaller window.
    """
    if not data:
        _fail("unrecognized_encoding")
    b0 = data[0]
    if b0 == 0x7B:
        if len(data) > MAX_PAYLOAD_BYTES:
            _fail("too_large", f"{len(data)} bytes")
        return data
    is_zlib = (
        len(data) >= 2 and b0 & 0x0F == 8 and ((b0 << 8) | data[1]) % 31 == 0 and not data[1] & 0x20
    )
    if not is_zlib:
        _fail("unrecognized_encoding", f"first byte 0x{b0:02X}")
    return _inflate_bounded(data)


def _reject_constant(name: str) -> NoReturn:
    raise ValueError(f"{name} is not JSON")


def _parse_int(digits: str) -> int | float:
    # An integer past Python's digit limit reads as a double, as it does in
    # every ECMAScript JSON parser, rather than failing the parse.
    try:
        return int(digits)
    except ValueError:
        return float(digits)


def _parse_json(text: str) -> Any:
    """Parse JSON and only JSON: ``NaN`` and ``Infinity`` are not JSON."""
    try:
        return json.loads(text, parse_constant=_reject_constant, parse_int=_parse_int)
    except RecursionError:
        _fail("not_json", "nested too deeply")
    except ValueError as e:
        _fail("not_json", str(e))


def _utf8_text(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as e:
        _fail("not_utf8", str(e))


def check_envelope(value: object) -> dict[str, Any]:
    """The envelope check on already-parsed JSON — an HTTP body, an uploaded
    file, a paste. Same rules and same failure names as a decoded share link.

    Accepts a JSON object carrying a ``coffeejson`` version of the major this
    build reads and at least one object in ``beans`` or in ``recipes``, and
    returns it unchanged. Nothing past that is read.
    """
    if not isinstance(value, dict):
        _fail("not_a_document", "the JSON is not an object")
    if "coffeejson" not in value:
        _fail("not_a_document", 'no "coffeejson" member')
    version = value["coffeejson"]
    if not isinstance(version, str):
        _fail("not_a_document", '"coffeejson" is not a string')
    # MAJOR.MINOR, no patch component and no leading zero on the major — the
    # wire grammar. A spelling outside it names no major to gate on.
    m = _VERSION.fullmatch(version)
    if m is None or m.group(1) != SUPPORTED_MAJOR:
        _fail("unsupported_version", version)
    # Absent and empty are one claim, and a tastings-only document is the same
    # rejection. An element that is not an object is ignored and does not count,
    # so a collection of nothing else is empty too. After the version gate on
    # purpose: this build cannot judge a newer major's envelope.
    if not (_carries(value, "beans") or _carries(value, "recipes")):
        _fail("empty_document", 'neither "beans" nor "recipes" is an array that holds an object')
    return value


def _carries(doc: dict[str, Any], key: str) -> bool:
    item = doc.get(key)
    return isinstance(item, list) and any(isinstance(element, dict) for element in item)


def decode_payload(raw: str) -> dict[str, Any]:
    """Decode the ``d`` value of a share URL: ``base64url(JSON)`` or
    ``base64url(zlib(JSON))`` (https://coffeejson.org/docs/transport#encoding)."""
    if not raw:
        _fail("no_payload")
    data = _base64_bytes(raw)
    if data is None:
        _fail("malformed_base64")
    text = _utf8_text(_payload_body(data))
    # A UTF-8 decoder discards a leading byte-order mark, as `TextDecoder` does.
    if text.startswith(_BOM):
        text = text[1:]
    return check_envelope(_parse_json(text))


def decode_document_text(text: str) -> dict[str, Any]:
    """Read a document from the text of a file, discarding one leading
    byte-order mark, which the File binding tells a consumer to tolerate
    (https://coffeejson.org/docs/transport#file)."""
    if text.startswith(_BOM):
        text = text[1:]
    return check_envelope(_parse_json(text))


def decode_document_bytes(data: bytes) -> dict[str, Any]:
    """Read a document from the bytes of a file: strict UTF-8, one leading
    UTF-8 byte-order mark discarded."""
    if data.startswith(_UTF8_BOM):
        data = data[len(_UTF8_BOM) :]
    return check_envelope(_parse_json(_utf8_text(data)))


# The scheme grammar of RFC 3986 § 3.1, as the WHATWG URL parser reads it after
# trimming C0 controls and spaces and dropping tabs and newlines.
_SCHEME = re.compile(r"([A-Za-z][A-Za-z0-9+.\-]*):(.*)", re.DOTALL)
_C0_OR_SPACE = "".join(chr(c) for c in range(0x21))
_FORBIDDEN_HOST = re.compile(r"[\x00-\x20\x7f#/:<>?@\[\\\]^|]")


def _share_url_query(text: str) -> str | None:
    """The query of a scanned http(s) URL, or ``None`` when it has none.

    The checks run before anything is read: text that is not a URL is the
    ordinary case for a scanner, and a ``javascript:`` or ``data:`` URL must be
    refused for its scheme before its payload is touched
    (https://coffeejson.org/docs/transport#accepting-links-from-any-host).
    """
    s = text.strip(_C0_OR_SPACE)
    s = s.replace("\t", "").replace("\n", "").replace("\r", "")
    m = _SCHEME.fullmatch(s)
    if m is None:
        _fail("not_a_url")
    scheme = m.group(1).lower()
    if scheme not in ("http", "https"):
        _fail("not_http", f"{scheme}:")
    # http(s) always has an authority; a backslash reads as a slash there.
    rest = m.group(2).lstrip("/\\")
    authority = re.split(r"[/\\?#]", rest, maxsplit=1)[0]
    if not _valid_host_port(authority.rpartition("@")[2]):
        _fail("not_a_url", "no valid host")
    before_fragment = rest.split("#", 1)[0]
    return before_fragment.split("?", 1)[1] if "?" in before_fragment else None


def _valid_host_port(hostport: str) -> bool:
    if hostport.startswith("["):  # an IPv6 literal
        end = hostport.find("]")
        tail = hostport[end + 1 :]
        if end < 2 or (tail and not tail.startswith(":")):
            return False
        port = tail[1:]
    else:
        host, _, port = hostport.partition(":")
        if not host or _FORBIDDEN_HOST.search(host):
            return False
    # Not `int(port)`: a port of thousands of digits raises instead of failing.
    digits = port.lstrip("0")
    return port == "" or (
        port.isascii() and port.isdigit() and len(digits) <= 5 and int(digits or "0") <= 65535
    )


def decode_scanned(text: str) -> dict[str, Any]:
    """A scanned string in, a document or a :class:`DecodeError` out — the whole
    share-link binding in one call.

    Accepts a link from any host, because a share link is self-contained. The
    payload is the first ``d`` query item; the fragment is never read.
    """
    query = _share_url_query(text)
    if query is None:
        _fail("no_payload")
    for name, value in parse_qsl(query, keep_blank_values=True):
        if name == "d":
            return decode_payload(value)
    _fail("no_payload")


# ---------------------------------------------------------------------------
# Encode
# ---------------------------------------------------------------------------

# The linking members, by collection. Association is a byte-exact match, so a
# producer MUST emit these in NFC or the same visible id in two normalization
# forms silently fails to link
# (https://coffeejson.org/docs/spec/02-envelope#association-explicit-reference).
# Human text is the producer's own and is left unchanged.
_LINKING_KEYS: Final = {
    "beans": ("id",),
    "recipes": ("id", "bean_ref"),
    "tastings": ("id", "recipe_ref", "bean_ref"),
}

_LONE_SURROGATE = re.compile("[\ud800-\udfff]")
_NESTED_TOO_DEEPLY = "the document is nested too deeply to encode"


def _wire_value(value: Any) -> Any:
    """A copy fit for the wire: absence is the null, so a ``None`` member is
    dropped at every depth, and an integral float is written as an integer, as
    every ECMAScript producer writes it. A key that is not a string is refused."""
    if isinstance(value, dict):
        members = {}
        for k, v in value.items():
            if v is None:
                continue
            # Not left to `json.dumps`, which writes 1 as "1" and so can write a key twice.
            if not isinstance(k, str):
                raise TypeError(f"object keys must be strings, not {type(k).__name__}")
            members[k] = _wire_value(v)
        return members
    if isinstance(value, (list, tuple)):
        return [_wire_value(v) for v in value]
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e21:
        return int(value)
    return value


def _wire_copy(doc: Any) -> Any:
    """Works on a copy, so encoding a document never rewrites the caller's."""
    out = _wire_value(doc)
    if isinstance(out, dict):
        for collection, keys in _LINKING_KEYS.items():
            members = out.get(collection)
            if not isinstance(members, list):
                continue
            for member in members:
                if not isinstance(member, dict):
                    continue
                for key in keys:
                    if isinstance(member.get(key), str):
                        member[key] = unicodedata.normalize("NFC", member[key])
    return out


def _escape_lone_surrogates(text: str) -> str:
    # ECMAScript's JSON.stringify writes a lone surrogate as an escape, which
    # keeps the output encodable as UTF-8.
    return _LONE_SURROGATE.sub(lambda m: f"\\u{ord(m.group()):04x}", text)


def _js_number(n: float) -> str:
    """A float as ECMAScript's ``Number.prototype.toString`` spells it, so the
    same document makes the same payload in every implementation."""
    if not math.isfinite(n):
        raise ValueError(f"{n!r} is not a JSON number")
    if n == 0:
        return "0"
    sign = "-" if n < 0 else ""
    # Not `repr`: a float subclass, such as numpy's, can print something else.
    mantissa, _, exp = float.__repr__(float.__abs__(n)).partition("e")
    whole, _, frac = mantissa.partition(".")
    digits = (whole + frac).lstrip("0")
    significant = digits.rstrip("0")
    k = len(significant)
    point = int(exp or 0) - len(frac) + (len(digits) - k) + k
    if k <= point <= 21:
        body = significant + "0" * (point - k)
    elif 0 < point <= 21:
        body = f"{significant[:point]}.{significant[point:]}"
    elif -6 < point <= 0:
        body = "0." + "0" * -point + significant
    else:
        e = point - 1
        head = significant if k == 1 else f"{significant[0]}.{significant[1:]}"
        body = f"{head}e{'+' if e >= 0 else '-'}{abs(e)}"
    return sign + body


def _compact_json(value: Any) -> str:
    """Compact JSON spelled as ECMAScript's ``JSON.stringify`` spells it."""
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, int):
        return int.__repr__(value)
    if isinstance(value, float):
        return _js_number(value)
    if isinstance(value, str):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ",".join(_compact_json(v) for v in value) + "]"
    if isinstance(value, dict):
        members = []
        for k, v in value.items():
            members.append(f"{json.dumps(k, ensure_ascii=False)}:{_compact_json(v)}")
        return "{" + ",".join(members) + "}"
    raise TypeError(f"{type(value).__name__} is not JSON serializable")


def encode_payload(doc: Any, *, compress: bool = False) -> str:
    """The ``d`` value of a share URL: base64url, unpadded, of the compact UTF-8
    JSON — zlib-compressed first when ``compress`` is true.

    Raises :class:`ValueError` when the JSON exceeds :data:`MAX_PAYLOAD_BYTES`,
    a link every conformant consumer rejects, or when the document is nested too
    deeply to encode. Raises :class:`TypeError` for a value with no ``coffeejson``
    version, such as what :func:`normalize` returns, for the same reason.
    """
    if not isinstance(doc, dict) or not isinstance(doc.get("coffeejson"), str):
        raise TypeError(
            "a share payload carries a CoffeeJSON document, and this value has no "
            "`coffeejson` version"
        )
    try:
        text = _compact_json(_wire_copy(doc))
    except RecursionError:
        raise ValueError(_NESTED_TOO_DEEPLY) from None
    data = _escape_lone_surrogates(text).encode("utf-8")
    if len(data) > MAX_PAYLOAD_BYTES:
        raise ValueError(
            f"the document is {len(data)} bytes of JSON; a share payload carries "
            f"at most {MAX_PAYLOAD_BYTES}"
        )
    if compress:
        data = zlib.compress(data, 9)
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def share_url(doc: Any, host: str = "coffeejson.org", *, compress: bool = True) -> str:
    """A self-contained share link, ``https://<host>/r?d=<payload>``
    (https://coffeejson.org/docs/transport#share-url). Compressed by default,
    as the binding recommends."""
    return f"https://{host}/r?d={encode_payload(doc, compress=compress)}"


def dumps(doc: Any, *, indent: int | None = 2) -> str:
    """The File binding's text: JSON with ``None`` members dropped and the
    linking members in NFC. Pass ``indent=None`` for compact output."""
    try:
        text = json.dumps(_wire_copy(doc), ensure_ascii=False, indent=indent, allow_nan=False)
    except RecursionError:
        raise ValueError(_NESTED_TOO_DEEPLY) from None
    text = _escape_lone_surrogates(text)
    return text + "\n" if indent is not None else text


def dump(doc: Any, fp: IO[bytes], *, indent: int | None = 2) -> None:
    """Write :func:`dumps` to a binary file as UTF-8 with no byte-order mark
    (https://coffeejson.org/docs/transport#file)."""
    fp.write(dumps(doc, indent=indent).encode("utf-8"))
