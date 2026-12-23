"""com.fastbee.iot.util.SnowflakeIdWorker (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/util/SnowflakeIdWorker.java):
64-bit ids of millisecond, worker and sequence.  FunctionInvoke builds one with worker 2 to name
each service invocation."""

from __future__ import annotations

import threading
import time

from fastbee.web.errors import JavaError

BEGIN_TS = 1577808000000  # 开始时间：2020-01-01 00:00:00
_WORKER_ID_BITS = 10
_SEQUENCE_BITS = 12
_TIMESTAMP_LEFT_OFFSET = _WORKER_ID_BITS + _SEQUENCE_BITS  # 时间戳左移22位
_WORKER_ID_LEFT_OFFSET = _SEQUENCE_BITS  # 业务ID左移12位


class SnowflakeIdWorker:
    def __init__(self, worker_id: int):
        max_worker_id = -1 ^ (-1 << _WORKER_ID_BITS)
        if worker_id > max_worker_id or worker_id < 0:
            raise JavaError(
                "WorkerId必须大于或等于0且小于或等于%d" % max_worker_id, "java.lang.IllegalArgumentException"
            )
        self.worker_id = worker_id
        self.sequence = 0  # 毫秒内序列，12位
        self.last_timestamp = -1  # 上一次生成的ID的时间戳，同一个worker中
        self._lock = threading.Lock()

    def nextId(self) -> int:  # noqa: N802
        with self._lock:
            max_sequence = -1 ^ (-1 << _SEQUENCE_BITS)
            ts = int(time.time() * 1000)
            if ts < self.last_timestamp:
                raise JavaError(
                    "系统时钟回退了%d毫秒" % (self.last_timestamp - ts), "java.lang.RuntimeException"
                )
            if ts == self.last_timestamp:  # 同一时间内，则计算序列号
                self.sequence += 1
                if self.sequence > max_sequence:  # 序列号溢出
                    ts = self._tilNextMillis(self.last_timestamp)
                    self.sequence = 0
            else:
                self.sequence = 0  # 时间戳改变，重置序列号
            self.last_timestamp = ts
            return (
                (ts - BEGIN_TS) << _TIMESTAMP_LEFT_OFFSET
                | self.worker_id << _WORKER_ID_LEFT_OFFSET
                | self.sequence
            )

    def _tilNextMillis(self, last_timestamp: int) -> int:  # noqa: N802
        """阻塞到下一个毫秒"""
        ts = int(time.time() * 1000)
        while ts <= last_timestamp:
            ts = int(time.time() * 1000)
        return ts
