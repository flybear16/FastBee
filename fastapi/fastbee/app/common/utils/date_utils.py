"""com.fastbee.common.utils.DateUtils (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/DateUtils.java):
the members the ported code calls.

``parseDateToStr`` is ``new SimpleDateFormat(pattern).format(date)`` with the JVM's default
locale and zone, zh_CN and Asia/Shanghai on the oracle.  The month, weekday, era and am/pm
names are JDK 8's for that locale; its weeks run from Sunday and a week belongs to the year
that holds its Saturday; dates before 1582-10-15 are written with Julian month and day numbers,
as GregorianCalendar counts them.  Compared with the JDK itself in tests/test_sdf_oracle.py.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from fastbee.web.jackson import CUTOVER_ORDINAL, julian_fields, ordinal
from fastbee.web.zones import offset_at_wall, raw_offset, row_of

YYYY = "yyyy"
YYYY_MM = "yyyy-MM"
YYYY_MM_DD = "yyyy-MM-dd"
YYYYMMDDHHMMSS = "yyyyMMddHHmmss"
YYYY_MM_DD_HH_MM_SS = "yyyy-MM-dd HH:mm:ss"
SS_MM_HH_DD_HH_YY = "ssmmHHddMMyy"
YY_MM_DD_HH_MM_SS = "yy-MM-dd HH:mm:ss"

ZONE = row_of("Asia/Shanghai")

# JDK 8's DateFormatSymbols for zh_CN; the zone's names as JDK 8 prints them, standard and daylight time
ERAS = ("公元前", "公元")
MONTHS = ("一月", "二月", "三月", "四月", "五月", "六月", "七月", "八月", "九月", "十月", "十一月", "十二月")
WEEKDAYS = ("", "星期日", "星期一", "星期二", "星期三", "星期四", "星期五", "星期六")  # index 1 is Sunday
AM_PM = ("上午", "下午")
ZONE_NAMES = {False: ("CST", "中国标准时间"), True: ("CDT", "中国夏令时")}

PATTERN_LETTERS = "DEFGHKLMSWXYZadhkmsuwyz"  # the letters this JDK 8's SimpleDateFormat knows


def _is_letter(ch: str) -> bool:
    return len(ch) == 1 and ch.isascii() and ch.isalpha()


def _tokens(pattern: str) -> list[tuple[str, int | str]]:
    """The compiled pattern: ("letter", count) or ("text", characters), as SimpleDateFormat.compile."""
    out: list[tuple[str, int | str]] = []
    i, n = 0, len(pattern)
    while i < n:
        ch = pattern[i]
        if _is_letter(ch):
            if ch not in PATTERN_LETTERS:
                raise ValueError(f"Illegal pattern character '{ch}'")
            count = 1
            while i + count < n and pattern[i + count] == ch:
                count += 1
            if ch == "X" and count > 3:
                raise ValueError(f"invalid ISO 8601 format: length={count}")
            out.append((ch, count))
            i += count
        elif ch == "'":
            if i + 1 < n and pattern[i + 1] == "'":  # '' is a literal quote
                out.append(("text", "'"))
                i += 2
            else:
                start = i + 1
                while start < n:
                    if pattern[start] == "'":
                        if start + 1 < n and pattern[start + 1] == "'":  # '' inside quoted text
                            start += 2
                            continue
                        break
                    start += 1
                if start >= n:
                    raise ValueError("Unterminated quote")
                out.append(("text", pattern[i + 1 : start].replace("''", "'")))
                i = start + 1
        else:
            start = i
            while i < n and pattern[i] != "'" and not _is_letter(pattern[i]):
                i += 1
            out.append(("text", pattern[start:i]))
    return out


def _pad(value: int, width: int) -> str:
    return f"{value:0{width}d}" if value >= 0 else "-" + f"{-value:0{width}d}"


def _sunday_index(day_number: int) -> int:
    """Days since the Sunday of the week the day number lies in."""
    return dt.date.fromordinal(day_number).isoweekday() % 7


class _Fields:
    """What GregorianCalendar computes for a wall time in the app's zone."""

    def __init__(self, date: dt.datetime):
        self.day_number = date.date().toordinal()
        julian = self.day_number < CUTOVER_ORDINAL
        self.year, self.month, self.day = (
            julian_fields(self.day_number) if julian else (date.year, date.month, date.day)
        )
        self.hour, self.minute, self.second, self.milli = (
            date.hour,
            date.minute,
            date.second,
            date.microsecond // 1000,
        )
        self.weekday = dt.date.fromordinal(self.day_number).isoweekday()  # Monday 1 .. Sunday 7
        year_start = ordinal(self.year, 1, 1, julian)
        month_start = ordinal(self.year, self.month, 1, julian)
        self.day_of_year = self.day_number - year_start + 1
        self.week_of_month = (self.day_number - month_start + _sunday_index(month_start)) // 7 + 1
        self.day_of_week_in_month = (self.day - 1) // 7 + 1
        # the week belongs to the year of its Saturday, and is counted from the week that year starts in
        saturday = self.day_number + (6 - _sunday_index(self.day_number))
        self.week_year = (
            julian_fields(saturday)[0] if saturday < CUTOVER_ORDINAL else dt.date.fromordinal(saturday).year
        )
        jan_first = ordinal(self.week_year, 1, 1)
        jan_first = ordinal(self.week_year, 1, 1, True) if jan_first < CUTOVER_ORDINAL else jan_first
        self.week_of_year = (self.day_number - (jan_first - _sunday_index(jan_first))) // 7 + 1
        offset = offset_at_wall(ZONE, date)
        # daylight time is the zone's saving on top of its raw offset, not any other historic offset:
        # the local mean time before 1901 is not daylight time, JDK 8 agrees.  Every daylight era of
        # Asia/Shanghai saved one hour.
        self.daylight = offset == raw_offset(ZONE) + 3600
        minutes = abs(offset) // 60
        self.offset_hm = f"{'+' if offset >= 0 else '-'}{minutes // 60:02d}{minutes % 60:02d}"


def format_date(pattern: str, date: dt.datetime | dt.date) -> str:
    """SimpleDateFormat.format: the date is a proleptic-Gregorian wall time in the app's zone."""
    if not isinstance(date, dt.datetime):
        date = dt.datetime(date.year, date.month, date.day)
    fields = _Fields(date)
    out: list[str] = []
    for tag, arg in _tokens(pattern):
        if tag == "text":
            out.append(str(arg))
            continue
        count = int(arg)
        if tag == "G":
            out.append(ERAS[0 if fields.year < 1 else 1])
        elif tag in ("y", "Y"):
            value = fields.year if tag == "y" else fields.week_year
            out.append(_pad(value % 100 if count == 2 else value, count))
        elif tag in ("M", "L"):
            out.append(MONTHS[fields.month - 1] if count >= 3 else _pad(fields.month, count))
        elif tag == "d":
            out.append(_pad(fields.day, count))
        elif tag == "D":
            out.append(_pad(fields.day_of_year, count))
        elif tag == "E":
            out.append(WEEKDAYS[fields.weekday % 7 + 1])
        elif tag == "u":
            out.append(_pad(fields.weekday, count))
        elif tag == "F":
            out.append(_pad(fields.day_of_week_in_month, count))
        elif tag in ("w", "W"):
            out.append(_pad(fields.week_of_year if tag == "w" else fields.week_of_month, count))
        elif tag == "a":
            out.append(AM_PM[0 if fields.hour < 12 else 1])
        elif tag in ("H", "k", "K", "h"):
            hour = {
                "H": fields.hour,
                "k": fields.hour or 24,
                "K": fields.hour % 12,
                "h": fields.hour % 12 or 12,
            }[tag]
            out.append(_pad(hour, count))
        elif tag == "m":
            out.append(_pad(fields.minute, count))
        elif tag == "s":
            out.append(_pad(fields.second, count))
        elif tag == "S":
            out.append(_pad(fields.milli, count))
        elif tag == "z":
            out.append(ZONE_NAMES[fields.daylight][0 if count < 4 else 1])
        elif tag == "Z":  # every count: JDK 8's zh_CN has no colon form, and no seconds either
            out.append(fields.offset_hm)
        elif tag == "X":
            out.append(
                fields.offset_hm[:3]
                if count == 1
                else fields.offset_hm
                if count == 2
                else fields.offset_hm[:3] + ":" + fields.offset_hm[3:]
            )
    return "".join(out)


def dateTime(format: str, ts: str | None) -> dt.datetime | None:  # noqa: A002, N802
    """dateTime(format, ts): SimpleDateFormat(format).parse(ts) on a lenient calendar, the
    ParseException rethrown as a RuntimeException whose message is the parse exception's own
    toString.  A null ts is a NullPointerException, as parse(null) is."""
    from fastbee.web.errors import JavaError, NullPointerException

    if ts is None:
        raise NullPointerException(None)
    fields = _sdf_parse(format, ts)
    if fields is None:
        raise JavaError(
            'java.text.ParseException: Unparseable date: "' + ts + '"',
            "java.lang.RuntimeException",
        )
    return fields


def _sdf_parse(format: str, ts: str) -> dt.datetime | None:
    """SimpleDateFormat.parse: the fields the pattern reads, computed leniently; None where the
    text does not match.  A numeric field reads one digit more than its width when the next
    pattern field is not numeric, as the JDK's number parsing does; yy resolves inside the 80
    years around the year of the parse."""
    tokens = _tokens(format)
    pos = 0
    year = month = day = None
    hour = minute = second = milli = 0
    am_pm = None
    hour0 = None
    for index, (tag, arg) in enumerate(tokens):
        if tag == "text":
            if ts[pos : pos + len(arg)] != arg:
                return None
            pos += len(arg)
            continue
        count = int(arg)
        following = tokens[index + 1] if index + 1 < len(tokens) else None
        adjacent = following is not None and following[0] != "text"
        if tag in ("y", "Y", "M", "L", "d", "D", "H", "I", "k", "K", "h", "m", "s", "S", "u", "w", "F"):
            value, pos = _sdf_number(ts, pos, count if adjacent else None)
            if value is None:
                return None
        if tag in ("y", "Y"):
            year = value % 100 + _century_floor() if count == 2 else value
        elif tag in ("M", "L"):
            month = value
        elif tag == "d":
            day = value
        elif tag == "H":
            hour0 = value
        elif tag == "k":
            hour0 = value % 24
        elif tag == "K":
            am_pm, hour0 = 0, value % 12
        elif tag == "h":
            am_pm, hour0 = 1, value % 12
        elif tag == "m":
            minute = value
        elif tag == "s":
            second = value
        elif tag == "S":
            milli = value
        elif tag == "a":
            am_pm = 0 if ts[pos : pos + 2] == AM_PM[0][:2] else 1
            pos += len(AM_PM[am_pm])
        elif tag == "E":
            for name, number in WEEKDAYS.items():
                if ts[pos : pos + len(name)] == name:
                    pos += len(name)
                    break
            else:
                return None
        else:
            return None
    if hour0 is not None:
        hour = hour0 + (12 if am_pm == 1 else 0)
    # the fields the pattern does not read keep the epoch defaults, 1970-01-01 00:00 in the zone
    if year is None:
        year = 1970
    if month is None:
        month = 1
    moment = dt.datetime.combine(
        _lenient_date(year, month, 1 if day is None else day), dt.time()
    ) + dt.timedelta(hours=hour, minutes=minute, seconds=second, milliseconds=milli)
    return moment


def _sdf_number(ts: str, pos: int, width: int | None) -> tuple[int | None, int]:
    """A numeric field: one optional sign, then the width's digits or every digit there are."""
    start = pos
    sign = 1
    if pos < len(ts) and ts[pos] in "+-":
        sign = -1 if ts[pos] == "-" else 1
        pos += 1
    digits = ""
    while pos < len(ts) and ts[pos].isdigit() and (width is None or len(digits) < width):
        digits += ts[pos]
        pos += 1
    if not digits:
        return None, start
    return sign * int(digits), pos


def _century_floor() -> int:
    from fastbee.web.jackson import APP_TZ

    return dt.datetime.now(APP_TZ).year // 100 * 100


def _lenient_date(year: int, month: int, day: int) -> dt.date:
    """A lenient GregorianCalendar: month 13 is January of the next year and day 32 the first
    past the month's end, as Calendar's fields roll over."""
    total = year * 12 + (month - 1)
    month_start = dt.date(total // 12, total % 12 + 1, 1)
    return month_start + dt.timedelta(days=day - 1)


def parseDateToStr(format: str, value: Any) -> str:  # noqa: N802, A002
    """parseDateToStr(format, date): a Date is formatted, anything else is its toString()."""
    if value is None:
        return ""
    if isinstance(value, dt.datetime | dt.date):
        return format_date(format, value)
    return str(value)


# ---- now

_JVM_ZONE = dt.timezone(dt.timedelta(hours=8))  # the oracle's default zone, Asia/Shanghai


def getNowDate() -> dt.datetime:  # noqa: N802
    """new Date(): the current moment as the JVM's wall clock, which is what SimpleDateFormat formats."""
    return dt.datetime.now(_JVM_ZONE).replace(tzinfo=None)


def dateTimeNow(pattern: str = YYYYMMDDHHMMSS) -> str:  # noqa: N802
    return parseDateToStr(pattern, getNowDate())


def getDate() -> str:  # noqa: N802
    return dateTimeNow(YYYY_MM_DD)


def getTime() -> str:  # noqa: N802
    return dateTimeNow(YYYY_MM_DD_HH_MM_SS)


def datePath() -> str:  # noqa: N802
    """datePath(): the day as a path, 2018/08/08."""
    return parseDateToStr("yyyy/MM/dd", getNowDate())


def dateTimePath() -> str:
    """dateTime(): the day as 20180808."""
    return parseDateToStr("yyyyMMdd", getNowDate())


def getTimestamp() -> int:  # noqa: N802
    """getTimestamp(): the epoch in milliseconds; the JVM's zone is a fixed offset, so naive and
    wall-clock readings agree."""
    return int(_jvm_now().timestamp() * 1000)


def getTimestampSeconds() -> int:  # noqa: N802
    """getTimestampSeconds(): the epoch in seconds."""
    return int(_jvm_now().timestamp())


def _jvm_now() -> dt.datetime:
    return getNowDate().replace(tzinfo=_JVM_ZONE)


def millis_date(millis: int) -> dt.datetime:  # noqa: N802
    """new Date(long millis): the moment as the JVM's wall clock, naive."""
    return dt.datetime.fromtimestamp(millis / 1000, _JVM_ZONE).replace(tzinfo=None)
