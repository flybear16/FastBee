"""com.fastbee.common.enums.ServerType (springboot/fastbee-common/src/main/java/com/fastbee/common/enums/ServerType.java):
the transport a product speaks, by its code word."""

from fastbee.web.jackson import JavaEnum

# (type, code, des) of each constant, in declaration order
_MEMBERS = {
    "MQTT": (1, "MQTT", "MQTT-BROKER"),
    "COAP": (2, "COAP", "COAP-SERVER"),
    "TCP": (3, "TCP", "TCP-SERVER"),
    "UDP": (4, "UDP", "UDP-SERVER"),
    "WEBSOCKET": (5, "WEBSOCKET", "WEBSOCKET-SERVER"),
    "GB28181": (6, "GB28181", "SIP-SERVER"),
    "OTHER": (999, "WEBSOCKET", "MQTT-BROKER"),
}


class ServerType(JavaEnum):
    __java_name__ = "com.fastbee.common.enums.ServerType"
    __constants__ = tuple(_MEMBERS)

    @property
    def type(self) -> int:  # noqa: A003
        return _MEMBERS[str(self)][0]

    @property
    def code(self) -> str:
        return _MEMBERS[str(self)][1]

    @property
    def des(self) -> str:
        return _MEMBERS[str(self)][2]


ServerType.__constants__ = tuple(_MEMBERS)
for _name, _value in _MEMBERS.items():
    setattr(ServerType, _name, ServerType(_name))


def explain(code: str | None) -> ServerType:
    """ServerType.explain: the transport with that code word, MQTT where none has."""
    for name, value in _MEMBERS.items():
        if value[1] == code:
            return ServerType(name)
    return ServerType.MQTT
