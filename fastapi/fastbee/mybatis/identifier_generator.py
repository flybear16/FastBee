"""com.baomidou.mybatisplus.core.incrementer.IdentifierGenerator: the MyBatis-Plus snowflake
(DefaultIdentifierGenerator over Sequence: the Twitter epoch, 5 bits of datacenter, 5 of worker,
12 of sequence).  The generator draws the menu ids of a preview from it."""

from __future__ import annotations

import threading
import time

_TWEPOCH = 1288834974657
_WORKER_BITS = 5
_DATACENTER_BITS = 5
_SEQUENCE_BITS = 12


class DefaultIdentifierGenerator:
    def __init__(self, worker_id: int = 0, datacenter_id: int = 0) -> None:
        self.worker_id = worker_id
        self.datacenter_id = datacenter_id
        self.sequence = 0
        self.last_timestamp = -1
        self._lock = threading.Lock()

    def nextId(self, entity) -> int:  # noqa: N802  # entity: unused by the snowflake
        with self._lock:
            timestamp = int(time.time() * 1000)
            if timestamp < self.last_timestamp:
                timestamp = self.last_timestamp
            if timestamp == self.last_timestamp:
                self.sequence = (self.sequence + 1) & ((1 << _SEQUENCE_BITS) - 1)
                if self.sequence == 0:
                    while timestamp <= self.last_timestamp:
                        timestamp = int(time.time() * 1000)
            else:
                self.sequence = 0
            self.last_timestamp = timestamp
            return (
                ((timestamp - _TWEPOCH) << (_WORKER_BITS + _DATACENTER_BITS + _SEQUENCE_BITS))
                | (self.datacenter_id << (_WORKER_BITS + _SEQUENCE_BITS))
                | (self.worker_id << _SEQUENCE_BITS)
                | self.sequence
            )
