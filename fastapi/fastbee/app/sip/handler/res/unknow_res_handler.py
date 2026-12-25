"""com.fastbee.sip.handler.res.UnknowResHandler (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/handler/res/UnknowResHandler.java):
a response no handler claims — a warning; not registered, as in Java."""

from __future__ import annotations

import logging

from fastbee.app.sip.handler.i_res_handler import IResHandler

log = logging.getLogger("com.fastbee.sip.handler.res.UnknowResHandler")


class UnknowResHandler(IResHandler):
    def processMsg(self, evt) -> None:  # noqa: N802
        log.warning("Unknow Response! ReasonPhrase:%s", evt.getResponse().getReasonPhrase())
