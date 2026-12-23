"""java.time text parsing for ``LocalDateTime``: what ``LocalDateTime.parse`` and
``DateTimeFormatter.ofPattern(..).parse`` do in JDK 8, for the patterns this code base uses.

``parse_local_date_time(text, pattern)`` returns the value as a naive ``datetime`` or raises
``JTimeError`` with the message of java.time's ``DateTimeParseException``.  ``pattern`` None is
``LocalDateTime.parse(text)`` (ISO_LOCAL_DATE_TIME, resolved strictly); a pattern is
``DateTimeFormatter.ofPattern(pattern)`` (resolved smartly), with the letters y, u, M, d, H, m, s
and S, literals, quoted text and optional sections.

The port follows the JDK 8 sources of DateTimeFormatterBuilder (NumberPrinterParser,
FractionPrinterParser, the literal and the optional composite), Parsed.resolve and the LocalDate
and LocalTime factories, so the index in "could not be parsed at index N" is the JDK's.  Two
messages are approximated: when the date or the time is missing, java.time prints the leftover
fields from a HashMap, whose order changes from run to run, so they are printed in parse order;
and a date outside the years 1..9999 has no ``datetime`` and reports that instead.
tests/test_jtime_oracle.py compares with the real JDK text by text.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, replace

YEAR, YEAR_OF_ERA, MONTH, DAY = "Year", "YearOfEra", "MonthOfYear", "DayOfMonth"
HOUR, MINUTE, SECOND, NANO = "HourOfDay", "MinuteOfHour", "SecondOfMinute", "NanoOfSecond"
TIME_FIELDS = (HOUR, MINUTE, SECOND, NANO)
# ValueRange of each field as its toString() prints it: "1 - 28/31" is (1, 28, 31)
_RANGES = {
    YEAR: (-999999999, 999999999),
    YEAR_OF_ERA: (1, 999999999, 1000000000),
    MONTH: (1, 12),
    DAY: (1, 28, 31),
    HOUR: (0, 23),
    MINUTE: (0, 59),
    SECOND: (0, 59),
    NANO: (0, 999999999),
}
_LETTER_FIELDS = {"y": YEAR_OF_ERA, "u": YEAR, "M": MONTH, "d": DAY, "H": HOUR, "m": MINUTE, "s": SECOND}
_MONTHS = (
    "JANUARY",
    "FEBRUARY",
    "MARCH",
    "APRIL",
    "MAY",
    "JUNE",
    "JULY",
    "AUGUST",
    "SEPTEMBER",
    "OCTOBER",
    "NOVEMBER",
    "DECEMBER",
)


class JTimeError(Exception):
    """A DateTimeParseException or the DateTimeException it wraps: args[0] is its message."""


class _OutOfRange(Exception):
    """A date no Python ``date`` holds: outside the years 1..9999."""


def _check_valid(field: str, value: int) -> int:
    """ValueRange.checkValidValue."""
    low, *high = _RANGES[field]
    if not low <= value <= high[-1]:
        raise JTimeError(
            f"Invalid value for {field} (valid values {low} - {'/'.join(map(str, high))}): {value}"
        )
    return value


def _leap(year: int) -> bool:
    return year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)


def _local_date(year: int, month: int, day: int) -> dt.date:
    """LocalDate.of: each field against its range, then the day against the month's length."""
    _check_valid(YEAR, year)
    _check_valid(MONTH, month)
    _check_valid(DAY, day)
    if day > 28:
        longest = 31 if month not in (2, 4, 6, 9, 11) else 30 if month != 2 else 29 if _leap(year) else 28
        if day > longest:
            if day == 29:
                raise JTimeError(f"Invalid date 'February 29' as '{year}' is not a leap year")
            raise JTimeError(f"Invalid date '{_MONTHS[month - 1]} {day}'")
    if not 1 <= year <= 9999:
        raise _OutOfRange
    return dt.date(year, month, day)


def _date_text(date: dt.date) -> str:
    """LocalDate.toString()."""
    year = f"{date.year:04d}" if 0 <= date.year <= 9999 else f"+{date.year}"
    return f"{year}-{date.month:02d}-{date.day:02d}"


def _time_text(value: dt.time) -> str:
    """LocalTime.toString(): seconds only when they are not zero, the fraction in groups of three."""
    text = f"{value.hour:02d}:{value.minute:02d}"
    micro = value.microsecond
    if value.second or micro:
        text += f":{value.second:02d}"
        if micro:
            text += "." + f"{micro:06d}"[: 3 if micro % 1000 == 0 else 6]
    return text


def _derived(target: dt.date | dt.time, name: str) -> int:
    """What a resolved LocalDate or LocalTime says about a field."""
    if isinstance(target, dt.time):
        return {
            HOUR: target.hour,
            MINUTE: target.minute,
            SECOND: target.second,
            NANO: target.microsecond * 1000,
        }[name]
    year = target.year
    return {YEAR_OF_ERA: year if year > 0 else 1 - year, YEAR: year, MONTH: target.month, DAY: target.day}[
        name
    ]


def _target_text(target: dt.date | dt.time) -> str:
    return _time_text(target) if isinstance(target, dt.time) else _date_text(target)


# ---------------------------------------------------------------- the parse context


class _Context:
    """DateTimeParseContext: the fields parsed so far, with the copy an optional section works on."""

    def __init__(self, case_sensitive: bool):
        self.case_sensitive = case_sensitive
        self.fields: dict[str, int] = {}
        self._saved: list[dict[str, int]] = []

    def start_optional(self) -> None:
        self._saved.append(dict(self.fields))

    def end_optional(self, successful: bool) -> None:
        if not successful:
            self.fields = self._saved.pop()

    def char_equals(self, a: str, b: str) -> bool:
        return a == b or (not self.case_sensitive and (a.upper() == b.upper() or a.lower() == b.lower()))

    def set_parsed_field(self, field: str, value: int, error_pos: int, success_pos: int) -> int:
        """A field parsed twice with two values fails at the second one's start."""
        old = self.fields.setdefault(field, value)
        return ~error_pos if old != value else success_pos


# ---------------------------------------------------------------- printer-parsers
#
# ``parse`` returns the position after the element, or ``~index`` of the failure, like the JDK.
# Every formatter here parses strictly.


def _sign_allowed(style: str, positive: bool, fixed_width: bool) -> bool:
    """SignStyle.parse."""
    if style == "NORMAL":
        return not positive
    if style in ("ALWAYS", "EXCEEDS_PAD"):
        return True
    return False  # NOT_NEGATIVE, NEVER: only when parsing leniently


@dataclass
class _Number:
    field: str
    min_width: int
    max_width: int
    sign_style: str
    subsequent_width: int = 0  # width of a fixed-width value that follows without a separator
    base: int | None = None  # a reduced value ("yy") is an offset inside this base's range

    def _fixed_width(self) -> bool:
        return self.subsequent_width == -1 or (
            self.subsequent_width > 0
            and self.min_width == self.max_width
            and self.sign_style == "NOT_NEGATIVE"
        )

    def parse(self, ctx: _Context, text: str, position: int) -> int:
        if position == len(text):
            return ~position
        positive = negative = False
        fixed = self._fixed_width()
        if text[position] == "+":
            if not _sign_allowed(self.sign_style, True, fixed):
                return ~position
            positive, position = True, position + 1
        elif text[position] == "-":
            if not _sign_allowed(self.sign_style, False, fixed):
                return ~position
            negative, position = True, position + 1
        elif self.sign_style == "ALWAYS":
            return ~position
        min_end = position + self.min_width
        if min_end > len(text):
            return ~position
        eff_max = self.max_width + max(self.subsequent_width, 0)
        total, pos = 0, position
        for pass_number in (0, 1):
            max_end = min(pos + eff_max, len(text))
            while pos < max_end:
                char = text[pos]
                pos += 1
                digit = ord(char) - 48 if "0" <= char <= "9" else -1
                if digit < 0:
                    pos -= 1
                    if pos < min_end:
                        return ~position  # fewer than the minimum digits
                    break
                total = total * 10 + digit
            if self.subsequent_width > 0 and pass_number == 0:  # again, leaving the follower its width
                eff_max = max(self.min_width, pos - position - self.subsequent_width)
                pos, total = position, 0
            else:
                break
        if negative:
            if total == 0:
                return ~(position - 1)  # minus zero is not allowed
            total = -total
        elif self.sign_style == "EXCEEDS_PAD":
            parsed = pos - position
            if positive:
                if parsed <= self.min_width:
                    return ~(position - 1)
            elif parsed > self.min_width:
                return ~position  # a sign was needed
        if total.bit_length() > 63:  # more than a long holds: the last digit is given back
            total //= 10
            pos -= 1
        if self.base is not None and pos - position == self.min_width and total >= 0:
            span, last = 10**self.min_width, self.base % 10**self.min_width
            total = (self.base - last) + total if self.base > 0 else (self.base - last) - total
            if total < self.base:
                total += span
        return ctx.set_parsed_field(self.field, total, position, pos)


@dataclass
class _Fraction:
    min_width: int
    max_width: int
    decimal_point: bool

    def parse(self, ctx: _Context, text: str, position: int) -> int:
        if position == len(text):
            return ~position if self.min_width > 0 else position
        if self.decimal_point:
            if text[position] != ".":
                return ~position if self.min_width > 0 else position
            position += 1
        min_end = position + self.min_width
        if min_end > len(text):
            return ~position
        pos, digits = position, ""
        while pos < min(position + self.max_width, len(text)):
            char = text[pos]
            if not "0" <= char <= "9":
                if pos < min_end:
                    return ~position
                break
            digits, pos = digits + char, pos + 1
        return ctx.set_parsed_field(
            NANO, int((digits + "000000000")[:9]), position, pos
        )  # the fraction of a second


@dataclass
class _Literal:
    char: str

    def parse(self, ctx: _Context, text: str, position: int) -> int:
        if position == len(text):
            return ~position
        if not ctx.char_equals(text[position], self.char):
            return ~position
        return position + 1


@dataclass
class _Composite:
    elements: list
    optional: bool = False

    def parse(self, ctx: _Context, text: str, position: int) -> int:
        if not self.optional:
            for element in self.elements:
                position = element.parse(ctx, text, position)
                if position < 0:
                    break
            return position
        ctx.start_optional()
        pos = position
        for element in self.elements:
            pos = element.parse(ctx, text, pos)
            if pos < 0:
                ctx.end_optional(False)
                return position  # an optional section that fails consumes nothing
        ctx.end_optional(True)
        return pos


class _Builder:
    """DateTimeFormatterBuilder's appendValue bookkeeping: a fixed-width value directly followed
    by another one takes the rest of the digits and leaves the follower its width."""

    def __init__(self):
        self.elements: list = []
        self.value_parser_index = -1
        self._outer: list[tuple[list, int]] = []

    def _append(self, element) -> None:
        self.elements.append(element)
        self.value_parser_index = -1

    def literal(self, char: str) -> None:
        self._append(_Literal(char))

    def value(
        self,
        field: str,
        min_width: int = 1,
        max_width: int = 19,
        sign_style: str = "NORMAL",
        base: int | None = None,
    ) -> None:
        parser = _Number(field, min_width, max_width, sign_style, base=base)
        if self.value_parser_index < 0:
            self.elements.append(parser)
            self.value_parser_index = len(self.elements) - 1
            return
        active = self.value_parser_index
        first = self.elements[active]
        if parser.min_width == parser.max_width and parser.sign_style == "NOT_NEGATIVE":
            self.elements[active] = replace(first, subsequent_width=first.subsequent_width + parser.max_width)
            self.elements.append(replace(parser, subsequent_width=-1))
        else:
            self.elements[active] = replace(first, subsequent_width=-1)
            self.elements.append(parser)
            self.value_parser_index = len(self.elements) - 1

    def fraction(self, min_width: int, max_width: int, decimal_point: bool) -> None:
        self._append(_Fraction(min_width, max_width, decimal_point))

    def optional_start(self) -> None:
        self._outer.append((self.elements, self.value_parser_index))
        self.elements, self.value_parser_index = [], -1

    def optional_end(self) -> None:
        inner = self.elements
        self.elements, self.value_parser_index = self._outer.pop()
        self._append(_Composite(inner, optional=True))

    def to_composite(self) -> _Composite:
        if self._outer:
            raise ValueError("Unterminated optional section at end of pattern")
        return _Composite(self.elements)


# ---------------------------------------------------------------- the formatters


class Formatter:
    """A DateTimeFormatter: its elements and its resolver style."""

    def __init__(self, root: _Composite, resolver_style: str, case_sensitive: bool = True):
        self.root, self.resolver_style, self.case_sensitive = root, resolver_style, case_sensitive

    def parse_local_date_time(self, text: str) -> dt.datetime:
        """LocalDateTime.parse(text, this)."""
        quoted = f"'{text if len(text) <= 64 else text[:64] + '...'}'"
        ctx = _Context(self.case_sensitive)
        end = self.root.parse(ctx, text, 0)
        if end < 0:
            raise JTimeError(f"Text {quoted} could not be parsed at index {~end}")
        if end < len(text):
            raise JTimeError(f"Text {quoted} could not be parsed, unparsed text found at index {end}")
        parsed = _Parsed(ctx.fields, self.resolver_style)
        try:
            parsed.resolve()
            return parsed.to_local_date_time()
        except JTimeError as error:
            raise JTimeError(f"Text {quoted} could not be parsed: {error.args[0]}") from None
        except _OutOfRange:
            raise JTimeError(f"Text {quoted} could not be parsed: date outside the years 1..9999") from None


_SECONDS = _Composite(
    [
        _Literal(":"),
        _Number(SECOND, 2, 2, "NOT_NEGATIVE"),
        _Composite([_Fraction(0, 9, True)], optional=True),
    ],
    optional=True,
)
ISO_LOCAL_DATE_TIME = Formatter(
    _Composite(
        [
            _Number(YEAR, 4, 10, "EXCEEDS_PAD"),
            _Literal("-"),
            _Number(MONTH, 2, 2, "NOT_NEGATIVE"),
            _Literal("-"),
            _Number(DAY, 2, 2, "NOT_NEGATIVE"),
            _Literal("T"),
            _Number(HOUR, 2, 2, "NOT_NEGATIVE"),
            _Literal(":"),
            _Number(MINUTE, 2, 2, "NOT_NEGATIVE"),
            _SECONDS,
        ]
    ),
    "STRICT",
    case_sensitive=False,
)


def of_pattern(pattern: str) -> Formatter:
    """DateTimeFormatter.ofPattern for the letters y, u, M, d, H, m, s and S."""
    builder = _Builder()
    pos = 0
    while pos < len(pattern):
        cur = pattern[pos]
        if cur.isascii() and cur.isalpha():
            start = pos
            pos += 1
            while pos < len(pattern) and pattern[pos] == cur:
                pos += 1
            count = pos - start
            if cur in ("y", "u"):
                field = _LETTER_FIELDS[cur]
                if count == 2:
                    builder.value(field, 2, 2, "NOT_NEGATIVE", base=2000)
                elif count < 4:
                    builder.value(field, count, 19, "NORMAL")
                else:
                    builder.value(field, count, 19, "EXCEEDS_PAD")
            elif cur in _LETTER_FIELDS:  # M, d, H, m, s
                if count == 1:
                    builder.value(_LETTER_FIELDS[cur])
                elif count == 2:
                    builder.value(_LETTER_FIELDS[cur], 2, 2, "NOT_NEGATIVE")
                else:
                    raise ValueError(f"Too many pattern letters: {cur}")
            elif cur == "S":
                builder.fraction(count, count, False)
            else:
                raise ValueError(f"Unsupported pattern letter: {cur}")
        elif cur == "'":
            start, pos = pos, pos + 1
            while pos < len(pattern):
                if pattern[pos] == "'":
                    if pos + 1 < len(pattern) and pattern[pos + 1] == "'":
                        pos += 1
                    else:
                        break
                pos += 1
            if pos >= len(pattern):
                raise ValueError(f"Pattern ends with an incomplete string literal: {pattern}")
            quoted = pattern[start + 1 : pos]
            for char in quoted.replace("''", "'") if quoted else "'":
                builder.literal(char)
            pos += 1
        elif cur == "[":
            builder.optional_start()
            pos += 1
        elif cur == "]":
            builder.optional_end()
            pos += 1
        elif cur in "{}#":
            raise ValueError(f"Pattern includes reserved character: '{cur}'")
        else:
            builder.literal(cur)
            pos += 1
    return Formatter(builder.to_composite(), "SMART")


def parse_local_date_time(text: str, pattern: str | None) -> dt.datetime:
    """What Jackson's LocalDateTimeDeserializer makes of ``text`` under ``pattern``."""
    return (ISO_LOCAL_DATE_TIME if pattern is None else of_pattern(pattern)).parse_local_date_time(text)


def local_date_time(
    year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0, nano: int = 0
) -> dt.datetime:
    """LocalDateTime.of: the date, then the time, each field against its range."""
    try:
        date = _local_date(year, month, day)
    except _OutOfRange:
        raise JTimeError("date outside the years 1..9999") from None
    for name, value in ((HOUR, hour), (MINUTE, minute), (SECOND, second), (NANO, nano)):
        _check_valid(name, value)
    return dt.datetime.combine(date, dt.time(hour, minute, second, nano // 1000))


# ---------------------------------------------------------------- resolution


class _Parsed:
    """Parsed.resolve for the fields above, in the ISO chronology."""

    def __init__(self, fields: dict[str, int], style: str):
        self.fields = dict(fields)
        self.style = style
        self.date: dt.date | None = None
        self.time: dt.time | None = None
        self.excess_days = 0

    def resolve(self) -> None:
        self._resolve_date()
        self._resolve_time_fields()
        self._resolve_time_lenient()
        self._cross_check()
        self._resolve_period()
        self._resolve_fractional()

    def to_local_date_time(self) -> dt.datetime:
        """LocalDateTime.from(this)."""
        if self.date is not None and self.time is not None:
            return dt.datetime.combine(self.date, self.time)
        resolved = ""
        if self.date is not None:
            resolved = f" resolved to {_date_text(self.date)}" + (
                f"T{_time_text(self.time)}" if self.time else ""
            )
        elif self.time is not None:
            resolved = f" resolved to {_time_text(self.time)}"
        fields = ", ".join(f"{name}={value}" for name, value in self.fields.items())
        raise JTimeError(
            f"Unable to obtain LocalDateTime from TemporalAccessor: {{{fields}}},ISO{resolved} of type java.time.format.Parsed"
        )

    # -- date

    def _resolve_date(self) -> None:
        """IsoChronology.resolveDate: the year of an era becomes a year, then year, month and day
        make the date (smartly: on the last valid day of the month)."""
        fields = self.fields
        if YEAR_OF_ERA in fields:
            year_of_era = fields.pop(YEAR_OF_ERA)
            if self.style != "LENIENT":
                _check_valid(YEAR_OF_ERA, year_of_era)
            year = fields.get(YEAR)
            if self.style == "STRICT":  # the era is not invented: nothing more can be resolved
                if year is not None:
                    fields[YEAR] = year_of_era if year > 0 else 1 - year_of_era
                else:
                    fields[YEAR_OF_ERA] = year_of_era
            else:
                fields[YEAR] = year_of_era if year is None or year > 0 else 1 - year_of_era
        if YEAR not in fields or MONTH not in fields or DAY not in fields:
            return
        year, month, day = fields.pop(YEAR), fields.pop(MONTH), fields.pop(DAY)
        if self.style == "SMART":
            if month in (4, 6, 9, 11):
                day = min(day, 30)
            elif month == 2:
                day = min(day, 29 if _leap(year) else 28)
        resolved = _local_date(year, month, day)
        if self.date is not None:
            if resolved != self.date:
                raise JTimeError(
                    f"Conflict found: Fields resolved to two different dates: {_date_text(self.date)} {_date_text(resolved)}"
                )
        else:
            self.date = resolved

    # -- time

    def _resolve_time_fields(self) -> None:
        if all(name in self.fields for name in TIME_FIELDS):
            self._resolve_time(*(self.fields.pop(name) for name in TIME_FIELDS))

    def _resolve_time(self, hour: int, minute: int, second: int, nano: int) -> None:
        minute, nano = _check_valid(MINUTE, minute), _check_valid(NANO, nano)
        if self.style == "SMART" and hour == 24 and minute == 0 and second == 0 and nano == 0:
            time, excess = dt.time(0), 1  # the end of the day is midnight of the next one
        else:
            hour, second = _check_valid(HOUR, hour), _check_valid(SECOND, second)
            time, excess = dt.time(hour, minute, second, nano // 1000), 0
        if self.time is not None:
            if self.time != time:
                raise JTimeError(
                    f"Conflict found: Fields resolved to different times: {_time_text(self.time)} {_time_text(time)}"
                )
            if self.excess_days != excess:
                raise JTimeError(
                    f"Conflict found: Fields resolved to different excess periods: {self.excess_days} {excess}"
                )
        else:
            self.time, self.excess_days = time, excess

    def _resolve_time_lenient(self) -> None:
        """An hour alone, with minutes, or with minutes and seconds, makes a time; an hour and
        seconds without minutes do not."""
        fields = self.fields
        if self.time is None and HOUR in fields:
            minute, second, nano = (fields.get(name) for name in TIME_FIELDS[1:])
            if (minute is None and (second is not None or nano is not None)) or (
                minute is not None and second is None and nano is not None
            ):
                return
            self._resolve_time(
                fields[HOUR], *(0 if value is None else value for value in (minute, second, nano))
            )
            for name in TIME_FIELDS:
                fields.pop(name, None)
        for name in TIME_FIELDS:
            if name in self.fields:
                _check_valid(name, self.fields[name])

    def _cross_check(self) -> None:
        """A field left over that the resolved date or time also knows must agree with it."""
        for target, names in ((self.date, (YEAR_OF_ERA, YEAR, MONTH, DAY)), (self.time, TIME_FIELDS)):
            if target is None:
                continue
            for name in names:
                if name not in self.fields:
                    continue
                derived = _derived(target, name)
                if derived != self.fields[name]:
                    raise JTimeError(
                        f"Conflict found: Field {name} {derived} differs from {name} {self.fields[name]} derived from {_target_text(target)}"
                    )
                del self.fields[name]

    def _resolve_period(self) -> None:
        if self.date is not None and self.time is not None and self.excess_days:
            self.date += dt.timedelta(days=self.excess_days)

    def _resolve_fractional(self) -> None:
        if self.time is None and SECOND in self.fields:
            nano = self.fields.get(NANO, 0)
            self.fields.update({NANO: nano, "MicroOfSecond": nano // 1000, "MilliOfSecond": nano // 1000000})
