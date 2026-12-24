"""``python -m coffeejson``: validate a file, decode a link, encode a document."""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
from collections.abc import Sequence
from pathlib import Path

from ._document_warnings import document_warnings
from .codec import (
    _VERSION,
    DecodeError,
    _escape_lone_surrogates,
    decode_document_bytes,
    decode_payload,
    decode_scanned,
    encode_payload,
    share_url,
)
from .gear_registry import gear_registry_issues
from .schema import pointer_of, validate

_HAS_SCHEME = re.compile(r"\s*[A-Za-z][A-Za-z0-9+.\-]*:")
_DEEPEST_PRINTED = 500


def _too_deep(document: object) -> bool:
    level: list[object] = [document]
    for _ in range(_DEEPEST_PRINTED):
        level = [
            child
            for value in level
            for child in (
                value.values()
                if isinstance(value, dict)
                else value
                if isinstance(value, list)
                else ()
            )
        ]
        if not level:
            return False
    return True


def _read_document(path: str) -> dict[str, object]:
    return decode_document_bytes(Path(path).read_bytes())


def _one_line(text: str) -> str:
    # A reason, a warning and an issue's place can quote the file: a version, a
    # locale tag, an id. A control character in one must not start a line or
    # reach the terminal.
    return "".join(
        f"\\u{ord(c):04x}"
        if ord(c) < 0x20 or 0x7F <= ord(c) <= 0x9F or ord(c) in (0x2028, 0x2029)
        else c
        for c in text
    )


def _report_decode_error(e: DecodeError) -> int:
    reason = e.detail
    # The wire grammar is MAJOR.MINOR, and a version outside it names no major.
    if e.kind == "unsupported_version" and reason is not None and not _VERSION.fullmatch(reason):
        reason = f"{reason}: write the version as MAJOR.MINOR"
    shown = f" ({_one_line(reason)})" if reason else ""
    print(f"error: {e.kind}{shown}", file=sys.stderr)
    return 1


def _validate(args: argparse.Namespace) -> int:
    try:
        doc = _read_document(args.file)
    except DecodeError as e:
        return _report_decode_error(e)
    issues = validate(doc, strict=args.strict)
    if args.strict:
        issues += gear_registry_issues(doc)
    # Not one line for each issue: two rules of the schema can find the same one.
    lines: dict[str, None] = {}
    for issue in issues:
        where = _one_line("/" + "/".join(str(s) for s in issue.path))
        lines[f"{where}: {issue.keyword}: {issue.message}"] = None
    for line in lines:
        print(line)
    for warning in document_warnings(doc):
        told = _one_line(f"{pointer_of(warning.path)}: {warning.message}")
        print(f"{args.file}: warning: {told}", file=sys.stderr)
    if lines:
        print(f"{args.file}: {len(lines)} issue(s)", file=sys.stderr)
        return 1
    print(f"{args.file}: valid")
    return 0


def _decode(args: argparse.Namespace) -> int:
    text: str = args.input
    try:
        # A payload is base64url and never contains a colon; anything with a
        # scheme is a link and goes through the whole scanned-input binding.
        # Not `text.strip()`: it removes U+0085 and U+00A0, which a payload refuses.
        doc = decode_scanned(text) if _HAS_SCHEME.match(text) else decode_payload(text)
    except DecodeError as e:
        return _report_decode_error(e)
    # Not `dumps`, which writes for a producer: it drops nulls and composes ids.
    if _too_deep(doc):
        raise ValueError("the document is nested too deeply to print")
    print(_escape_lone_surrogates(json.dumps(doc, ensure_ascii=False, indent=2, allow_nan=False)))
    return 0


def _encode(args: argparse.Namespace) -> int:
    try:
        doc = _read_document(args.file)
    except DecodeError as e:
        return _report_decode_error(e)
    if args.url:
        print(share_url(doc, args.host, compress=args.compress))
    else:
        print(encode_payload(doc, compress=args.compress))
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="coffeejson", description="Validate, decode and encode CoffeeJSON documents."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    p = commands.add_parser("validate", help="validate a document file against the schema")
    p.add_argument("file")
    p.add_argument(
        "--strict",
        action="store_true",
        help="use the authoring schema, and report brand or model beside a registered gear id",
    )
    p.set_defaults(run=_validate)

    p = commands.add_parser(
        "decode", help="print the document a share URL or a bare payload carries, unchanged"
    )
    p.add_argument("input", metavar="url-or-payload")
    p.set_defaults(run=_decode)

    p = commands.add_parser("encode", help="encode a document file as a share payload")
    p.add_argument("file")
    p.add_argument("--compress", action="store_true", help="zlib-compress the payload")
    p.add_argument("--url", action="store_true", help="print a share URL, not a payload")
    p.add_argument("--host", default="coffeejson.org", help="the share URL's host")
    p.set_defaults(run=_encode)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if isinstance(sys.stdout, io.TextIOWrapper):
        # A console encoding that cannot hold the document is not the document's error.
        sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        status: int = args.run(args)
    except (OSError, ValueError, RecursionError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return status
