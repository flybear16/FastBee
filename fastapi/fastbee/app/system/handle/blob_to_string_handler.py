"""com.fastbee.system.handle.BlobToStringHandler: a String column kept as a BLOB's UTF-8 bytes."""

from __future__ import annotations

from typing import Any

DEFAULT_CHARSET = "utf-8"


class BlobToStringHandler:
    @staticmethod
    def setNonNullParameter(value: Any) -> bytes:
        """parameter.getBytes(DEFAULT_CHARSET) through setBinaryStream."""
        return str(value).encode(DEFAULT_CHARSET)

    @staticmethod
    def getNullableResult(value: Any) -> str | None:
        """getBlobToString: new String(blob.getBytes(1, length), DEFAULT_CHARSET).  A byte that is
        not UTF-8 becomes U+FFFD, as Java's decoder replaces it."""
        return None if value is None else bytes(value).decode(DEFAULT_CHARSET, "replace")
