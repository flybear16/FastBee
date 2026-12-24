"""The payload classes of io.netty.handler.codec.mqtt, one module each in netty:
MqttConnectPayload, MqttSubscribePayload, MqttTopicSubscription, MqttSubscriptionOption,
MqttSubAckPayload, MqttUnsubscribePayload, MqttUnsubAckPayload.  The packet payload bytes of a
PUBLISH ride in MqttPublishMessage's ByteBuf, not in a payload class."""

from __future__ import annotations

from typing import Any


class MqttConnectPayload:
    def __init__(
        self,
        clientIdentifier: str,  # noqa: N803
        willProperties: Any,  # noqa: N803
        willTopic: str | None,  # noqa: N803
        willMessageInBytes: bytes | None,  # noqa: N803
        userName: str | None,  # noqa: N803
        passwordInBytes: bytes | None,  # noqa: N803
    ) -> None:
        self.clientIdentifier = clientIdentifier
        self.willProperties = willProperties
        self.willTopic = willTopic
        self.willMessageInBytes = willMessageInBytes
        self.userName = userName
        self.passwordInBytes = passwordInBytes


class MqttSubscriptionOption:
    class RetainedHandlingPolicy:
        def __init__(self, value: int) -> None:
            self.value = value

        def __eq__(self, other: object) -> bool:
            return isinstance(other, type(self)) and self.value == other.value

    SEND_AT_SUBSCRIBE = RetainedHandlingPolicy(0)
    SEND_AT_SUBSCRIBE_IF_NOT_YET_EXISTS = RetainedHandlingPolicy(1)
    SEND_AT_LATEST_SUBSCRIBE = RetainedHandlingPolicy(2)
    DO_NOT_SEND_AT_SUBSCRIBE = RetainedHandlingPolicy(3)

    def __init__(self, qos: Any, noLocal: bool, retainAsPublished: bool, retainedHandling: Any) -> None:
        self.qos = qos
        self.noLocal = noLocal
        self.retainAsPublished = retainAsPublished
        self.retainedHandling = retainedHandling

    @staticmethod
    def onlyFromQos(qos: Any) -> "MqttSubscriptionOption":
        return MqttSubscriptionOption(qos, False, False, MqttSubscriptionOption.SEND_AT_SUBSCRIBE)


class MqttTopicSubscription:
    def __init__(self, topicFilter: str, qualityOfService: Any = None, option: Any = None) -> None:
        if option is None:
            option = MqttSubscriptionOption.onlyFromQos(qualityOfService)
        self.topicFilter = topicFilter
        self.option = option

    def topicName(self) -> str:  # noqa: N802
        return self.topicFilter

    def qualityOfService(self) -> Any:  # noqa: N802
        return self.option.qos


class MqttSubscribePayload:
    def __init__(self, topicSubscriptions: list[MqttTopicSubscription]) -> None:  # noqa: N803
        self.topicSubscriptions = topicSubscriptions


class MqttSubAckPayload:
    def __init__(self, reasonCodes) -> None:  # noqa: N803
        """MqttSubAckPayload(int...) or (Iterable<Integer>): a null element of the iterable
        stops the copy, as Java's loop breaks there."""
        if isinstance(reasonCodes, int):
            codes = [reasonCodes]
        else:
            codes = []
            for v in reasonCodes:  # noqa: A002
                if v is None:
                    break
                codes.append(v)
        self.reasonCodes = codes

    def grantedQoSLevels(self) -> list[int]:  # noqa: N802
        from fastbee.app.mqtt.codec.mqtt_qos import MqttQoS

        qosLevels = []
        for code in self.reasonCodes:
            if code > MqttQoS.EXACTLY_ONCE.value:
                qosLevels.append(MqttQoS.FAILURE.value)
            else:
                qosLevels.append(code)
        return qosLevels


class MqttUnsubscribePayload:
    def __init__(self, topics: list[str]) -> None:  # noqa: N803
        self.topics = topics


class MqttUnsubAckPayload:
    def __init__(self, unsubscribeReasonCodes: list[int] | None = None) -> None:  # noqa: N803
        self.unsubscribeReasonCodes = unsubscribeReasonCodes
