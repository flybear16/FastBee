"""Jackson-visible text must equal what JDK 8 itself prints.

The oracle is tests/oracle/JacksonOracle.java, run with the local JDK 8.  Each test feeds the same
inputs to Java and to the Python port and compares the output line by line.

The JVM is the backend's own: default zone Asia/Shanghai, which the port keeps in
fastbee/web/tztable.py as this JDK's table of it.
"""

import datetime as dt
import random
import subprocess
from pathlib import Path

import pytest

from fastbee.web import jackson, tztable, zones

JDK = Path("/home/east/jdks/jdk8u504-b01/bin")
ORACLE = Path(__file__).parent / "oracle"
EPOCH_UTC = dt.datetime(1970, 1, 1)
EPOCH_8 = dt.datetime(1970, 1, 1, 8)  # the epoch as the JDBC driver gives datetimes: a GMT+8 wall clock

pytestmark = pytest.mark.skipif(not (JDK / "java").exists(), reason="JDK 8 is not installed")


@pytest.fixture(scope="session")
def compiled():
    subprocess.run(
        [str(JDK / "javac"), "-encoding", "UTF-8", "-d", str(ORACLE), str(ORACLE / "JacksonOracle.java")],
        check=True,
    )
    return True


def java(compiled, mode: str, *args: str) -> list[str]:
    run = subprocess.run(
        [str(JDK / "java"), "-cp", str(ORACLE), "JacksonOracle", mode, *map(str, args)],
        capture_output=True,
        text=True,
        check=True,
    )
    return run.stdout.splitlines()


def test_hashmap_order_matches_java(compiled):
    recorded = [
        ["code", "msg"],
        ["code", "msg", "data"],
        ["code", "msg", "token", "needChangePwd"],
        ["code", "msg", "img", "uuid", "captchaEnabled"],
        ["code", "msg", "permissions", "roles", "needChangePwd", "user"],
        ["code", "msg", "fileName", "newFileName", "url", "originalFilename"],
        ["code", "msg", "imgUrl"],
        ["code", "msg", "bindAccount"],
    ]
    rng = random.Random(7)
    words = [
        "code",
        "msg",
        "data",
        "total",
        "rows",
        "token",
        "uuid",
        "img",
        "user",
        "roles",
        "permissions",
        "needChangePwd",
        "captchaEnabled",
        "url",
        "fileName",
        "count",
        "list",
        "id",
        "name",
        "value",
    ]
    random_sets = [rng.sample(words, rng.randint(2, 12)) for _ in range(60)]
    for keys in random_sets:
        rng.shuffle(keys)
    cases = recorded + random_sets
    expected = java(compiled, "hashmap", *[",".join(case) for case in cases])
    assert [",".join(jackson.java_hash_order(case)) for case in cases] == expected


def test_hashes_and_set_order_of_scalars_match_java(compiled):
    """Long, Double, Boolean, null and String hash as Java hashes them, and a HashSet of such
    values iterates in its table order."""
    from decimal import Decimal

    values = [0, 1, -1, 2**31, 2**31 - 1, 2**63 - 1, -(2**63), 4294967296, 1234567890123456789]
    values += [0.0, -0.0, 0.5, 1.0, 1e300, 2.0**-1074, 2.5, 123456.789, jackson.JFloat(1.5)]
    values += [True, False, None, "ok", "\U0001f600", "中文", "", Decimal("12.50")]

    def arg(value) -> str:
        if value is None:
            return "null:"
        if isinstance(value, bool):
            return f"boolean:{str(value).lower()}"
        if isinstance(value, int):
            return f"long:{value}"
        if isinstance(value, Decimal):
            return f"decimal:{value}"
        if isinstance(value, jackson.JFloat):
            return f"float:{value!s}"
        if isinstance(value, float):
            return f"double:{value!r}"
        return f"string:{value}"

    def signed(value: int) -> str:  # Java's int; the port keeps the hash unsigned
        return str(value - 2**32 if value >= 2**31 else value)

    assert [signed(jackson.java_hash(value)) for value in values] == java(
        compiled, "hash", *[arg(value) for value in values]
    )
    # Few enough that no bucket grows to eight entries: such a bucket becomes a red-black tree
    # whose root iterates first, which java_hash_order does not model.
    mixed = [
        1,
        2**63 - 1,
        4294967296,
        1234567890123456789,
        0.5,
        1.0,
        1e300,
        2.5,
        123456.789,
        jackson.JFloat(1.5),
        True,
        False,
        "ok",
        "\U0001f600",
        "中文",
        Decimal("12.50"),
        2**31,
    ]

    def position(item) -> str:  # as Java's equals tells items apart: 1 is not true, 0.0 not -0.0
        key = (type(item), repr(item))
        return str(next(index for index, other in enumerate(mixed) if (type(other), repr(other)) == key))

    order = jackson.java_hash_order(mixed)
    assert [position(value) for value in order] == java(
        compiled, "setorder", *[arg(value) for value in mixed]
    )[0].split(",")


def test_double_text_matches_java(compiled):
    edges = [
        0.0,
        -0.0,
        1.0,
        -1.5,
        0.001,
        1e-4,
        0.01,
        0.1,
        9999999.0,
        1e7,
        12345678.9,
        1.0e23,
        1e22,
        1e-5,
        1 / 3,
        2 / 3,
        1e-300,
        1e300,
        3.141592653589793,
        100.0,
        123456.789,
        0.5,
        1024.0,
    ]
    rng = random.Random(11)
    edges += [rng.uniform(-1e8, 1e8) for _ in range(200)] + [
        rng.uniform(0, 1) * 10 ** rng.randint(-8, 12) for _ in range(200)
    ]
    expected = java(compiled, "double", *[repr(value) for value in edges])
    assert [jackson.java_double(value) for value in edges] == expected


def test_float_text_matches_java(compiled):
    edges = [
        0.0,
        1.0,
        100.0,
        1.5,
        0.1,
        0.2,
        0.001,
        1e-4,
        1e-5,
        9999999.0,
        1e7,
        12345678.0,
        1234567.0,
        16777216.0,
        3.4028235e38,
        2.5,
        1 / 3,
        1e10,
        1e-10,
        8.999999e9,
    ]
    rng = random.Random(5)
    edges += [rng.uniform(-1e6, 1e6) for _ in range(300)] + [
        rng.uniform(0, 1) * 10 ** rng.randint(-8, 8) for _ in range(300)
    ]
    expected = java(compiled, "float", *[repr(value) for value in edges])
    assert [jackson.java_float(value) for value in edges] == expected


def millis_of(wall: dt.datetime) -> int:
    """The epoch millis of a GMT+8 wall clock, the form the driver hands datetimes in."""
    delta = wall - EPOCH_8
    return (delta.days * 86400 + delta.seconds) * 1000 + delta.microseconds // 1000


LOW = millis_of(dt.datetime(1, 1, 1))
HIGH = millis_of(dt.datetime(9999, 12, 31, 23, 59, 59, 999000))


def instants() -> list[int]:
    """Epoch millis: the ends of the range, a millisecond either side of each transition of the
    application zone, and scattered over the whole range and around the present."""
    rng = random.Random(3)
    found = [0, 1, 999, 1000, 86399999, -1, LOW, HIGH, LOW + 1, HIGH - 1]
    found += [
        second * 1000 + step for second in tztable.transitions()[jackson.APP_ZONE][0] for step in (-1, 0, 1)
    ]
    found += [rng.randint(LOW, HIGH) for _ in range(300)]
    found += [rng.randint(-(10**12), 10**12) for _ in range(300)]
    return found


def test_date_patterns_match_java(compiled):
    patterns = [
        "yyyy-MM-dd HH:mm:ss",
        "yyyy-MM-dd",
        "yyyy-MM-dd HH:mm:ss.SSS",
        "yyyy-MM-dd'T'HH:mm:ss.SSSXXX",
        "yyyy-MM-dd'T'HH:mm:ss.SSSX",
        "yyyy-MM-dd'T'HH:mm:ss.SSSZZZ",
        "yyyyMMdd",
        "yyyyMMddHHmmss",
        "yyyy-MMdd-HHmmss",
        "yy-MM-dd",
        "yyyy-M-d H:m:s",
    ]
    millis = instants()
    moments = [EPOCH_8 + dt.timedelta(milliseconds=ms) for ms in millis]
    for pattern in patterns:
        expected = java(compiled, "date", pattern, *millis)
        assert [jackson.format_date(moment, pattern) for moment in moments] == expected, pattern
    expected = java(compiled, "date", "yyyy-MM-dd'T'HH:mm:ss.SSSXXX", *millis)
    assert [jackson.iso_date(moment) for moment in moments] == expected


def test_naive_datetime_is_a_gmt8_wall_clock():
    assert (
        jackson.format_date(dt.datetime(2026, 12, 20, 3, 36, 10), "yyyy-MM-dd HH:mm:ss")
        == "2026-12-20 03:36:10"
    )
    assert jackson.iso_date(dt.datetime(2026, 12, 20, 3, 36, 10)) == "2026-12-20T03:36:10.000+08:00"
    # a summer day of 1988, when China kept daylight saving time: the driver's fixed GMT+8 clock is
    # an hour ahead of the wall clock of the same instant
    assert jackson.iso_date(dt.datetime(1988, 7, 1, 12, 0, 0)) == "1988-07-01T13:00:00.000+09:00"
    # GregorianCalendar writes dates before 1582-10-15 in the Julian calendar
    assert jackson.format_date(dt.datetime(1500, 1, 10), "yyyy-MM-dd") == "1500-01-01"
    assert jackson.iso_date(dt.datetime(1, 1, 1)) == "0001-01-03T00:00:00.000+08:00"


def test_aware_datetimes_and_the_app_zone(compiled):
    """An aware datetime is that instant; the application zone, as a tzinfo, is the JDK's."""
    millis = [ms for ms in instants() if -(10**12) <= ms <= 10**12]
    local = [dt.datetime.fromtimestamp(ms / 1000, tz=jackson.APP_TZ) for ms in millis]
    expected = java(compiled, "date", "yyyy-MM-dd'T'HH:mm:ss.SSSXXX", *millis)
    assert [jackson.format_date(moment, "yyyy-MM-dd'T'HH:mm:ss.SSSXXX") for moment in local] == expected
    for moment, ms in zip(local, millis):
        instant = EPOCH_UTC + dt.timedelta(milliseconds=ms)
        assert moment.replace(tzinfo=None) == instant + dt.timedelta(
            seconds=zones.offset_at(jackson.APP_ZONE, instant)
        )
        assert moment.utcoffset() == dt.timedelta(seconds=zones.offset_at(jackson.APP_ZONE, instant))
        assert moment.astimezone(dt.timezone.utc).replace(tzinfo=None) == instant


def test_zone_offsets_match_java(compiled):
    """The JDK's offsets for instants, and for wall clocks: a wall clock in an overlap reads as
    standard time, one in a gap as daylight time."""
    millis = [ms for ms in instants() if LOW + 86400000 <= ms <= HIGH - 86400000]
    expected = java(compiled, "zone", "Asia/Shanghai", *millis)
    # Java's inDaylightTime flag is left out: it marks the local mean time before 1901 as standard
    assert [
        zones.offset_at(jackson.APP_ZONE, EPOCH_UTC + dt.timedelta(milliseconds=ms)) for ms in millis
    ] == [int(line.split()[0]) for line in expected]
    walls = [
        dt.datetime(1, 1, 1),
        dt.datetime(1, 1, 3, 12),
        dt.datetime(9999, 12, 31, 23, 59, 59),
        dt.datetime(1900, 6, 1, 12),
    ]
    walls += [
        EPOCH_UTC + dt.timedelta(seconds=second, hours=hours)
        for second in tztable.transitions()[jackson.APP_ZONE][0]
        for hours in range(-9, 10)
    ]
    walls += [EPOCH_8 + dt.timedelta(milliseconds=ms) for ms in millis[30:90]]
    texts = [f"{wall.year},{wall.month},{wall.day},{wall.hour},{wall.minute},{wall.second}" for wall in walls]
    assert [zones.offset_at_wall(jackson.APP_ZONE, wall) for wall in walls] == [
        int(line) for line in java(compiled, "wall", "Asia/Shanghai", *texts)
    ]


def test_local_date_time_text_matches_java(compiled):
    rng = random.Random(9)
    moments = [dt.datetime(2024, 1, 2, 3, 4, 5, micro) for micro in (0, 1, 999, 1000, 5000, 500000, 999999)]
    moments += [dt.datetime(1, 1, 1), dt.datetime(9999, 12, 31, 23, 59, 59), dt.datetime(1970, 1, 1)]
    moments += [
        dt.datetime(
            2000, 1, 1, rng.randint(0, 23), rng.randint(0, 59), rng.randint(0, 59), rng.randint(0, 999999)
        )
        for _ in range(60)
    ]
    texts = [
        f"{moment.year},{moment.month},{moment.day},{moment.hour},{moment.minute},{moment.second},{moment.microsecond * 1000}"
        for moment in moments
    ]
    assert [jackson.iso_local(moment) for moment in moments] == java(compiled, "localDateTime", *texts)


def test_dumps_matches_recorded_response_shapes():
    captcha = jackson.AjaxResult.success()
    captcha.put("uuid", "x").put("img", "/9j/4AAQ").put("captchaEnabled", True)
    assert (
        jackson.dumps(captcha)
        == '{"msg":"操作成功","img":"/9j/4AAQ","code":200,"captchaEnabled":true,"uuid":"x"}'
    )
    assert jackson.dumps(
        jackson.AjaxResult.error(code=401, msg="请求访问：/getInfo，认证失败，无法访问系统资源")
    ) == ('{"msg":"请求访问：/getInfo，认证失败，无法访问系统资源","code":401}')
    table = jackson.TableDataInfo(rows=[{"a": None}], total=6, code=200, msg="查询成功")
    assert jackson.dumps(table) == '{"total":6,"rows":[{"a":null}],"code":200,"msg":"查询成功"}'
    assert jackson.dumps({"s": 'a"b\\c\n\t\x01', "u": "中文", "set": jackson.HashSet(["b", "a"])}) == (
        '{"s":"a\\"b\\\\c\\n\\t\\u0001","u":"中文","set":["a","b"]}'
    )
    from decimal import Decimal

    assert jackson.dumps(
        {"big": Decimal("12.50"), "d": 1e7, "ld": jackson.LinkedHashMap([("b", 1), ("a", 2)])}
    ) == ('{"big":12.50,"d":1.0E7,"ld":{"b":1,"a":2}}')


def test_bean_field_order_and_inclusion():
    class Base(jackson.JavaBean):
        __fields__ = (
            jackson.Field("createBy", default=None, json_name="createBy"),
            jackson.Field("createTime", "Date", None, "createTime", "yyyy-MM-dd HH:mm:ss"),
            jackson.Field("params", "Map", dict, None),
            jackson.Field("pageNum", "Integer", None, "pageNum"),
        )

    class SysUser(Base):
        __fields__ = (
            jackson.Field("userId", "Long", None, "userId"),
            jackson.Field("loginDate", "Date", None, "loginDate"),
            jackson.Field("admin", derived=True, json_name="admin"),
        )

        @property
        def admin(self) -> bool:
            return self.userId == 1

    class OtherBase(jackson.JavaBean):
        __fields__ = (jackson.Field("mqtt", "String", None, "mqtt", include="non_null"),)

    class Product(OtherBase):
        __fields__ = (jackson.Field("name", "String", None, "name"),)

    user = SysUser(userId=1, createBy="admin", createTime=dt.datetime(2021, 12, 15, 21, 36, 18))
    assert jackson.dumps(user) == (
        '{"createBy":"admin","createTime":"2021-12-15 21:36:18","pageNum":null,"userId":1,'
        '"loginDate":null,"admin":true}'
    )
    assert jackson.dumps(Product(name="p")) == '{"name":"p"}'
