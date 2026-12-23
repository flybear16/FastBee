"""The date headers of a conditional request for a static resource, as the backend reads them.

Tomcat's Request.getDateHeader goes through FastHttpDateFormat.parseDate: three lenient
SimpleDateFormat patterns in Locale.US and GMT, tried in turn, the formatters made once and kept.
Where Tomcat refuses the value and it carries a parameter list, Spring's ServletWebRequest
parseDateValue reads the part before the first semicolon with three patterns of its own, a fresh
formatter each time.  tests/oracle/HttpDateOracle.java runs both over the jars' own classes.

The patterns are read by jackson_reader's SimpleDateFormat port, which refuses a year before 1
(java.util.Date has an era there); such a header reads as no date here.
"""

from __future__ import annotations

import datetime as dt

from fastbee.web import jackson_reader, zones

TOMCAT_FORMATS = (
    "EEE, dd MMM yyyy HH:mm:ss z",  # FastHttpDateFormat.RFC1123_DATE
    "EEEEEE, dd-MMM-yy HH:mm:ss zzz",  # the obsolete RFC 850 form
    "EEE MMMM d HH:mm:ss yyyy",  # the obsolete asctime form
)
SPRING_FORMATS = ("EEE, dd MMM yyyy HH:mm:ss zzz", "EEE, dd-MMM-yy HH:mm:ss zzz", "EEE MMM dd HH:mm:ss yyyy")
GMT = zones.row_of("GMT")
STARTED = dt.datetime.now(dt.timezone.utc)  # when Tomcat's formatters are made: at their first use


def _long(value: int) -> int:
    """A Java long's worth of an instant: the calendar's arithmetic wraps for a year beyond its range."""
    return ((value + 2**63) % 2**64) - 2**63


def _first(text: str, formats: tuple[str, ...], now: dt.datetime | None) -> int | None:
    for pattern in formats:
        try:
            day_number, time_ms, offset_ms = jackson_reader._sdf_fields(text, pattern, GMT, now)
        except (jackson_reader._ParseError, jackson_reader.UnsupportedValue):
            continue
        return _long(
            (day_number - jackson_reader._ANCHOR_ORDINAL) * 86400000 + time_ms - (offset_ms or 0)
        )  # no zone field: the formatter's GMT
    return None


def tomcat(value: str | None) -> int | None:
    """FastHttpDateFormat.parseDate: the value in milliseconds, None where it answers -1."""
    if value is None:
        return None
    return _first(value, TOMCAT_FORMATS, STARTED)


def spring(value: str | None) -> int | None:
    """ServletWebRequest.parseDateValue: a fresh formatter for every try, and nothing for a text
    shorter than three characters."""
    if value is None or len(value) < 3:
        return None
    return _first(value, SPRING_FORMATS, None)
