"""com.fastbee.sip.handler.req.message.MessageRequestProcessor (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/req/message/MessageRequestProcessor.java):
the MESSAGE of a device — 404 "device X not found" when no sip_device row has the From user,
400 "content is null" without a body, 400 with the parser's message on a malformed one, 415
"Unsupported message type, must Control/Notify/Query/Response" for a root element without a
handler, else the handler of the root element (Notify, Response).  The parser's 400 is sent
and the handler then stumbles over the null element, as Java does with assertions off."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.req.req_abstract_handler import ReqAbstractHandler
from fastbee.app.sip.server import sip_layer
from fastbee.app.sip.server.jain_sip import (
    InvalidArgumentException,
    ParseException,
    Response,
    SipException,
)
from fastbee.app.sip.util.sip_util import getUserIdFromFromHeader
from fastbee.web import container
from fastbee.web.errors import JavaError

log = logging.getLogger("com.fastbee.sip.handler.req.message.MessageRequestProcessor")


class MessageRequestProcessor(ReqAbstractHandler):
    messageHandlerMap: dict[str, object] = {}  # static: one registry for the root elements

    def __init__(self) -> None:
        super().__init__()
        self.sipDeviceService = container.bean("com.fastbee.sip.service.ISipDeviceService")  # noqa: N815
        self.sipListener = sip_layer.gbListener()  # noqa: N815  # the IGBListener bean
        self.afterPropertiesSet()  # @Component: registers itself for MESSAGE

    def addHandler(self, name: str, handler) -> None:  # noqa: N802
        MessageRequestProcessor.messageHandlerMap[name] = handler

    def afterPropertiesSet(self) -> None:  # noqa: N802
        self.sipListener.addRequestProcessor("MESSAGE", self)

    def processMsg(self, evt) -> None:  # noqa: N802
        sipRequest = evt.getRequest()  # noqa: N815
        deviceId = getUserIdFromFromHeader(sipRequest)  # noqa: N815
        serverTransaction = self.getServerTransaction(evt)  # noqa: N815
        # 查询设备是否存在
        device = self.sipDeviceService.selectSipDeviceBySipId(deviceId)
        try:
            if device is None:
                # 不存在则回复404
                self.responseAck(serverTransaction, Response.NOT_FOUND, "device " + deviceId + " not found")
                log.warning("[设备未找到 ]： %s", deviceId)
            else:
                rootElement = None  # noqa: N815
                try:
                    rootElement = self.getRootElement(evt)
                    if rootElement is None:
                        log.error("处理MESSAGE请求  未获取到消息体%s", evt.getRequest())
                        self.responseAck(serverTransaction, Response.BAD_REQUEST, "content is null")
                        return
                except JavaError as e:  # DocumentException
                    log.warning("解析XML消息内容异常", exc_info=e)
                    # 不存在则回复404
                    self.responseAck(serverTransaction, Response.BAD_REQUEST, e.message)
                name = rootElement.getName()  # assert rootElement != null: off without -ea
                messageHandler = MessageRequestProcessor.messageHandlerMap.get(name)
                if messageHandler is not None:
                    messageHandler.handlerCmdType(evt, device, rootElement)
                else:
                    # 不支持的message
                    # 不存在则回复415
                    self.responseAck(
                        serverTransaction,
                        Response.UNSUPPORTED_MEDIA_TYPE,
                        "Unsupported message type, must Control/Notify/Query/Response",
                    )
        except SipException as e:
            log.warning("SIP 回复错误", exc_info=e)
        except InvalidArgumentException as e:
            log.warning("参数无效", exc_info=e)
        except (ParseException, JavaError) as e:  # ParseException | SAXException
            if e.java_class not in ("java.text.ParseException", "org.xml.sax.SAXException"):
                raise
            log.warning("SIP回复时解析异常", exc_info=e)


def resetHandlers() -> None:  # noqa: N802
    """Tests: the static registry empties with the context."""
    MessageRequestProcessor.messageHandlerMap = {}


__all__ = ["MessageRequestProcessor", "resetHandlers"]
