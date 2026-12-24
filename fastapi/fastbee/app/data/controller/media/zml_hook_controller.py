"""com.fastbee.data.controller.media.ZmlHookController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/media/ZmlHookController.java):
流媒体Hook."""

from __future__ import annotations

from fastbee.web import container
from fastbee.web.jackson import HashMap
from fastbee.web.servlet import ResponseEntity

UNAUTHORIZED = 401  # org.springframework.http.HttpStatus.UNAUTHORIZED
OK = 200  # org.springframework.http.HttpStatus.OK


class ZmlHookController:
    def __init__(self) -> None:
        self.zmlHookService = container.bean("com.fastbee.sip.service.IZmlHookService")  # @Autowired  # noqa: N806
        self.mediaAccessTokens = container.bean(  # @Autowired  # noqa: N806
            "com.fastbee.sip.service.MediaAccessTokens"
        )

    def onHttpAccess(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onHttpAccess)

    def onPlay(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onPlay)

    def onPublish(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onPublish)

    def onStreamNoneReader(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onStreamNoneReader)

    def onStreamNotFound(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onStreamNotFound)

    def onStreamChanged(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onStreamChanged)

    def onFlowReport(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onFlowReport)

    def onRtpServerTimeout(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onRtpServerTimeout)

    def onSendRtpStopped(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onSendRtpStopped)

    def onRecordMp4(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onRecordMp4)

    def onServerStarted(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onServerStarted)

    def onServerKeepalive(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onServerKeepalive)

    def onServerExited(self, json: HashMap, token: str | None) -> ResponseEntity:  # noqa: N802, A002
        return self.handle(json, token, self.zmlHookService.onServerExited)

    def handle(self, body: HashMap | None, token: str | None, handler) -> ResponseEntity:  # noqa: A003
        if body is None or not self.mediaAccessTokens.allowsHook(_string(body, "mediaServerId"), token):
            denied = HashMap()
            denied["code"] = 401
            denied["msg"] = "Unauthorized media server"
            return ResponseEntity(_to_string(denied), UNAUTHORIZED)
        return ResponseEntity(_to_string(handler(body)), OK)


def _string(body: HashMap, key: str) -> str | None:  # noqa: N802
    from fastbee.fastjson import get_string

    return get_string(body, key)


def _to_string(jsonObject: HashMap) -> str:  # noqa: N802
    """com.alibaba.fastjson.JSONObject.toString(): the object as JSON text, insertion order."""
    from fastbee.fastjson import dumps

    return dumps(jsonObject, class_names=False)
