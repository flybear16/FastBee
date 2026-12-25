"""com.fastbee.mq.redischannel.listen.DeviceOtherListen (springboot/fastbee-gateway/fastbee-mq/src/main/java/com/fastbee/mq/redischannel/listen/DeviceOtherListen.java):
the @Async consumer of the uplink queue, started by StartBoot: a while-true take() loop on its
own thread — the port's services and database engine are thread-bound, and the consumer thread
is a worker thread like Java's deviceOtherMsgTask pool."""

from __future__ import annotations

import logging
import threading

from fastbee.web import container

log = logging.getLogger("fastbee.DeviceOtherListen")


class DeviceOtherListen:
    def __init__(self) -> None:
        self.otherMsgConsumer = container.bean(  # noqa: N815
            "com.fastbee.mq.redischannel.consumer.DeviceOtherMsgConsumer"
        )
        self._started = False

    def listen(self) -> None:
        """The @Async call returns at once; the loop runs on the pool.  Java's consume() is
        @Async too — every message its own task — the journey feeds one message at a time, so
        the in-order loop consumes the same rows."""
        if self._started:
            return
        self._started = True

        def loop() -> None:
            while True:
                try:
                    from fastbee.app.mq.redischannel.queue.device_other_queue import DeviceOtherQueue

                    reportBo = DeviceOtherQueue.take()  # noqa: N806
                    self.otherMsgConsumer.consume(reportBo)
                except Exception:  # noqa: BLE001 -- catch (Exception e) of the loop body
                    log.error("=>emq数据转发异常")

        thread = threading.Thread(target=loop, daemon=True, name="deviceOtherMsgTask")
        thread.start()
