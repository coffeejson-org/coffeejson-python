"""The version values this build emits and gates on, stated once."""

from __future__ import annotations

from typing import Final

FORMAT_VERSION: Final = "1.2"
"""The version a document emitted by this build states."""

SUPPORTED_MAJOR: Final = "1"
"""The major this build reads.

Minors are forward-compatible by contract, so a ``1.0`` consumer reads a ``1.7``
document, mapping members and enum values it does not know to their fallbacks.
A different major is a different format
(https://coffeejson.org/docs/spec/07-versioning#the-version-gate).
"""

MEDIA_TYPE: Final = "application/vnd.coffeejson+json"
"""The format's reserved media type, for ``Content-Type``, ``Accept`` and file
associations (https://coffeejson.org/docs/spec/07-versioning#media-type)."""
