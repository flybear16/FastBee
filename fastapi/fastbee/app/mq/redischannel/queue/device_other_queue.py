"""com.fastbee.mq.redischannel.queue.DeviceOtherQueue (springboot/fastbee-gateway/fastbee-mq/src/main/java/com/fastbee/mq/redischannel/queue/DeviceOtherQueue.java):
the uplink queue of the messages that are not property posts, a LinkedBlockingQueue."""

from __future__ import annotations

import queue

_queue: queue.Queue = queue.Queue()


class DeviceOtherQueue:
    @staticmethod
    def offer(dto) -> None:  # noqa: A003
        # /*元素加入队列,最后*/
        _queue.put(dto)

    @staticmethod
    def take():  # noqa: A003
        # /*取出队列元素 先进先出*/ — a blocking take
        return _queue.get()
