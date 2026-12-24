"""io.netty.handler.codec.mqtt.MqttVersion: the (protocol name, level) pairs of netty, with
fromProtocolNameAndLevel's exception texts."""

from __future__ import annotations

from fastbee.app.mqtt.codec.mqtt_errors import MqttUnacceptableProtocolVersionException
from fastbee.web.jackson import JavaEnum

# (protocolName, level) of each constant, in declaration order
_MEMBERS = {
    "MQTT_3_1": ("MQIsdp", 3),
    "MQTT_3_1_1": ("MQTT", 4),
    "MQTT_5": ("MQTT", 5),
}


class MqttVersion(JavaEnum):
    __java_name__ = "io.netty.handler.codec.mqtt.MqttVersion"
    __constants__ = tuple(_MEMBERS)

    @property
    def protocolName(self) -> str:  # noqa: N802
        return _MEMBERS[str(self)][0]

    @property
    def protocolLevel(self) -> int:  # noqa: N802
        return _MEMBERS[str(self)][1]

    def protocolNameBytes(self) -> bytes:  # noqa: N802
        return self.protocolName.encode("utf-8")


MqttVersion.__constants__ = tuple(_MEMBERS)
for _name, (_proto, _level) in _MEMBERS.items():
    setattr(MqttVersion, _name, MqttVersion(_name))


def fromProtocolNameAndLevel(protocolName: str | None, protocolLevel: int) -> MqttVersion:  # noqa: N802
    """MqttVersion.fromProtocolNameAndLevel: the version with that name and level, or
    MqttUnacceptableProtocolVersionException with netty's text."""
    mv = None
    if protocolLevel == 3:
        mv = MqttVersion.MQTT_3_1
    elif protocolLevel == 4:
        mv = MqttVersion.MQTT_3_1_1
    elif protocolLevel == 5:
        mv = MqttVersion.MQTT_5
    if mv is None:
        raise MqttUnacceptableProtocolVersionException(
            f"{protocolName} is an unknown protocol name"
        )
    if mv.protocolName == protocolName:
        return mv
    raise MqttUnacceptableProtocolVersionException(
        f"{protocolName} and {protocolLevel} don't match"
    )


setattr(MqttVersion, "fromProtocolNameAndLevel", staticmethod(fromProtocolNameAndLevel))
