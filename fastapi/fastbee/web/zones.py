"""The zone field of a SimpleDateFormat date, as JDK 8 reads it.

Jackson's StdDateFormat parses "EEE, dd MMM yyyy HH:mm:ss zzz" over Locale.US.  The zone field
is an RFC 822 offset (``+hhmm``), ``GMT`` alone or with ``+hh:mm``, or a zone name from the JDK's
table (fastbee/web/tztable.py): a long or short standard or daylight name that the text starts
with, ignoring case.  The formatter's own zone, the default zone, then every row of the table are
tried in turn, so ``CST`` is Central time in row 6 but China time when the formatter or the
default zone is Asia/Shanghai.

A standard name reads the zone's standard offset at that wall clock, the offset in force there
minus its daylight saving; a daylight name, that plus the zone's saving.  When the zone saves
nothing, or its standard and daylight names are the same, the zone's history decides for that
date.  Past a zone's last transition (the year 2037 in this JDK) that transition's offset stands
in for the zone's rule.

A SimpleDateFormat that matched a named zone keeps that zone for its next parses in the same
thread.  This module reads the way a fresh formatter does.
"""

from __future__ import annotations

import bisect
import datetime as dt

from fastbee.web import tztable

_EPOCH = dt.datetime(1970, 1, 1)
_STRADDLE = (
    2 * 86400
)  # no offset is further from a wall clock than this, so only a transition within it matters


def row_of(zone_id: str) -> int | None:
    """The table row of a zone id."""
    for index, zone in enumerate(tztable.ZONES):
        if zone[0] == zone_id:
            return index
    return None


def raw_offset(zone: int) -> int:
    """The zone's standard offset in seconds: the one before its first transition."""
    return tztable.ZONES[zone][5]


def offset_at(zone: int, instant: dt.datetime) -> int:
    """ZoneInfo.getOffset in seconds: the raw offset before the zone's first transition, then the
    offset of the last transition at or before the instant."""
    times, offsets, _ = tztable.transitions()[zone]
    if not times:
        return raw_offset(zone)
    utc = instant - _EPOCH
    index = bisect.bisect_right(times, utc.days * 86400 + utc.seconds) - 1  # a transition is a whole second
    if index < 0:
        return raw_offset(zone)
    return offsets[index]


def _wall_index(zone: int, wall: dt.datetime) -> int:
    """ZoneInfo.getTransitionIndex for a wall clock: the last transition whose time, written in
    the offset it switches to, is at or before it; -1 before the first."""
    utc = wall - _EPOCH
    return bisect.bisect_right(_wall_times(zone), utc.days * 86400 + utc.seconds) - 1


def offset_at_wall(zone: int, wall: dt.datetime) -> int:
    """ZoneInfo.getOffsetsByWall: the offset of the last transition whose time, written in the
    offset it switches to, is at or before the wall clock; the raw offset before the first.  A
    wall clock that comes twice reads as the later one, one that never comes as standard time,
    which is how GregorianCalendar turns its fields into an instant."""
    _, offsets, _ = tztable.transitions()[zone]
    index = _wall_index(zone, wall)
    return offsets[index] if index >= 0 else raw_offset(zone)


def saving_at_wall(zone: int, wall: dt.datetime) -> int:
    """The daylight saving inside the offset a zone is on at a wall clock, in seconds; the zone's
    standard offset then is offset_at_wall without it."""
    _, _, savings = tztable.transitions()[zone]
    index = _wall_index(zone, wall)
    return savings[index] if index >= 0 else 0


_WALL_TIMES: list[tuple[int, ...] | None] | None = None


def _wall_times(zone: int) -> tuple[int, ...]:
    """Per transition, its time written in the offset it switches to."""
    global _WALL_TIMES
    if _WALL_TIMES is None:
        _WALL_TIMES = [None] * len(tztable.ZONES)
    if _WALL_TIMES[zone] is None:
        times, offsets, _ = tztable.transitions()[zone]
        _WALL_TIMES[zone] = tuple(time + offset for time, offset in zip(times, offsets))
    return _WALL_TIMES[zone]


class Zone(dt.tzinfo):
    """A JDK 8 zone as a tzinfo.  A wall clock that comes twice or never, around a transition,
    follows Python's fold rule: fold 0 reads it with the offset from before the transition, fold 1
    with the one from after it.  (GregorianCalendar reads wall clocks its own way, in
    ``offset_at_wall``.)  The daylight saving this reports is every offset beyond the raw one, so a
    zone's local mean time counts as daylight time too; nothing in the port asks."""

    def __init__(self, row: int) -> None:
        super().__init__()
        self.row = row

    def utcoffset(self, moment: dt.datetime | None) -> dt.timedelta | None:
        if moment is None:
            return None
        wall = moment.replace(tzinfo=None) - _EPOCH
        seconds = wall.days * 86400 + wall.seconds
        times, offsets, _ = tztable.transitions()[self.row]
        # A transition makes every wall clock from its instant plus the smaller of its two offsets
        # up to its instant plus the larger one come twice (an overlap) or never (a gap).
        for index in range(
            bisect.bisect_left(times, seconds - _STRADDLE), bisect.bisect_right(times, seconds + _STRADDLE)
        ):
            before = offsets[index - 1] if index else raw_offset(self.row)
            if min(before, offsets[index]) <= seconds - times[index] < max(before, offsets[index]):
                return dt.timedelta(seconds=offsets[index] if moment.fold else before)
        return dt.timedelta(seconds=offset_at_wall(self.row, moment.replace(tzinfo=None)))

    def dst(self, moment: dt.datetime | None) -> dt.timedelta | None:
        if moment is None or moment.tzinfo is not self:
            return None
        saving = int(self.utcoffset(moment).total_seconds()) - raw_offset(self.row)
        return dt.timedelta(seconds=max(saving, 0))

    def tzname(self, moment: dt.datetime | None) -> str | None:
        return None if moment is None else tztable.ZONES[self.row][0]

    def fromutc(self, moment: dt.datetime) -> dt.datetime:
        offset = offset_at(self.row, moment.replace(tzinfo=None))
        local = (moment + dt.timedelta(seconds=offset)).replace(tzinfo=self)
        if self.utcoffset(local) != dt.timedelta(
            seconds=offset
        ):  # the second time this wall clock comes round
            local = local.replace(fold=1)
        return local


def _name_index(text: str, start: int, row: int) -> int:
    """matchZoneString: the first of the row's four names (index 1 to 4) the text starts with,
    ignoring case; 0 when none does."""
    names = tztable.ZONES[row]
    for index in range(1, 5):
        name = names[index]
        if text[start : start + len(name)].lower() == name.lower():
            return index
    return 0


def named_zone(
    text: str, start: int, wall: dt.datetime, formatter_zone: int | None, default_zone: int | None
) -> tuple[int, int] | None:
    """subParseZoneString: the offset in seconds of the zone name at ``start`` and the characters
    it takes, None when no zone's name fits."""
    found = None
    for row in (formatter_zone, default_zone):
        if row is None:
            continue
        index = _name_index(text, start, row)
        if index:
            found = row, index
            break
    if found is None:
        for row in range(len(tztable.ZONES)):
            index = _name_index(text, start, row)
            if index:
                found = row, index
                break
    if found is None:
        return None
    row, index = found
    names = tztable.ZONES[row]
    savings = names[6]
    daylight = index >= 3
    same_name = index <= 2 and names[index].lower() == names[index + 2].lower()
    if same_name or (daylight and savings == 0):
        return offset_at_wall(row, wall), len(names[index])  # the zone's history decides
    standard = offset_at_wall(row, wall) - saving_at_wall(
        row, wall
    )  # what the zone is on then, without its saving
    return standard + (savings if daylight else 0), len(names[index])


def numeric_zone(text: str, start: int, colon: bool, count: int = 0) -> tuple[int, int] | None:
    """subParseNumericZone: ``hhmm``, or ``hh:mm`` behind a colon (then a single hour digit is
    allowed); ASCII digits, hours to 23, minutes to 59, as the offset in seconds and the
    characters it takes.  ``count`` is the number of pattern letters the field was written with:
    one means hours only."""
    i = start

    def digit(at: int) -> int | None:
        return int(text[at]) if at < len(text) and "0" <= text[at] <= "9" else None

    hours = digit(i)
    if hours is None:
        return None
    i += 1
    next_digit = digit(i)
    if next_digit is not None:
        hours = hours * 10 + next_digit
        i += 1
    elif not colon:
        return None
    if hours > 23:
        return None
    if count == 1:
        return hours * 3600, i - start
    if colon:
        if i >= len(text) or text[i] != ":":
            return None
        i += 1
    tens, units = digit(i), digit(i + 1)
    if tens is None or units is None:
        return None
    minutes = tens * 10 + units
    if minutes > 59:
        return None
    return hours * 3600 + minutes * 60, i + 2 - start


def zone_field(
    text: str,
    start: int,
    wall: dt.datetime,
    formatter_zone: int | None,
    default_zone: int | None,
    prefix_at: int | None = None,
) -> tuple[int, int] | None:
    """The offset in seconds of the ``zzz`` field starting at ``start`` and the characters it
    takes; None when the text is none of its forms.  The JDK looks for a GMT prefix at
    ``prefix_at``, the position before the spaces it skipped, so a GMT behind a space is a zone
    name, which comes without an offset."""
    if text[start if prefix_at is None else prefix_at :][:3].lower() == "gmt":
        sign = {"+": 1, "-": -1}.get(text[start + 3 : start + 4], 0)
        if sign == 0:
            return 0, 3
        found = numeric_zone(text, start + 4, colon=True)
        return None if found is None else (sign * found[0], 4 + found[1])
    sign = {"+": 1, "-": -1}.get(text[start : start + 1])
    if sign is not None:
        found = numeric_zone(text, start + 1, colon=False)
        return None if found is None else (sign * found[0], 1 + found[1])
    return named_zone(text, start, wall, formatter_zone, default_zone)
