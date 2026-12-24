"""com.fastbee.common.utils.gateway.CRC16Utils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/gateway/CRC16Utils.java):
the Modbus CRC16 the decode endpoint appends and checks."""

from __future__ import annotations

from fastbee.web.errors import JavaError

CRC_FF = 0x000000FF  # ff
CRC_01 = 0x00000001  # 01
LENGTH_04 = 4  # 04
OXFF = 0xFF  # 16进制


def getCRC(bytes_: bytes, lb: bool = True) -> str:  # noqa: N802, A002
    """低位在前，高位在后 (lb=True), or the plain CRC hex."""
    CRC = 0x0000FFFF  # noqa: N806
    POLYNOMIAL = 0x0000A001  # noqa: N806

    for b in bytes_:
        CRC ^= b & 0x000000FF
        for _ in range(8):
            if (CRC & 0x00000001) != 0:
                CRC >>= 1
                CRC ^= POLYNOMIAL
            else:
                CRC >>= 1

    # 结果转换为16进制
    result = format(CRC, "X").upper()
    if len(result) != 4:
        # StringBuffer("0000").replace(4 - result.length(), 4, result)
        result = "0000"[: 4 - len(result)] + result

    if lb:  # 低位在前, 高位在后
        result = result[2:4] + result[0:2]

    return result


def getCrc16Byte(bytes_: bytes) -> bytes:  # noqa: N802
    """计算CRC校验和: 低8位, 高8位."""
    CRC_16 = 0x0000FFFF  # 寄存器全为1  # noqa: N806
    POLYNOMIAL = 0x0000A001  # 多项式校验值  # noqa: N806
    for aByte in bytes_:  # noqa: A002
        CRC_16 ^= aByte & CRC_FF
        for _ in range(8):
            if (CRC_16 & CRC_01) != 0:
                CRC_16 >>= 1
                CRC_16 ^= POLYNOMIAL
            else:
                CRC_16 >>= 1
    # 低8位，高8位
    return bytes([CRC_16 & OXFF, CRC_16 >> 8 & OXFF])


def array_subarray(source: bytes | None, start: int, end: int) -> bytes | None:
    """org.apache.commons.lang3.ArrayUtils.subarray(byte[], int, int): the indexes clamped into
    the array, an empty array where none is left."""
    if source is None:
        return None
    if start < 0:
        start = 0
    if end > len(source):
        end = len(source)
    if end - start <= 0:
        return b""
    return source[start:end]


def array_index(byte_: bytes, index: int) -> int:  # noqa: A002
    """bytes[index] with the ArrayIndexOutOfBoundsException Java raises for an index outside the
    array, whose message is the index alone."""
    if index < 0 or index >= len(byte_):
        raise JavaError(str(index), "java.lang.ArrayIndexOutOfBoundsException")
    return byte_[index]
