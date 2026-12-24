"""com.fastbee.common.utils.sign.Md5Utils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/sign/Md5Utils.java):
the MD5 of a UTF-8 string as lowercase hex, the way Java's Long.toString(byte, 16) prints it."""

from __future__ import annotations

import hashlib


def _md5(s: str | None) -> bytes | None:
    try:
        return hashlib.md5((s or "").encode("utf-8")).digest()
    except Exception:
        return None


def _to_hex(hash: bytes | None) -> str | None:
    if hash is None:
        return None
    buf = ""
    for byte in hash:
        if byte < 0x10:
            buf += "0"
        buf += format(byte, "x")
    return buf


def hash(s: str | None) -> str | None:
    try:
        return _to_hex(_md5(s))
    except Exception:
        return None
