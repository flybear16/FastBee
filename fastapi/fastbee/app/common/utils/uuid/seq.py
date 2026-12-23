"""com.fastbee.common.utils.uuid.Seq (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/uuid/Seq.java).

A process-wide counter behind a timestamp: ``yyyyMMddHHmmss`` + ``A`` + three digits that start
at 1 when the process boots and wrap at 999."""

from __future__ import annotations

import threading

from fastbee.app.common.utils import date_utils
from fastbee.app.common.utils.string_utils import padl

commSeqType = "COMMON"
uploadSeqType = "UPLOAD"

_lock = threading.Lock()
_counters = {commSeqType: 1, uploadSeqType: 1}
machineCode = "A"


def getId(seqType: str = commSeqType) -> str:  # noqa: N802
    counter = _counters[uploadSeqType] if uploadSeqType == seqType else _counters[commSeqType]
    with _lock:
        # the value first, then the increment; the counter starts over once it reaches 1000
        value = counter
        counter += 1
        if counter >= 1000:
            counter = 1
        _counters[uploadSeqType if uploadSeqType == seqType else commSeqType] = counter
    return date_utils.dateTimeNow() + machineCode + padl(value, 3)
