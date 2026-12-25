"""com.fastbee.common.core.protocol.modbus.ModbusCode (springboot/fastbee-common/src/main/java/com/fastbee/common/core/protocol/modbus/ModbusCode.java):
Modbus功能码."""

from __future__ import annotations

from fastbee.web.errors import ServiceException
from fastbee.web.jackson import JavaEnum

# (desc, code) of each constant, in declaration order
_MEMBERS = {
    "Read01": ("读线圈", 0x01),
    "Read02": ("读离散量输入", 0x02),
    "Read03": ("读保持寄存器", 0x03),
    "Read04": ("读输入寄存器", 0x04),
    "Write05": ("写单个线圈(读写位模式)", 0x05),
    "Write06": ("写多个线圈", 0x06),
    "Write0F": ("写多个线圈", 0x0F),
    "Write10": ("写多个保持寄存器", 0x10),
}


class ModbusCode(JavaEnum):
    __java_name__ = "com.fastbee.common.core.protocol.modbus.ModbusCode"
    __constants__ = tuple(_MEMBERS)

    @property
    def desc(self) -> str:
        return _MEMBERS[str(self)][0]

    @property
    def code(self) -> int:  # (byte) in Java
        return _MEMBERS[str(self)][1]


ModbusCode.__constants__ = tuple(_MEMBERS)
for _name, _value in _MEMBERS.items():
    setattr(ModbusCode, _name, ModbusCode(_name))


def getInstance(code: int) -> ModbusCode:  # noqa: N802
    """ModbusCode.getInstance: the constant of that wire code; an unknown one is a ServiceException."""
    for name, value in _MEMBERS.items():
        if value[1] == (code & 0xFF):
            return getattr(ModbusCode, name)
    raise ServiceException("功能码[" + str(code) + "],未定义")


def getDes(code: int) -> str:  # noqa: N802
    for name, value in _MEMBERS.items():
        if value[1] == (code & 0xFF):
            return value[0]
    return "UNKOWN"
