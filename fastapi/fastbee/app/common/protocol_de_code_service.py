"""com.fastbee.common.ProtocolDeCodeService (springboot/fastbee-protocol/fastbee-protocol-collect/src/main/java/com/fastbee/common/ProtocolDeCodeService.java):
协议编解码, the CRC the decode endpoint appends and checks."""

from __future__ import annotations

from fastbee.app.common.utils.gateway import byte_buf_util, crc16_utils
from fastbee.web.errors import NullPointerException, ServiceException
from fastbee.web.i18n import message


class ProtocolDeCodeService:
    def protocolDeCode(self, bo) -> str | None:  # noqa: N802
        if bo is None:
            raise ServiceException(message("protocol.input.content.is.empty"))
        payload = bo.payload
        # switch (bo.getType()): the Integer unboxes, a null type is a NullPointerException
        if bo.type is None:
            raise NullPointerException(None)
        decode_type = bo.type
        if decode_type in (1, 2, 3, 4):
            crc16Byte = byte_buf_util.decodeHexDump(payload)  # noqa: N806
            crc = crc16_utils.getCRC(crc16Byte)
            return payload + crc
        if decode_type == 5:
            crcByte = byte_buf_util.decodeHexDump(payload)  # noqa: N806
            checksCRC = bytes(  # noqa: N806
                [
                    crc16_utils.array_index(crcByte, len(crcByte) - 2),
                    crc16_utils.array_index(crcByte, len(crcByte) - 1),
                ]
            )
            sourceCRC = crc16_utils.array_subarray(crcByte, 0, len(crcByte) - 2)  # noqa: N806
            crc1 = crc16_utils.getCRC(sourceCRC)
            check = byte_buf_util.hexDump(checksCRC)
            if crc1.lower() != check.lower():
                return (
                    "原报文CRC:"
                    + check
                    + "校验失败,CRC值应为:"
                    + crc1
                    + "<br/>完整报文:"
                    + byte_buf_util.hexDump(sourceCRC)
                    + crc1
                )
            return "校验通过！"
        return None  # the switch falls through
