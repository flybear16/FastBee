"""The handler components of the SIP server (the @Component classes under handler/): built once
the listener exists, each registering its method with the IGBListener as its afterPropertiesSet
does in Java.  The message handlers of MESSAGE register with the MessageRequestProcessor."""

from __future__ import annotations

import logging

from fastbee.web import container

log = logging.getLogger("fastbee")

_done = False


def register() -> None:
    """Spring instantiating the components; a second call changes nothing."""
    global _done
    if _done:
        return
    _done = True
    from fastbee.app.sip.handler.req.ack_req_handler import AckReqHandler
    from fastbee.app.sip.handler.req.bye_req_handler import ByeReqHandler
    from fastbee.app.sip.handler.req.cancel_req_handler import CancelReqHandler
    from fastbee.app.sip.handler.req.invite_req_handler import InviteReqHandler
    from fastbee.app.sip.handler.req.register_req_handler import RegisterReqHandler
    from fastbee.app.sip.handler.req.unknow_req_handler import UnknowReqHandler
    from fastbee.app.sip.handler.res.bye_res_handler import ByeResHandler
    from fastbee.app.sip.handler.res.cancel_res_handler import CancelResHandler
    from fastbee.app.sip.handler.res.invite_res_handler import InviteResHandler
    from fastbee.app.sip.handler.res.unknow_res_handler import UnknowResHandler

    for klass in (RegisterReqHandler, InviteReqHandler, ByeReqHandler, AckReqHandler, CancelReqHandler, UnknowReqHandler):
        klass()
    from fastbee.app.sip.handler.req.message.message_request_processor import MessageRequestProcessor  # noqa: PLC0415
    from fastbee.app.sip.handler.req.message.notify.cmdType.alarm_handler import AlarmHandler  # noqa: PLC0415
    from fastbee.app.sip.handler.req.message.notify.cmdType.keepalive_handler import KeepaliveHandler  # noqa: PLC0415
    from fastbee.app.sip.handler.req.message.notify.cmdType.media_status_handler import MediaStatusHandler  # noqa: PLC0415
    from fastbee.app.sip.handler.req.message.notify.cmdType.mobile_position_handler import (
        MobilePositionHandler,  # noqa: PLC0415
    )
    from fastbee.app.sip.handler.req.message.notify.notify_message_handler import NotifyMessageHandler  # noqa: PLC0415
    from fastbee.app.sip.handler.req.message.response.cmdType.alarm_r_handler import AlarmRHandler  # noqa: PLC0415
    from fastbee.app.sip.handler.req.message.response.cmdType.catalog_handler import CatalogHandler  # noqa: PLC0415
    from fastbee.app.sip.handler.req.message.response.cmdType.config_download_handler import (
        ConfigDownloadHandler,  # noqa: PLC0415
    )
    from fastbee.app.sip.handler.req.message.response.cmdType.device_config_handler import DeviceConfigHandler  # noqa: PLC0415
    from fastbee.app.sip.handler.req.message.response.cmdType.device_control_handler import (
        DeviceControlHandler,  # noqa: PLC0415
    )
    from fastbee.app.sip.handler.req.message.response.cmdType.device_info_handler import DeviceInfoHandler  # noqa: PLC0415
    from fastbee.app.sip.handler.req.message.response.cmdType.device_status_handler import DeviceStatusHandler  # noqa: PLC0415
    from fastbee.app.sip.handler.req.message.response.cmdType.mobile_position_r_handler import (
        MobilePositionRHandler,  # noqa: PLC0415
    )
    from fastbee.app.sip.handler.req.message.response.response_message_handler import ResponseMessageHandler  # noqa: PLC0415

    processor = MessageRequestProcessor()  # registers itself for MESSAGE
    notify = NotifyMessageHandler(processor)  # registers itself for the Notify root element
    for klass in (KeepaliveHandler, AlarmHandler, MobilePositionHandler, MediaStatusHandler):
        klass(notify)  # each registers itself for its CmdType
    response = ResponseMessageHandler(processor)  # ... for the Response root element
    for klass in (
        AlarmRHandler,
        CatalogHandler,
        ConfigDownloadHandler,
        DeviceConfigHandler,
        DeviceControlHandler,
        DeviceInfoHandler,
        DeviceStatusHandler,
        MobilePositionRHandler,
    ):
        klass(response)
    for res_klass in (InviteResHandler, ByeResHandler, CancelResHandler, UnknowResHandler):
        res_klass()


def reset() -> None:
    """Tests: the components are built again on the next register()."""
    global _done
    _done = False
    container.reset()
    from fastbee.app.sip.handler.req.message.message_request_processor import resetHandlers  # noqa: PLC0415

    resetHandlers()


__all__ = ["register", "reset"]
