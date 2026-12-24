"""io.netty.buffer.ByteBufUtil (netty-all 4.1.92.Final): the two static members the decode
endpoint reads, through io.netty.util.internal.StringUtil for the hex dump.

decodeHexDump refuses an odd or negative length with ``length:<n>`` and a non-hex pair with
``invalid hex byte '<pair>' at index <i> of '<all>'``; both reach the client through the
RuntimeException handler, which answers the message.  A null sequence is a NullPointerException
at hexDump.length(), as in Java."""

from __future__ import annotations

from fastbee.web.errors import JavaError, NullPointerException

IAE = "java.lang.IllegalArgumentException"


def decodeHexDump(hexDump: str | None) -> bytes:  # noqa: N802
    """ByteBufUtil.decodeHexDump(CharSequence): the hex text as bytes, two characters per byte."""
    return _string_decode_hex_dump(hexDump, 0, len(hexDump) if hexDump is not None else 0)


def hexDump(array: bytes) -> str:  # noqa: N802
    """ByteBufUtil.hexDump(byte[]): lowercase hex, two characters per byte."""
    return "".join("%02x" % (b & 0xFF) for b in array)


def _string_decode_hex_dump(sequence, fromIndex: int, length: int) -> bytes:  # noqa: N802, A002
    """io.netty.util.internal.StringUtil.decodeHexDump(CharSequence, int, int)."""
    if sequence is None:  # hexDump.length() on a null CharSequence
        raise NullPointerException(None)
    if length < 0 or (length & 1) != 0:
        raise JavaError(f"length: {length}", IAE)
    if length == 0:
        return b""
    out = bytearray()
    for i in range(0, length, 2):
        out.append(_decode_hex_byte(sequence, fromIndex + i))
    return bytes(out)


def _decode_hex_byte(sequence, pos: int) -> int:
    hi = _decode_hex_nibble(sequence[pos])
    lo = _decode_hex_nibble(sequence[pos + 1])
    if hi < 0 or lo < 0:
        pair = sequence[pos : pos + 2]
        raise JavaError(f"invalid hex byte '{pair}' at index {pos} of '{sequence}'", IAE)
    return (hi << 4) + lo


def _decode_hex_nibble(char: str) -> int:
    code = ord(char)
    if ord("0") <= code <= ord("9"):
        return code - ord("0")
    if ord("a") <= code <= ord("f"):
        return code - ord("a") + 10
    if ord("A") <= code <= ord("F"):
        return code - ord("A") + 10
    return -1
