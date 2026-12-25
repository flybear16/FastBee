"""org.quartz.CronExpression 2.3.2 (quartz-core/src/main/java/org/quartz/CronExpression.java): the
cron format the Quartz scheduler takes, read as its reader reads it.  The parser keeps the same
sets, refuses the same expressions with the same messages, and getTimeAfter searches for the
next fire time by the same steps; validated against the jar by tests/oracle/CronOracle.java.

The calendar of getTimeAfter is a lenient GregorianCalendar in the expression's zone (the
application zone here): a field set out of range rolls into the next one, as Calendar's does.
"""

from __future__ import annotations

import calendar
import datetime as dt
import itertools
import logging
import queue
import re
import threading
from typing import Any

from fastbee.web.errors import JavaError, NullPointerException

SECOND, MINUTE, HOUR, DAY_OF_MONTH, MONTH, DAY_OF_WEEK, YEAR = range(7)
ALL_SPEC_INT = 99  # '*'
NO_SPEC_INT = 98  # '?'
MAX_YEAR = dt.date.today().year + 100  # Calendar.getInstance().get(Calendar.YEAR) + 100, at class load

MONTHS = {
    name: number
    for number, name in enumerate(
        ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), 1
    )
}
DAYS = {"SUN": 1, "MON": 2, "TUE": 3, "WED": 4, "THU": 5, "FRI": 6, "SAT": 7}
_L_OPTION = re.compile(r"^L-[0-9]*[W]?")

log = logging.getLogger("fastbee.quartz")


class ParseException(JavaError):
    """java.text.ParseException as the parser raises it: a message and the offset."""

    def __init__(self, message: str, error_offset: int):
        super().__init__(message, "java.text.ParseException")
        self.error_offset = error_offset


class _JavaFault(Exception):
    """Another runtime exception of the parser (a String index or a NumberFormat), to be wrapped
    as buildExpression wraps it: "Illegal cron expression format (" + e.toString() + ")"."""

    def __init__(self, text: str):
        super().__init__(text)
        self.text = text


def _parse_int(text: str) -> int:
    """Integer.parseInt over a run of digits the parser took: any other text is its exception."""
    if not re.fullmatch(r"[+-]?\d+", text) or int(text) > 2**31 - 1 or int(text) < -(2**31):
        raise _JavaFault('java.lang.NumberFormatException: For input string: "%s"' % text)
    return int(text)


def _substring(text: str, begin: int, end: int) -> str:
    if begin < 0:
        raise _JavaFault(
            "java.lang.StringIndexOutOfBoundsException: String index out of range: " + str(begin)
        )
    if end > len(text):
        raise _JavaFault("java.lang.StringIndexOutOfBoundsException: String index out of range: " + str(end))
    return text[begin:end]


def _char(text: str, index: int) -> str:
    if index >= len(text):
        raise _JavaFault(
            "java.lang.StringIndexOutOfBoundsException: String index out of range: " + str(index)
        )
    return text[index]


def _tail(values: set[int], from_value: int) -> set[int]:
    """TreeSet.tailSet: the values from fromValue on."""
    return {value for value in values if value >= from_value}


class _Calendar:
    """The GregorianCalendar fields getTimeAfter reads and sets, over a wall-clock datetime in a
    zone of a fixed offset (the application zone): setting a field out of its range rolls the
    datetime forward, as a lenient Calendar recomputes it."""

    def __init__(self, when: dt.datetime):
        self.dt = when.replace(microsecond=0)

    def get(self, field: int) -> int:
        return {
            SECOND: self.dt.second,
            MINUTE: self.dt.minute,
            HOUR: self.dt.hour,
            DAY_OF_MONTH: self.dt.day,
            MONTH: self.dt.month - 1,
            YEAR: self.dt.year,
            DAY_OF_WEEK: (self.dt.weekday() + 1) % 7 + 1,  # Calendar's SUNDAY = 1
        }[field]

    def set(self, field: int, value: int) -> None:
        if field in (SECOND, MINUTE):  # lenient: the minute after 59 is the next hour's first
            if field == SECOND:
                extra, kept = divmod(value, 60)
                self.dt = self.dt.replace(second=0) + dt.timedelta(seconds=kept, minutes=extra)
            else:
                extra, kept = divmod(value, 60)
                self.dt = self.dt.replace(minute=0) + dt.timedelta(minutes=kept, hours=extra)
        elif field == HOUR:
            extra, hour = divmod(value, 24)
            self.dt = self.dt.replace(hour=hour) + dt.timedelta(days=extra)
        elif field == DAY_OF_MONTH:
            first = self.dt.replace(day=1)
            self.dt = first + dt.timedelta(days=value - 1)
        elif field == MONTH:  # 0-based, as Calendar's; 12 is January of the next year, -1 December before
            year, month = self.dt.year + value // 12, value % 12
            first = self.dt.replace(year=year, month=month + 1, day=1)
            self.dt = first + dt.timedelta(days=self.dt.day - 1)
        elif field == YEAR:
            try:
                self.dt = self.dt.replace(year=value)
            except ValueError:  # February 29th of another year: lenient, into March
                self.dt = self.dt.replace(year=value, month=2, day=28) + dt.timedelta(days=1)

    def add_year(self, years: int) -> None:
        self.set(YEAR, self.dt.year + years)

    def set_hour(self, hour: int) -> None:
        """setCalendarHour: the hour set, and set an hour later when the calendar did not keep it."""
        self.set(HOUR, hour)
        if self.get(HOUR) != hour and hour != 24:
            self.set(HOUR, hour + 1)


class CronExpression:
    def __init__(self, cron_expression: str | None) -> None:
        if cron_expression is None:
            raise NullPointerException("cronExpression cannot be null")
        self.cron_expression = _upper_us(cron_expression)
        self.seconds: set[int] = set()
        self.minutes: set[int] = set()
        self.hours: set[int] = set()
        self.days_of_month: set[int] = set()
        self.months: set[int] = set()
        self.days_of_week: set[int] = set()
        self.years: set[int] = set()
        self.lastday_of_week = False
        self.nth_day_of_week = 0
        self.lastday_of_month = False
        self.nearest_weekday = False
        self.lastday_offset = 0
        self.expression_parsed = False
        self._build_expression(self.cron_expression)

    @staticmethod
    def is_valid_expression(cron_expression: str | None) -> bool:  # noqa: N802
        try:
            CronExpression(cron_expression)
        except ParseException:
            return False
        return True

    @staticmethod
    def validate_expression(cron_expression: str | None) -> None:  # noqa: N802
        CronExpression(cron_expression)

    def __str__(self) -> str:
        return self.cron_expression

    # ---- parsing

    def _set_of(self, type_: int) -> set[int]:
        return {
            SECOND: self.seconds,
            MINUTE: self.minutes,
            HOUR: self.hours,
            DAY_OF_MONTH: self.days_of_month,
            MONTH: self.months,
            DAY_OF_WEEK: self.days_of_week,
            YEAR: self.years,
        }[type_]

    def _build_expression(self, expression: str) -> None:
        self.expression_parsed = True
        try:
            expr_on = SECOND
            tokens = [
                token.strip("".join(chr(code) for code in range(0x21)))
                for token in re.split(r"[ \t]+", expression)
                if token
            ]
            index = 0
            while index < len(tokens) and expr_on <= YEAR:
                expr = tokens[index]
                index += 1
                # throw an exception if L is used with other days of the month
                if expr_on == DAY_OF_MONTH and "L" in expr and len(expr) > 1 and "," in expr:
                    raise ParseException(
                        "Support for specifying 'L' and 'LW' with other days of the month is not implemented",
                        -1,
                    )
                # throw an exception if L is used with other days of the week
                if expr_on == DAY_OF_WEEK and "L" in expr and len(expr) > 1 and "," in expr:
                    raise ParseException(
                        "Support for specifying 'L' with other days of the week is not implemented", -1
                    )
                if expr_on == DAY_OF_WEEK and "#" in expr and expr.find("#", expr.find("#") + 1) != -1:
                    raise ParseException('Support for specifying multiple "nth" days is not implemented.', -1)
                for value in [item for item in expr.split(",") if item]:
                    self._store_expression_vals(0, value, expr_on)
                expr_on += 1

            if expr_on <= DAY_OF_WEEK:
                raise ParseException("Unexpected end of expression.", len(expression))
            if expr_on <= YEAR:
                self._store_expression_vals(0, "*", YEAR)

            day_of_m_spec = NO_SPEC_INT not in self.days_of_month
            day_of_w_spec = NO_SPEC_INT not in self.days_of_week
            if not day_of_m_spec or day_of_w_spec:
                if not day_of_w_spec or day_of_m_spec:
                    raise ParseException(
                        "Support for specifying both a day-of-week AND a day-of-month parameter is not implemented.",
                        0,
                    )
        except ParseException:
            raise
        except _JavaFault as fault:
            raise ParseException("Illegal cron expression format (" + fault.text + ")", 0) from None
        except Exception as error:  # noqa: BLE001
            raise ParseException(
                "Illegal cron expression format (java.lang." + type(error).__name__ + ")", 0
            ) from None

    def _store_expression_vals(self, pos: int, s: str, type_: int) -> int:
        incr = 0
        i = self._skip_white_space(pos, s)
        if i >= len(s):
            return i
        c = s[i]
        if "A" <= c <= "Z" and s != "L" and s != "LW" and not _L_OPTION.fullmatch(s):
            sub = _substring(s, i, i + 3)
            sval = -1
            eval_ = -1
            if type_ == MONTH:
                sval = MONTHS.get(sub, 0)
                if sval <= 0:
                    raise ParseException("Invalid Month value: '" + sub + "'", i)
                if len(s) > i + 3:
                    c = s[i + 3]
                    if c == "-":
                        i += 4
                        sub = _substring(s, i, i + 3)
                        eval_ = MONTHS.get(sub, 0)
                        if eval_ <= 0:
                            raise ParseException("Invalid Month value: '" + sub + "'", i)
            elif type_ == DAY_OF_WEEK:
                sval = DAYS.get(sub, -1)
                if sval < 0:
                    raise ParseException("Invalid Day-of-Week value: '" + sub + "'", i)
                if len(s) > i + 3:
                    c = s[i + 3]
                    if c == "-":
                        i += 4
                        sub = _substring(s, i, i + 3)
                        eval_ = DAYS.get(sub, -1)
                        if eval_ < 0:
                            raise ParseException("Invalid Day-of-Week value: '" + sub + "'", i)
                    elif c == "#":
                        try:
                            i += 4
                            self.nth_day_of_week = _parse_int(s[i:])
                            if self.nth_day_of_week < 1 or self.nth_day_of_week > 5:
                                raise ValueError()
                        except (_JavaFault, ValueError):
                            raise ParseException(
                                "A numeric value between 1 and 5 must follow the '#' option", i
                            ) from None
                    elif c == "L":
                        self.lastday_of_week = True
                        i += 1
            else:
                raise ParseException("Illegal characters for this position: '" + sub + "'", i)
            if eval_ != -1:
                incr = 1
            self._add_to_set(sval, eval_, incr, type_)
            return i + 3

        if c == "?":
            i += 1
            if (i + 1) < len(s) and s[i] != " " and s[i + 1] != "\t":
                raise ParseException("Illegal character after '?': " + _char(s, i), i)
            if type_ != DAY_OF_WEEK and type_ != DAY_OF_MONTH:
                raise ParseException("'?' can only be specified for Day-of-Month or Day-of-Week.", i)
            if type_ == DAY_OF_WEEK and not self.lastday_of_month:
                val = max(self.days_of_month) if self.days_of_month else None
                if val == NO_SPEC_INT:
                    raise ParseException("'?' can only be specified for Day-of-Month -OR- Day-of-Week.", i)
            self._add_to_set(NO_SPEC_INT, -1, 0, type_)
            return i

        if c == "*" or c == "/":
            if c == "*" and (i + 1) >= len(s):
                self._add_to_set(ALL_SPEC_INT, -1, incr, type_)
                return i + 1
            if c == "/" and ((i + 1) >= len(s) or s[i + 1] == " " or s[i + 1] == "\t"):
                raise ParseException("'/' must be followed by an integer.", i)
            if c == "*":
                i += 1
            c = _char(s, i)
            if c == "/":  # is an increment specified?
                i += 1
                if i >= len(s):
                    raise ParseException("Unexpected end of string.", i)
                incr = _parse_int(s[i:])  # getNumericValue: the rest of the item
                i += 1
                if incr > 10:
                    i += 1
                self._check_increment_range(incr, type_, i)
            else:
                incr = 1
            self._add_to_set(ALL_SPEC_INT, -1, incr, type_)
            return i
        if c == "L":
            i += 1
            after_l = i  # the offset of the L- error is the one after the '-'
            if type_ == DAY_OF_MONTH:
                self.lastday_of_month = True
            if type_ == DAY_OF_WEEK:
                self._add_to_set(7, 7, 0, type_)
            if type_ == DAY_OF_MONTH and len(s) > i:
                c = s[i]
                if c == "-":
                    value, i = self._get_value(0, s, i + 1)
                    self.lastday_offset = value
                    if self.lastday_offset > 30:
                        raise ParseException("Offset from last day must be <= 30", after_l + 1)
                if len(s) > i and s[i] == "W":
                    self.nearest_weekday = True
                    i += 1
            return i
        if "0" <= c <= "9":
            val = int(c)
            i += 1
            if i >= len(s):
                self._add_to_set(val, -1, -1, type_)
            else:
                c = s[i]
                if "0" <= c <= "9":
                    val, i = self._get_value(val, s, i)
                return self._check_next(i, s, val, type_)
            return i
        raise ParseException("Unexpected character: " + c, i)

    @staticmethod
    def _check_increment_range(incr: int, type_: int, idx_pos: int) -> None:
        if incr > 59 and type_ in (SECOND, MINUTE):
            raise ParseException("Increment > 60 : " + str(incr), idx_pos)
        if incr > 23 and type_ == HOUR:
            raise ParseException("Increment > 24 : " + str(incr), idx_pos)
        if incr > 31 and type_ == DAY_OF_MONTH:
            raise ParseException("Increment > 31 : " + str(incr), idx_pos)
        if incr > 7 and type_ == DAY_OF_WEEK:
            raise ParseException("Increment > 7 : " + str(incr), idx_pos)
        if incr > 12 and type_ == MONTH:
            raise ParseException("Increment > 12 : " + str(incr), idx_pos)

    def _check_next(self, pos: int, s: str, val: int, type_: int) -> int:
        end = -1
        i = pos
        if i >= len(s):
            self._add_to_set(val, end, -1, type_)
            return i
        c = s[pos]

        if c == "L":
            if type_ == DAY_OF_WEEK:
                if val < 1 or val > 7:
                    raise ParseException("Day-of-Week values must be between 1 and 7", -1)
                self.lastday_of_week = True
            else:
                raise ParseException("'L' option is not valid here. (pos=" + str(i) + ")", i)
            self._set_of(type_).add(val)
            return i + 1

        if c == "W":
            if type_ == DAY_OF_MONTH:
                self.nearest_weekday = True
            else:
                raise ParseException("'W' option is not valid here. (pos=" + str(i) + ")", i)
            if val > 31:
                raise ParseException(
                    "The 'W' option does not make sense with values larger than 31 (max number of days in a month)",
                    i,
                )
            self._set_of(type_).add(val)
            return i + 1

        if c == "#":
            if type_ != DAY_OF_WEEK:
                raise ParseException("'#' option is not valid here. (pos=" + str(i) + ")", i)
            i += 1
            try:
                self.nth_day_of_week = _parse_int(s[i:])
                if self.nth_day_of_week < 1 or self.nth_day_of_week > 5:
                    raise ValueError()
            except (_JavaFault, ValueError):
                raise ParseException(
                    "A numeric value between 1 and 5 must follow the '#' option", i
                ) from None
            self._set_of(type_).add(val)
            return i + 1

        if c == "-":
            i += 1
            c = _char(s, i)
            end = _parse_int(c)
            i += 1
            if i >= len(s):
                self._add_to_set(val, end, 1, type_)
                return i
            c = s[i]
            if "0" <= c <= "9":
                end, i = self._get_value(end, s, i)
            if i < len(s) and s[i] == "/":
                i += 1
                c = _char(s, i)
                v2 = _parse_int(c)
                i += 1
                if i >= len(s):
                    self._add_to_set(val, end, v2, type_)
                    return i
                c = s[i]
                if "0" <= c <= "9":
                    v3, i = self._get_value(v2, s, i)
                    self._add_to_set(val, end, v3, type_)
                    return i
                self._add_to_set(val, end, v2, type_)
                return i
            self._add_to_set(val, end, 1, type_)
            return i

        if c == "/":
            if (i + 1) >= len(s) or s[i + 1] == " " or s[i + 1] == "\t":
                raise ParseException("'/' must be followed by an integer.", i)
            i += 1
            c = _char(s, i)
            v2 = _parse_int(c)
            i += 1
            if i >= len(s):
                self._check_increment_range(v2, type_, i)
                self._add_to_set(val, end, v2, type_)
                return i
            c = s[i]
            if "0" <= c <= "9":
                at = i  # the range is reported at the increment's first digit
                v3, i = self._get_value(v2, s, i)
                self._check_increment_range(v3, type_, at)
                self._add_to_set(val, end, v3, type_)
                return i
            raise ParseException("Unexpected character '" + c + "' after '/'", i)

        self._add_to_set(val, end, 0, type_)
        return i + 1

    @staticmethod
    def _skip_white_space(i: int, s: str) -> int:
        while i < len(s) and s[i] in " \t":
            i += 1
        return i

    def _add_to_set(self, val: int, end: int, incr: int, type_: int) -> None:
        set_ = self._set_of(type_)
        if type_ in (SECOND, MINUTE):
            if (val < 0 or val > 59 or end > 59) and val != ALL_SPEC_INT:
                raise ParseException("Minute and Second values must be between 0 and 59", -1)
        elif type_ == HOUR:
            if (val < 0 or val > 23 or end > 23) and val != ALL_SPEC_INT:
                raise ParseException("Hour values must be between 0 and 23", -1)
        elif type_ == DAY_OF_MONTH:
            if (val < 1 or val > 31 or end > 31) and val != ALL_SPEC_INT and val != NO_SPEC_INT:
                raise ParseException("Day of month values must be between 1 and 31", -1)
        elif type_ == MONTH:
            if (val < 1 or val > 12 or end > 12) and val != ALL_SPEC_INT:
                raise ParseException("Month values must be between 1 and 12", -1)
        elif type_ == DAY_OF_WEEK:
            if (val == 0 or val > 7 or end > 7) and val != ALL_SPEC_INT and val != NO_SPEC_INT:
                raise ParseException("Day-of-Week values must be between 1 and 7", -1)

        if incr in (0, -1) and val != ALL_SPEC_INT:  # a single value, not a range
            set_.add(val if val != -1 else NO_SPEC_INT)
            return
        start_at = val
        stop_at = end
        if val == ALL_SPEC_INT and incr <= 0:
            incr = 1
            set_.add(ALL_SPEC_INT)  # put in a marker, but also fill values
        if type_ in (SECOND, MINUTE):
            stop_at = 59 if stop_at == -1 else stop_at
            start_at = 0 if start_at in (-1, ALL_SPEC_INT) else start_at
        elif type_ == HOUR:
            stop_at = 23 if stop_at == -1 else stop_at
            start_at = 0 if start_at in (-1, ALL_SPEC_INT) else start_at
        elif type_ == DAY_OF_MONTH:
            stop_at = 31 if stop_at == -1 else stop_at
            start_at = 1 if start_at in (-1, ALL_SPEC_INT) else start_at
        elif type_ == MONTH:
            stop_at = 12 if stop_at == -1 else stop_at
            start_at = 1 if start_at in (-1, ALL_SPEC_INT) else start_at
        elif type_ == DAY_OF_WEEK:
            stop_at = 7 if stop_at == -1 else stop_at
            start_at = 1 if start_at in (-1, ALL_SPEC_INT) else start_at
        elif type_ == YEAR:
            stop_at = MAX_YEAR if stop_at == -1 else stop_at
            start_at = 1970 if start_at in (-1, ALL_SPEC_INT) else start_at

        # if the end of the range is before the start, then we need to overflow into the next
        # day, month etc.
        maximum = -1
        if stop_at < start_at:
            maximum = {
                SECOND: 60,
                MINUTE: 60,
                HOUR: 24,
                MONTH: 12,
                DAY_OF_WEEK: 7,
                DAY_OF_MONTH: 31,
            }.get(type_)
            if maximum is None:
                raise _JavaFault(
                    "java.lang.IllegalArgumentException: "
                    + (
                        "Start year must be less than stop year"
                        if type_ == YEAR
                        else "Unexpected type encountered"
                    )
                )
            stop_at += maximum
        step = start_at
        while step <= stop_at:
            if maximum == -1:
                set_.add(step)  # ie: there's no max to overflow over
            else:
                value = step % maximum  # take the modulus to get the real value
                # 1-indexed ranges should not include 0, and should include their max
                if value == 0 and type_ in (MONTH, DAY_OF_WEEK, DAY_OF_MONTH):
                    value = maximum
                set_.add(value)
            step += incr if incr > 0 else 1

    @staticmethod
    def _get_value(v: int, s: str, i: int) -> tuple[int, int]:
        """getValue: the digits from i, joined to v; the position after them (one more at the end
        of the item)."""
        digits = str(v)
        c = _char(s, i)
        while "0" <= c <= "9":
            digits += c
            i += 1
            if i >= len(s):
                break
            c = s[i]
        return _parse_int(digits), (i if i < len(s) else i + 1)

    # ---- the next fire time

    def get_time_after(self, after_time: dt.datetime) -> dt.datetime | None:
        """getTimeAfter: the first moment after after_time the expression is satisfied by, or
        None when the search runs past the expression's years."""
        from fastbee.web.jackson import APP_TZ

        aware = after_time.tzinfo is not None
        after_full = after_time + dt.timedelta(seconds=1)  # move ahead one second, with its millis
        cl = _Calendar(after_full)
        got_one = False
        while not got_one:
            if cl.get(YEAR) > 2999:  # prevent endless loop...
                return None
            sec = cl.get(SECOND)
            st = _tail(self.seconds, sec)
            if st:
                sec = min(st)
            else:
                sec = min(self.seconds)
                cl.set(MINUTE, cl.get(MINUTE) + 1)
            cl.set(SECOND, sec)
            minute = cl.get(MINUTE)
            hr = cl.get(HOUR)
            # get minute
            st = _tail(self.minutes, minute)
            t = -1
            if st:
                t = minute
                minute = min(st)
            else:
                minute = min(self.minutes)
                hr += 1
            if minute != t:
                cl.set(SECOND, 0)
                cl.set(MINUTE, minute)
                cl.set_hour(hr)
                continue
            cl.set(MINUTE, minute)
            hr = cl.get(HOUR)
            day = cl.get(DAY_OF_MONTH)
            t = -1
            # get hour
            st = _tail(self.hours, hr)
            if st:
                t = hr
                hr = min(st)
            else:
                hr = min(self.hours)
                day += 1
            if hr != t:
                cl.set(SECOND, 0)
                cl.set(MINUTE, 0)
                cl.set(DAY_OF_MONTH, day)
                cl.set_hour(hr)
                continue
            cl.set(HOUR, hr)
            day = cl.get(DAY_OF_MONTH)
            mon = cl.get(MONTH) + 1
            tmon = mon
            t = -1
            # get day
            day_of_m_spec = NO_SPEC_INT not in self.days_of_month
            day_of_w_spec = NO_SPEC_INT not in self.days_of_week
            if day_of_m_spec and not day_of_w_spec:  # get day by day of month rule
                st = _tail(self.days_of_month, day)
                if self.lastday_of_month:
                    if not self.nearest_weekday:
                        t = day
                        day = self._last_day_of_month(mon, cl.get(YEAR)) - self.lastday_offset
                        if t > day:
                            mon += 1
                            if mon > 12:
                                mon = 1
                                tmon = 3333  # ensure test of mon != tmon further below fails
                                cl.add_year(1)
                            day = 1
                    else:
                        t = day
                        day = self._last_day_of_month(mon, cl.get(YEAR)) - self.lastday_offset
                        tcal = _Calendar(cl.dt)  # a fresh calendar: its month and year set from cl
                        tcal.set(SECOND, 0)
                        tcal.set(MINUTE, 0)
                        tcal.set(HOUR, 0)
                        tcal.set(DAY_OF_MONTH, day)
                        ldom = self._last_day_of_month(mon, cl.get(YEAR))
                        dow = tcal.get(DAY_OF_WEEK)
                        if dow == 7 and day == 1:  # SATURDAY
                            day += 2
                        elif dow == 7:
                            day -= 1
                        elif dow == 1 and day == ldom:  # SUNDAY
                            day -= 2
                        elif dow == 1:
                            day += 1
                        tcal.set(SECOND, sec)
                        tcal.set(MINUTE, minute)
                        tcal.set(HOUR, hr)
                        tcal.set(DAY_OF_MONTH, day)
                        if tcal.dt < after_full:  # nTime.before(afterTime)
                            day = 1
                            mon += 1
                elif self.nearest_weekday:
                    t = day
                    day = min(self.days_of_month)
                    tcal = _Calendar(cl.dt)
                    tcal.set(SECOND, 0)
                    tcal.set(MINUTE, 0)
                    tcal.set(HOUR, 0)
                    tcal.set(DAY_OF_MONTH, day)
                    ldom = self._last_day_of_month(mon, cl.get(YEAR))
                    dow = tcal.get(DAY_OF_WEEK)
                    if dow == 7 and day == 1:
                        day += 2
                    elif dow == 7:
                        day -= 1
                    elif dow == 1 and day == ldom:
                        day -= 2
                    elif dow == 1:
                        day += 1
                    tcal.set(SECOND, sec)
                    tcal.set(MINUTE, minute)
                    tcal.set(HOUR, hr)
                    tcal.set(DAY_OF_MONTH, day)
                    if tcal.dt < after_full:
                        day = min(self.days_of_month)
                        mon += 1
                elif st:
                    t = day
                    day = min(st)
                    # make sure we don't over-run a short month, such as february
                    last_day = self._last_day_of_month(mon, cl.get(YEAR))
                    if day > last_day:
                        day = min(self.days_of_month)
                        mon += 1
                else:
                    day = min(self.days_of_month)
                    mon += 1
                if day != t or mon != tmon:
                    cl.set(SECOND, 0)
                    cl.set(MINUTE, 0)
                    cl.set(HOUR, 0)
                    cl.set(DAY_OF_MONTH, day)
                    cl.set(MONTH, mon - 1)
                    continue
            elif day_of_w_spec and not day_of_m_spec:  # get day by day of week rule
                if self.lastday_of_week:  # are we looking for the last XXX day of the month?
                    dow = min(self.days_of_week)  # desired d-o-w
                    c_dow = cl.get(DAY_OF_WEEK)  # current d-o-w
                    days_to_add = 0
                    if c_dow < dow:
                        days_to_add = dow - c_dow
                    if c_dow > dow:
                        days_to_add = dow + (7 - c_dow)
                    l_day = self._last_day_of_month(mon, cl.get(YEAR))
                    if day + days_to_add > l_day:  # did we already miss the last one?
                        cl.set(SECOND, 0)
                        cl.set(MINUTE, 0)
                        cl.set(HOUR, 0)
                        cl.set(DAY_OF_MONTH, 1)
                        cl.set(MONTH, mon)  # no '- 1' here because we are promoting the month
                        continue
                    # find date of last occurrence of this day in this month...
                    while day + days_to_add + 7 <= l_day:
                        days_to_add += 7
                    day += days_to_add
                    if days_to_add > 0:
                        cl.set(SECOND, 0)
                        cl.set(MINUTE, 0)
                        cl.set(HOUR, 0)
                        cl.set(DAY_OF_MONTH, day)
                        cl.set(MONTH, mon - 1)  # '- 1' here because we are not promoting the month
                        continue
                elif self.nth_day_of_week != 0:
                    # are we looking for the Nth XXX day in the month?
                    dow = min(self.days_of_week)
                    c_dow = cl.get(DAY_OF_WEEK)
                    days_to_add = 0
                    if c_dow < dow:
                        days_to_add = dow - c_dow
                    elif c_dow > dow:
                        days_to_add = dow + (7 - c_dow)
                    day_shifted = days_to_add > 0
                    day += days_to_add
                    week_of_month = day // 7
                    if day % 7 > 0:
                        week_of_month += 1
                    days_to_add = (self.nth_day_of_week - week_of_month) * 7
                    day += days_to_add
                    if days_to_add < 0 or day > self._last_day_of_month(mon, cl.get(YEAR)):
                        cl.set(SECOND, 0)
                        cl.set(MINUTE, 0)
                        cl.set(HOUR, 0)
                        cl.set(DAY_OF_MONTH, 1)
                        cl.set(MONTH, mon)
                        continue
                    elif days_to_add > 0 or day_shifted:
                        cl.set(SECOND, 0)
                        cl.set(MINUTE, 0)
                        cl.set(HOUR, 0)
                        cl.set(DAY_OF_MONTH, day)
                        cl.set(MONTH, mon - 1)
                        continue
                else:
                    c_dow = cl.get(DAY_OF_WEEK)
                    dow = min(self.days_of_week)
                    st = _tail(self.days_of_week, c_dow)
                    if st:
                        dow = min(st)
                    days_to_add = 0
                    if c_dow < dow:
                        days_to_add = dow - c_dow
                    if c_dow > dow:
                        days_to_add = dow + (7 - c_dow)
                    l_day = self._last_day_of_month(mon, cl.get(YEAR))
                    if day + days_to_add > l_day:  # will we pass the end of the month?
                        cl.set(SECOND, 0)
                        cl.set(MINUTE, 0)
                        cl.set(HOUR, 0)
                        cl.set(DAY_OF_MONTH, 1)
                        cl.set(MONTH, mon)
                        continue
                    elif days_to_add > 0:  # are we switching days?
                        cl.set(SECOND, 0)
                        cl.set(MINUTE, 0)
                        cl.set(HOUR, 0)
                        cl.set(DAY_OF_MONTH, day + days_to_add)
                        cl.set(MONTH, mon - 1)
                        continue
            else:
                raise JavaError(
                    "Support for specifying both a day-of-week AND a day-of-month parameter is not implemented.",
                    "java.lang.UnsupportedOperationException",
                )

            cl.set(DAY_OF_MONTH, day)
            mon = cl.get(MONTH) + 1
            year = cl.get(YEAR)
            t = -1
            # test for expressions that never generate a valid fire date, but keep looping...
            if year > MAX_YEAR:
                return None
            # get month
            st = _tail(self.months, mon)
            if st:
                t = mon
                mon = min(st)
            else:
                mon = min(self.months)
                year += 1
            if mon != t:
                cl.set(SECOND, 0)
                cl.set(MINUTE, 0)
                cl.set(HOUR, 0)
                cl.set(DAY_OF_MONTH, 1)
                cl.set(MONTH, mon - 1)
                cl.set(YEAR, year)
                continue
            cl.set(MONTH, mon - 1)
            year = cl.get(YEAR)
            t = -1
            # get year
            st = _tail(self.years, year)
            if st:
                t = year
                year = min(st)
            else:
                return None  # ran out of years...
            if year != t:
                cl.set(SECOND, 0)
                cl.set(MINUTE, 0)
                cl.set(HOUR, 0)
                cl.set(DAY_OF_MONTH, 1)
                cl.set(MONTH, 0)
                cl.set(YEAR, year)
                continue
            cl.set(YEAR, year)
            got_one = True
        result = cl.dt
        return result.replace(tzinfo=APP_TZ) if aware else result

    def get_next_valid_time_after(self, date: dt.datetime) -> dt.datetime | None:  # noqa: N802
        return self.get_time_after(date)

    @staticmethod
    def _last_day_of_month(mon: int, year: int) -> int:
        return calendar.monthrange(year, mon)[1]


def _upper_us(text: str) -> str:
    """toUpperCase(Locale.US): ASCII letters only."""
    return "".join(chr(ord(char) - 32) if "a" <= char <= "z" else char for char in text)


# ---------------------------------------------------------------- the scheduler


class SchedulerException(JavaError):
    """org.quartz.SchedulerException: a checked exception, reported by the handler with its message."""

    def __init__(self, message: str, java_class: str = "org.quartz.SchedulerException"):
        super().__init__(message, java_class)


class JobPersistenceException(SchedulerException):
    def __init__(self, message: str):
        super().__init__(message, "org.quartz.JobPersistenceException")


class ObjectAlreadyExistsException(JobPersistenceException):
    def __init__(self, description: str):
        super().__init__(
            "Unable to store " + description + ", because one already exists with this identification."
        )


class Key:
    """org.quartz.utils.Key: a name in a group, DEFAULT when no group is given.  Prints as group.name."""

    def __init__(self, name: str | None, group: str | None = None):
        if name is None:
            raise JavaError("Name cannot be null.", "java.lang.IllegalArgumentException")
        self.name = name
        self.group = "DEFAULT" if group is None else group

    def __str__(self) -> str:
        return self.group + "." + self.name

    def __repr__(self) -> str:  # pragma: no cover
        return f"{type(self).__name__}({self!s})"

    def __eq__(self, other: object) -> bool:
        return type(self) is type(other) and (self.group, self.name) == (other.group, other.name)

    def __hash__(self) -> int:
        return hash((self.group, self.name))


class JobKey(Key):
    @staticmethod
    def jobKey(name: str | None, group: str | None = None) -> JobKey:  # noqa: N802
        return JobKey(name, group)


class TriggerKey(Key):
    @staticmethod
    def triggerKey(name: str | None, group: str | None = None) -> TriggerKey:  # noqa: N802
        return TriggerKey(name, group)


class JobDetail:
    """org.quartz.JobDetail as JobBuilder builds it: the job class, its key and its data map."""

    def __init__(self, job_class: str, key: JobKey):
        self.job_class = job_class
        self.key = key
        self.job_data_map: dict[str, Any] = {}


class JobBuilder:
    _names = itertools.count(1)

    @classmethod
    def newJob(cls, job_class: str) -> JobBuilder:  # noqa: N802
        builder = cls()
        builder.job_class = job_class
        builder.key = None
        return builder

    def withIdentity(self, key: JobKey) -> JobBuilder:  # noqa: N802
        self.key = key
        return self

    def build(self) -> JobDetail:
        if self.key is None:
            self.key = JobKey(f"jobs_{next(self._names)}")
        return JobDetail(self.job_class, self.key)


class CronScheduleBuilder:
    """org.quartz.CronScheduleBuilder: a CronExpression and a misfire instruction, 0 the smart policy."""

    def __init__(self, cron_expression: CronExpression):
        self.cron_expression = cron_expression
        self.misfire_instruction = 0

    @classmethod
    def cronSchedule(cls, cron_expression: str | None) -> CronScheduleBuilder:  # noqa: N802
        try:
            return cls(CronExpression(cron_expression))
        except ParseException:
            raise JavaError("CronExpression '" + str(cron_expression) + "' is invalid.") from None

    def withMisfireHandlingInstructionIgnoreMisfires(self) -> CronScheduleBuilder:  # noqa: N802
        self.misfire_instruction = -1
        return self

    def withMisfireHandlingInstructionFireAndProceed(self) -> CronScheduleBuilder:  # noqa: N802
        self.misfire_instruction = 1
        return self

    def withMisfireHandlingInstructionDoNothing(self) -> CronScheduleBuilder:  # noqa: N802
        self.misfire_instruction = 2
        return self

    def build(self) -> CronTrigger:
        return CronTrigger(None, None, self.cron_expression, self.misfire_instruction)


class CronTrigger:
    """org.quartz.impl.triggers.CronTriggerImpl as TriggerBuilder builds it: it starts now."""

    def __init__(
        self,
        key: TriggerKey | None,
        job_key: JobKey | None,
        cron_expression: CronExpression,
        misfire_instruction: int,
    ):
        self.key = key
        self.job_key = job_key
        self.cron_expression = cron_expression
        self.misfire_instruction = misfire_instruction
        self.job_data_map: dict[str, Any] = {}
        self.start_time = clock().replace(microsecond=0)
        self.next_fire_time: dt.datetime | None = None
        self.previous_fire_time: dt.datetime | None = None
        # scheduler.triggerJob's one-shot trigger: Java builds a SimpleTrigger with repeatCount 0,
        # which fires once and never again; this flag marks the stored CronTrigger the same way
        self.one_shot = False

    def validate(self) -> None:  # noqa: N802
        for missing, message in (
            (self.key is None or self.key.name is None, "Trigger's name cannot be null"),
            (self.key is None or self.key.group is None, "Trigger's group cannot be null"),
            (
                self.job_key is None or self.job_key.name is None,
                "Trigger's related Job's name cannot be null",
            ),
            (
                self.job_key is None or self.job_key.group is None,
                "Trigger's related Job's group cannot be null",
            ),
        ):
            if missing:
                raise SchedulerException(message)
        if self.cron_expression is None:
            raise SchedulerException("No CronExpression was set on Trigger to be executed.")
        if self.start_time is None:
            raise SchedulerException("No Start Time set on Trigger to be executed.")

    def computeFirstFireTime(self) -> dt.datetime | None:  # noqa: N802
        """getFireTimeAfter(getStartTime() - 1000): the first moment the cron fires from now on."""
        self.next_fire_time = self.cron_expression.get_time_after(self.start_time - dt.timedelta(seconds=1))
        return self.next_fire_time


class TriggerBuilder:
    _names = itertools.count(1)

    @classmethod
    def newTrigger(cls) -> TriggerBuilder:  # noqa: N802
        builder = cls()
        builder.key = None
        builder.schedule = None
        return builder

    def withIdentity(self, key: TriggerKey) -> TriggerBuilder:  # noqa: N802
        self.key = key
        return self

    def withSchedule(self, schedule: CronScheduleBuilder) -> TriggerBuilder:  # noqa: N802
        self.schedule = schedule
        return self

    def build(self) -> CronTrigger:
        trigger = self.schedule.build()
        if self.key is None:
            self.key = TriggerKey(f"triggers_{next(self._names)}")
        trigger.key = self.key
        return trigger


def _default_clock() -> dt.datetime:
    """new Date(): the wall clock, in the application zone."""
    from fastbee.web.jackson import APP_TZ

    return dt.datetime.now(APP_TZ)


# the one clock the runtime reads, as Java reads the system clock; the tests put their own in
_clock = _default_clock


def clock() -> dt.datetime:
    """new Date(): the moment now."""
    return _clock()


def set_clock(now) -> None:
    """The tests' injected clock: every fire-time decision reads it."""
    global _clock
    _clock = now


def reset_clock() -> None:
    global _clock
    _clock = _default_clock


class JobExecutionContext:
    """org.quartz.JobExecutionContext as the job classes read it: the merged job data map (the
    trigger's map laid over the job's) and the fire time."""

    def __init__(
        self,
        job_detail: JobDetail | None,
        merged_job_data_map: dict[str, Any],
        fire_time: dt.datetime | None = None,
    ):
        self.job_detail = job_detail
        self.merged_job_data_map = merged_job_data_map
        self.fire_time = fire_time

    def getMergedJobDataMap(self) -> dict[str, Any]:  # noqa: N802
        return self.merged_job_data_map

    def getFireTime(self) -> dt.datetime | None:  # noqa: N802
        return self.fire_time


class Scheduler:
    """org.quartz.Scheduler over the in-memory job store (RAMJobStore), as the job services use
    it, with the runtime the auto-configuration adds: a scheduler thread (QuartzSchedulerThread)
    sleeps until the next fire time, advances the trigger in the store (CronTriggerImpl.triggered)
    and hands the firing to a worker thread (SimpleThreadPool, ten of them); a fire time missed by
    more than the misfire threshold (60 s) is corrected per the trigger's misfire instruction
    (RAMJobStore.applyMisfire → CronTriggerImpl.updateAfterMisfire); a job whose class carries
    @DisallowConcurrentExecution is not fired again while an execution of it still runs."""

    MISFIRE_THRESHOLD = dt.timedelta(seconds=60)  # org.quartz.jobStore.misfireThreshold, the default
    IDLE_WAIT = dt.timedelta(seconds=30)  # org.quartz.scheduler.idleWaitTime
    THREADS = 10  # SimpleThreadPool's default thread count
    TICK = 0.2  # under an injected clock: the wait between re-reads of it, so the tests' clock is followed at once

    def __init__(self, clock=None, job_factory=None, threads: int = THREADS):
        self._lock = threading.RLock()
        self.jobs: dict[JobKey, JobDetail] = {}
        self.triggers: dict[TriggerKey, CronTrigger] = {}
        self.triggers_of_job: dict[JobKey, list[CronTrigger]] = {}
        self.paused: set[TriggerKey] = set()
        self._clock = clock if clock is not None else globals()["clock"]
        self._job_factory = job_factory
        self._threads = threads
        self._executing: set[JobKey] = set()  # the job a firing runs on, for the blocked check
        self._work: queue.Queue = queue.Queue()
        self._wake = threading.Event()  # signalSchedulingChangeIfNeeded, to the scheduler thread
        self._stopped = False
        self._thread: threading.Thread | None = None

    # ------------------------------------------------------------------ the runtime

    def start(self) -> None:
        """The auto-configured scheduler starts once, after the beans (the job rows) are in."""
        with self._lock:
            if self._thread is not None:
                return
            self._stopped = False
            self._thread = threading.Thread(target=self._run, name="quartz-scheduler", daemon=True)
            self._thread.start()
            for index in range(self._threads):
                threading.Thread(
                    target=self._work_loop, name=f"quartz-worker-{index + 1}", daemon=True
                ).start()

    def stop(self) -> None:
        """The scheduler thread ends; running firings finish on their own threads."""
        with self._lock:
            self._stopped = True
        self._wake.set()

    def _signal(self) -> None:
        """signalSchedulingChangeIfNeeded: a change to the store wakes the sleeping scheduler thread."""
        self._wake.set()

    def _run(self) -> None:
        """QuartzSchedulerThread: acquire the triggers due now, advance each one in the store, then
        run its job on a worker."""
        while not self._stopped:
            now = self._clock()
            due: list[CronTrigger] = []
            with self._lock:
                for trigger in list(self.triggers.values()):
                    if trigger.next_fire_time is None or trigger.key in self.paused:
                        continue
                    if trigger.job_key in self._executing and self._disallow_concurrent(trigger.job_key):
                        continue  # the job is blocked while an execution of it is still running
                    if trigger.next_fire_time < now - self.MISFIRE_THRESHOLD:
                        self._apply_misfire(trigger, now)
                    if trigger.next_fire_time is not None and trigger.next_fire_time <= now:
                        due.append(trigger)
                due.sort(key=lambda trigger: trigger.next_fire_time)
            fires: list[tuple] = []
            for trigger in due:
                fire_time = trigger.next_fire_time
                self._triggered(trigger)
                self._executing.add(trigger.job_key)
                job_detail = self.jobs.get(trigger.job_key)
                merged = dict(job_detail.job_data_map) if job_detail is not None else {}
                merged.update(trigger.job_data_map)
                fires.append((trigger.job_key, job_detail, merged, fire_time))
            for job_key, job_detail, merged, fire_time in fires:
                self._work.put((job_key, job_detail, merged, fire_time))
            self._sleep(now)

    def _sleep(self, now: dt.datetime) -> None:
        """Until the earliest fire time, or the idle wait when nothing is scheduled; a store change
        wakes the thread sooner."""
        with self._lock:
            times = [trigger.next_fire_time for trigger in self.triggers.values() if trigger.next_fire_time]
        if times:
            limit = max((min(times) - now).total_seconds(), 0.05)
            limit = min(limit, self.IDLE_WAIT.total_seconds())
        else:
            limit = self.IDLE_WAIT.total_seconds()
        if globals()["_clock"] is not _default_clock:
            limit = min(limit, self.TICK)  # an injected clock moves on its own: follow it at once
        self._wake.wait(limit)
        self._wake.clear()

    def _triggered(self, trigger: CronTrigger) -> None:
        """CronTriggerImpl.triggered: the previous fire time becomes the one that fired and the next
        one is searched from it.  The one-shot trigger of triggerJob has no more fires, and a store
        trigger with no next fire time is dropped."""
        if trigger.one_shot:
            trigger.next_fire_time = None
            self._drop_trigger(trigger)
            return
        trigger.previous_fire_time = trigger.next_fire_time
        trigger.next_fire_time = trigger.cron_expression.get_time_after(trigger.next_fire_time)

    def _drop_trigger(self, trigger: CronTrigger) -> None:
        self.triggers.pop(trigger.key, None)
        self.paused.discard(trigger.key)
        remaining = [kept for kept in self.triggers_of_job.get(trigger.job_key, []) if kept.key != trigger.key]
        if remaining:
            self.triggers_of_job[trigger.job_key] = remaining
        else:
            self.triggers_of_job.pop(trigger.job_key, None)

    def _apply_misfire(self, trigger: CronTrigger, now: dt.datetime) -> None:
        """applyMisfire → CronTriggerImpl.updateAfterMisfire: ignore-misfires keeps the stale fire
        time, so every missed slot fires in turn; do-nothing skips to the next scheduled one; the
        smart policy (0) resolves to fire-once-now (1), the default CronTrigger instruction."""
        if trigger.misfire_instruction == -1:  # MISFIRE_INSTRUCTION_IGNORE_MISFIRES
            return
        if trigger.misfire_instruction in (0, 1):  # smart → MISFIRE_INSTRUCTION_FIRE_ONCE_NOW
            trigger.next_fire_time = now
        elif trigger.misfire_instruction == 2:  # MISFIRE_INSTRUCTION_DO_NOTHING
            trigger.next_fire_time = trigger.cron_expression.get_time_after(now)
            if trigger.next_fire_time is None:  # the schedule ran out: no more fires
                self._drop_trigger(trigger)

    def _disallow_concurrent(self, job_key: JobKey) -> bool:
        """@DisallowConcurrentExecution on the job class: the class name is the annotation carrier
        here, as the two job classes carry it in their names."""
        job = self.jobs.get(job_key)
        return (
            job is not None
            and job.job_class is not None
            and job.job_class.endswith("QuartzDisallowConcurrentExecution")
        )

    def _work_loop(self) -> None:
        """A SimpleThreadPool worker: one firing at a time, on this thread — the services and the
        database engine are thread-bound."""
        while not self._stopped:
            try:
                job_key, job_detail, merged, fire_time = self._work.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                self._execute(job_detail, merged, fire_time)
            except Exception:  # noqa: BLE001 -- the thread must survive the job
                log.exception("the job %s could not be executed", job_key)
            finally:
                with self._lock:
                    self._executing.discard(job_key)

    def _execute(self, job_detail: JobDetail | None, merged: dict[str, Any], fire_time) -> None:
        """The job instance SpringBeanJobFactory builds, run as Job.execute runs it."""
        if job_detail is None or job_detail.job_class is None:
            return
        instance = self._new_job(job_detail.job_class)
        instance.execute(JobExecutionContext(job_detail, merged, fire_time))

    def _new_job(self, job_class: str) -> Any:
        if self._job_factory is not None:
            return self._job_factory(job_class)
        from fastbee.app.aliases import resolve

        return resolve(job_class)()

    # ------------------------------------------------------------------ the store

    def clear(self) -> None:
        with self._lock:
            self.jobs.clear()
            self.triggers.clear()
            self.triggers_of_job.clear()
            self.paused.clear()
            self._executing.clear()
        self._signal()

    def checkExists(self, job_key: JobKey) -> bool:  # noqa: N802
        with self._lock:
            return job_key in self.jobs

    def deleteJob(self, job_key: JobKey) -> bool:  # noqa: N802
        with self._lock:
            found = False
            for trigger in self.triggers_of_job.get(job_key, []):
                del self.triggers[trigger.key]
                self.paused.discard(trigger.key)
                found = True
            self.triggers_of_job.pop(job_key, None)
            deleted = (self.jobs.pop(job_key, None) is not None) | found
        self._signal()
        return deleted

    def scheduleJob(self, job_detail: JobDetail, trigger: CronTrigger) -> dt.datetime | None:  # noqa: N802
        with self._lock:
            if job_detail is None:
                raise SchedulerException("JobDetail cannot be null")
            if trigger is None:
                raise SchedulerException("Trigger cannot be null")
            if job_detail.key is None:
                raise SchedulerException("Job's key cannot be null")
            if job_detail.job_class is None:
                raise SchedulerException("Job's class cannot be null")
            if trigger.job_key is None:
                trigger.job_key = job_detail.key
            elif trigger.job_key != job_detail.key:
                raise SchedulerException("Trigger does not reference given job!")
            trigger.validate()
            first_fire_time = trigger.computeFirstFireTime()
            if first_fire_time is None:
                raise SchedulerException(
                    "Based on configured schedule, the given trigger '"
                    + str(trigger.key)
                    + "' will never fire."
                )
            self._store_job(job_detail, False)
            self._store_trigger(trigger, False)
        self._signal()
        return first_fire_time

    def triggerJob(self, job_key: JobKey, data: dict | None = None) -> None:  # noqa: N802
        """A one-shot trigger for the job (QuartzScheduler builds a SimpleTrigger that repeats zero
        times), stored at once: the store refuses it when the job is not there."""
        with self._lock:
            trigger = CronTrigger(
                TriggerKey(f"MT_{next(TriggerBuilder._names)}", "DEFAULT"),
                job_key,
                CronExpression("* * * * * ?"),
                0,
            )
            trigger.one_shot = True
            if data is not None:
                trigger.job_data_map = dict(data)
            trigger.computeFirstFireTime()  # RAMJobStore.storeTrigger computes a null next fire time
            self._store_trigger(trigger, False)
        self._signal()

    def pauseJob(self, job_key: JobKey) -> None:  # noqa: N802
        with self._lock:
            for trigger in self.triggers_of_job.get(job_key, []):
                self.paused.add(trigger.key)
        self._signal()

    def resumeJob(self, job_key: JobKey) -> None:  # noqa: N802
        with self._lock:
            for trigger in self.triggers_of_job.get(job_key, []):
                self.paused.discard(trigger.key)
        self._signal()

    def _store_job(self, job: JobDetail, replace_existing: bool) -> None:
        if job.key in self.jobs and not replace_existing:
            raise ObjectAlreadyExistsException("Job: '" + str(job.key) + "'")
        self.jobs[job.key] = job

    def _store_trigger(self, trigger: CronTrigger, replace_existing: bool) -> None:
        if trigger.key in self.triggers and not replace_existing:
            raise ObjectAlreadyExistsException("Trigger: '" + str(trigger.key) + "'")
        if trigger.job_key not in self.jobs:
            raise JobPersistenceException(
                "The job (" + str(trigger.job_key) + ") referenced by the trigger does not exist."
            )
        self.triggers[trigger.key] = trigger
        self.triggers_of_job.setdefault(trigger.job_key, []).append(trigger)
