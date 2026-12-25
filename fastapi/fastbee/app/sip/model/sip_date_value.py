"""com.fastbee.sip.model.SipDate (springboot/fastbee-server/sip-server/src/main/java/com/fastbee/sip/model/SipDate.java):
the SIPDate the Date header of a registration answer carries — SipDate(long timeMillis) and its
encode(), yyyy-MM-dd'T'HH:mm:ss.SSS in the default time zone.  The generated SipDate bean keeps
the field; this is the behavior beside it."""

from __future__ import annotations

import datetime


def encode(time_millis: int | None = None) -> str:
    """new SipDate(Calendar.getInstance(Locale.ENGLISH).getTimeInMillis()).encode()."""
    moment = datetime.datetime.fromtimestamp(
        (time_millis if time_millis is not None else _now_millis()) / 1000.0
    )
    return f"{moment.year:04d}-{moment.month:02d}-{moment.day:02d}T{moment.hour:02d}:{moment.minute:02d}:{moment.second:02d}.{moment.microsecond // 1000:03d}"


def _now_millis() -> int:
    import time

    return int(time.time() * 1000)
