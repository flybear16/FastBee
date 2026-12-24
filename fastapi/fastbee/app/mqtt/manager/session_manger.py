"""com.fastbee.mqtt.manager.SessionManger (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/manager/SessionManger.java):
会话管理类, the session lifecycle and the device online/offline side effects a connect,
a DISCONNECT or the kick-out endpoint produce."""

from __future__ import annotations

import logging

from fastbee.app.base.session.session import Session
from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.enums.device_status import DeviceStatus
from fastbee.app.common.utils.string_utils import isEmpty
from fastbee.app.mqtt.codec.mqtt_message_type import MqttMessageType
from fastbee.web import container
from fastbee.web.errors import ServiceException

log = logging.getLogger("fastbee.SessionManger")


class SessionManger:
    # private static ISessionStore sessionStore = SpringUtils.getBean(ISessionStore.class)
    # private static MqttRemoteManager remoteManager = SpringUtils.getBean(MqttRemoteManager.class)
    # private static IDeviceCache deviceCache = SpringUtils.getBean(IDeviceCache.class)
    # — the container's singletons, read at each call like SpringUtils.getBean answers

    # /** mqtt新客户连接 */
    @staticmethod
    def buildSession(clientId: str, session: Session) -> None:  # noqa: N802
        log.debug("=>新客户端连接，clientId=%s", clientId)
        if isEmpty(clientId) or SessionManger._handle_context(session):
            log.error("=>客户端id为空或者session未注册!")
            return

        sessionStore = container.bean("com.fastbee.base.service.ISessionStore")
        sessionStore.storeSession(clientId, session)
        # contextMap.put(session.getHandlerContext(), session)
        # /*更新客户端在平台的最新响应时间*/
        from fastbee.app.mqtt.manager.client_manager import ClientManager

        ClientManager.updatePing(clientId)
        # /*发送MQ，设备上线*/
        from fastbee.app.mqtt.utils.mqtt_message_utils import MqttMessageUtils

        statusBo = MqttMessageUtils.buildStatusMsg(
            session.handlerContext, session.clientId, DeviceStatus.ONLINE, session.ip
        )
        if (
            not statusBo.serialNumber.startswith(FastBeeConstant.SERVER.WM_PREFIX)
            and not statusBo.serialNumber.startswith(FastBeeConstant.SERVER.WS_PREFIX)
            and not statusBo.serialNumber.startswith(FastBeeConstant.SERVER.FAST_PHONE)
        ):
            deviceCache = container.bean("com.fastbee.iot.service.cache.IDeviceCache")
            deviceCache.updateDeviceStatusCache(statusBo)
            remoteManager = container.bean("com.fastbee.mqtt.manager.MqttRemoteManager")
            remoteManager.pushDeviceStatus(-1, statusBo.serialNumber, statusBo.status)

    # /** 根据客户端id移除客户端 */
    @staticmethod
    def removeClient(clientId: str | None) -> None:  # noqa: N802
        log.debug("=>移除客户端,clientId=%s", clientId)
        try:
            if (
                isEmpty(clientId)
                or not container.bean("com.fastbee.base.service.ISessionStore").containsKey(clientId)
                or clientId.endswith(FastBeeConstant.SERVER.WS_PREFIX)
                or clientId.endswith(FastBeeConstant.SERVER.FAST_PHONE)
            ):
                return
            sessionStore = container.bean("com.fastbee.base.service.ISessionStore")
            session = sessionStore.getSession(clientId)
            if SessionManger._handle_context(session):
                log.error("移除客户端失败,客户端未注册!")
                return
            # 关闭通道
            session.handlerContext.close()
            # 移除client
            sessionStore.cleanSession(clientId)
            session.mqttMessageType = MqttMessageType.DISCONNECT
            # 发送至MQ,设备下线
            from fastbee.app.mqtt.utils.mqtt_message_utils import MqttMessageUtils

            statusBo = MqttMessageUtils.buildStatusMsg(
                session.handlerContext, session.clientId, DeviceStatus.OFFLINE, session.ip
            )
            if (
                not statusBo.serialNumber.startswith(FastBeeConstant.SERVER.WM_PREFIX)
                and not statusBo.serialNumber.startswith(FastBeeConstant.SERVER.WS_PREFIX)
            ):
                deviceCache = container.bean("com.fastbee.iot.service.cache.IDeviceCache")
                deviceCache.updateDeviceStatusCache(statusBo)
                remoteManager = container.bean("com.fastbee.mqtt.manager.MqttRemoteManager")
                remoteManager.pushDeviceStatus(-1, statusBo.serialNumber, statusBo.status)
        except Exception as e:  # noqa: BLE001 -- catch (Exception e), a wrapped ServiceException included
            from fastbee.web.errors import get_message

            raise ServiceException("移除客户端失败,message=" + get_message(e)) from e

    # /** 根据客户通道移除客户端 */
    @staticmethod
    def removeContextByContext(ctx) -> None:  # noqa: N802
        from fastbee.app.base.util.attribute_utils import AttributeUtils

        try:
            # /*获取*/
            session = AttributeUtils.getSession(ctx.channel())
            if SessionManger._handle_context(session):
                log.error("=>客户端通道不存在!移除失败")
                return
            container.bean("com.fastbee.base.service.ISessionStore").cleanSession(session.clientId)
            session.mqttMessageType = MqttMessageType.DISCONNECT
            # 发送至MQ,设备下线
            from fastbee.app.mqtt.utils.mqtt_message_utils import MqttMessageUtils

            statusBo = MqttMessageUtils.buildStatusMsg(
                session.handlerContext, session.clientId, DeviceStatus.OFFLINE, session.ip
            )
            if (
                not statusBo.serialNumber.startswith(FastBeeConstant.SERVER.WM_PREFIX)
                and not statusBo.serialNumber.startswith(FastBeeConstant.SERVER.WS_PREFIX)
            ):
                deviceCache = container.bean("com.fastbee.iot.service.cache.IDeviceCache")
                deviceCache.updateDeviceStatusCache(statusBo)
                remoteManager = container.bean("com.fastbee.mqtt.manager.MqttRemoteManager")
                remoteManager.pushDeviceStatus(-1, statusBo.serialNumber, statusBo.status)
        except Exception as e:  # noqa: BLE001
            log.error("=>移除客户端失败=%s", get_message_of(e))

    # /** ping判定时间超时 */
    @staticmethod
    def pingTimeout(clientId: str) -> None:  # noqa: N802
        try:
            SessionManger.removeClient(clientId)
        except Exception as e:  # noqa: BLE001
            raise ServiceException("移除超时客户端失败") from e

    # /** 根据clientId获取客户通道 */
    @staticmethod
    def getSession(clientId: str | None) -> Session | None:  # noqa: N802
        return container.bean("com.fastbee.base.service.ISessionStore").getSession(clientId)

    # /** 校验Session已经注册通道 */
    @staticmethod
    def _handle_context(session: Session | None) -> bool:
        if session is None or session.handlerContext is None:
            return True
        return False


def get_message_of(error: Exception) -> str | None:
    from fastbee.web.errors import get_message

    return get_message(error)
