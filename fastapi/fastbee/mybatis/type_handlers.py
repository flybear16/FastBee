"""The custom type handlers the mapper XML names in ``typeHandler=``: what each reads from a
column and what it binds for a parameter."""

from __future__ import annotations

from typing import Any

from fastbee.app.system.handle.blob_to_string_handler import BlobToStringHandler

HANDLERS = {
    "com.fastbee.system.handle.BlobToStringHandler": BlobToStringHandler,
}


def named(fqcn: str) -> Any:
    """The handler class of a ``typeHandler`` attribute."""
    try:
        return HANDLERS[fqcn]
    except KeyError:
        raise KeyError(f"no ported type handler for {fqcn}") from None
