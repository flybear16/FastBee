"""org.quartz.CronExpression 2.3.2, the format the Quartz scheduler takes: the parser keeps the
same sets, refuses the same expressions with the same message and error offset, and
getNextValidTimeAfter finds the same fire times, in the oracle's zone (Asia/Shanghai).

The oracle is tests/oracle/CronOracle.java.  The expressions are Quartz's documented forms, the
ways each field can be written, and what a mistyped field does; the fire times start from the
ends of months and years, where the L, W and # rules turn.
"""

from __future__ import annotations

import datetime as dt
import random
import threading

import pytest

from fastbee.quartz import CronExpression, ParseException
from tests import jdk_oracle

SEP = "\x01"

pytestmark = jdk_oracle.requires_jdk

DOCUMENTED = [
    "0 15 10 ? * *",
    "0 15 10 * * ?",
    "0 15 10 * * ? *",
    "0 15 10 * * ? 2005",
    "0 * 14 * * ?",
    "0 0/5 14 * * ?",
    "0 0/5 14,18 * * ?",
    "0 0-5 14 * * ?",
    "0 10,44 14 ? 3 WED",
    "0 15 10 ? * MON-FRI",
    "0 15 10 15 * ?",
    "0 15 10 L * ?",
    "0 15 10 L-2 * ?",
    "0 15 10 ? * 6L",
    "0 15 10 ? * 6L 2002-2005",
    "0 15 10 ? * 6#3",
    "0 0 12 1/5 * ?",
    "0 11 11 11 11 ?",
    "*/1 * * * * ?",
    "0 0 0 1 1 ? 2030",
    "0 0 0 1 1 ? 2025,2030,2040",
    "0 0 0 ? JAN MON 2026",
    "0 0 0 ? JAN-FEB *",
    "0 0 0 ? * SUN,SAT",
    "0 0 0 1,15 JAN-MAR ?",
    "0 0 0 ? 1 1 2026-2030",
    "0 0 0 ? 1 1 2026-2030/2",
    "0 0 0 15W * ?",
    "0 0 0 1W * ?",
    "0 0 0 LW * ?",
    "0 0 0 ? * 1L",
    "0 0 0 ? * FRI#1",
    "0 0 0 ? * SAT#1",
    "0 0 0 ? * SUN#5",
    "0 0 0 31-1 * ?",
    "0 0 0 ? * 7-1",
    "0 0 23-1 * * ?",
    "0 59-0/2 * * * ?",
    "0 0 0 30-5 2 ?",
    "0 0 0 ? * SAT-SUN",
    "0 0 0 29 2 ?",
    "0 0 0 30 2 ?",
    "0 0 0 31 4 ?",
    "0 0 0 1 1 ? 2126",
    "0 0 0 1 1 ? 2127",
    "0 0 0 1 1 ? 3010",
    "  0   0  0 * * ?  ",
    "0\t0\t0\t*\t*\t?",
    "0 0 0 ? * mon",
    "0 0 0 1 jan ?",
    "0 0 0 * * ? 1x",
]
# what the parser lets through as well: more fields than seven, and text after a field it has read
ALSO_PARSED = [
    "* * * * * ?",
    "* * * * * ? *",
    "0 0 0 ? * 1-2#3",
    "0 0 0 1 1 ? 2030 extra",
    "0 0 0 * * ?x",
    "0 0 0 L-5W * ?",
    "0 0 0 ? * 1LL",
    "0 0 0 ? * 1LW",
    "0 0 0 1-5/0 * ?",
    "0 0 0 1-5 * ? ",
    "0 0 0 1 1月 ?",
    "0 0 0 ? * 1Lx",
    "0 0 0 ? * L-",
    "0 0 0 * * ? 2/0",
]
REFUSED = [
    "",
    "   ",
    "* * * * *",
    "* * * * ? *",
    "60 * * * * ?",
    "* 60 * * * ?",
    "* * 24 * * ?",
    "* * * 32 * ?",
    "* * * * 13 ?",
    "* * * * ? 8",
    "0 0 0 * * *",
    "0 0 0 ? * ?",
    "0 0 0 L,W * ?",
    "0 0 0 L-31 * ?",
    "0 0 0 32W * ?",
    "0 0 0 ? * 6#6",
    "0 0 0 ? * 6#0",
    "0 0 0 ? * 6#x",
    "0 0 0 ? * #3",
    "0 0 0 1L * ?",
    "0 0 0 ? * 1L,2L",
    "0 0 0 ? * 1L,2",
    "0 0 0 ? * 1,2L",
    "0 0 0 ? * FOO",
    "0 0 0 1 FOO ?",
    "0 0 0 ? * 1#2#3",
    "0 0 0 * * ? 2020/",
    "0 0 0/ * * ?",
    "0 0 0 /5 * * ?",
    "0 0 0 ? *",
    "0 0 0",
    "0 0 0 1 1 ? x",
    "0 0 0 1 1 ? 99999999999",
    "0 0 0 1 1 ? 2025-2030/",
    "0 0 0 1 1 ? 2030-2025",
    "0 0 0 ? * 0",
    "0 0 0 0 * ?",
    "0 0 0 -1 * ?",
    "? * * * * ?",
    "0 ? * * * ?",
    "0 0 0 ?x * ?",
    "0 0 0 L * ? x",
    "0 0 0 LW *",
    "0 0 0 * * LW",
    "0 0 0 1LW * ?",
    "0 0 0 L,1 * ?",
    "0 0 0 LL * ?",
    "0 0 0 ? * LL",
    "0 0 0 * * ? 2026L",
    "0 0 0 5/ * ?",
    "0 0 0 1/5/3 * ?",
    "0 0 0 1-5/x * ?",
    "0 0 0 1- * ?",
    "0 0 0 1-32 * ?",
    "0/61 * * * * ?",
    "*/60 * * * * ?",
    "0 0/60 * * * ?",
    "0 0 0/25 * * ?",
    "0 0 0 0/32 * ?",
    "0 0 0 ? * 1/8",
    "0 0 0 1 1/13 ?",
    "0 0 0 1 1 ? ２０２６",
    "0 0 0 ? * 月",
    "0 0 0 ? * L-x",
    "0 0 0 L-x * ?",
    "0 0 0 L-31W * ?",
    "0 0 0 5#1 * ?",
    "0 0 0 * 5#1 ?",
    "0 0 0 ? * 5W",
    "0 0 0 ? 5L *",
    "0 0 0 5W * 5",
    "0 0 0 ? * 1-",
    "0 0 0 ? * -1",
    "0 0 0 * * ? -1",
    "0 0 0 * * ? 2/2147483648",
    "0 0 0 ? DEC-JAN",
    "0 0 0 * * ? 2w",
    "0 0 0 * * ? 2026#1",
]

TOKENS = [
    "*",
    "?",
    "L",
    "LW",
    "W",
    "L-1",
    "L-30",
    "L-31",
    "LW-2",
    "1",
    "5",
    "0",
    "7",
    "13",
    "31",
    "32",
    "59",
    "60",
    "24",
    "23",
    "1-5",
    "5-1",
    "1-32",
    "0-59",
    "1/5",
    "*/5",
    "0/0",
    "1-5/2",
    "1-5/0",
    "5/60",
    "1/61",
    "/5",
    "5/",
    "1-",
    "-1",
    "1--5",
    "MON",
    "mon",
    "MON-FRI",
    "FRI-MON",
    "SUN-SAT",
    "1-7",
    "8",
    "JAN",
    "JAN-DEC",
    "DEC-JAN",
    "DEC",
    "FOO",
    "JANX",
    "JAN-FEBX",
    "5L",
    "1L",
    "7L",
    "0L",
    "8L",
    "L-5W",
    "5W",
    "1W",
    "31W",
    "32W",
    "5#2",
    "5#0",
    "5#6",
    "#3",
    "5#x",
    "5##2",
    "1,3,5",
    "1,L",
    "L,1",
    "1,LW",
    "5#2,1#3",
    "MON#2",
    "FRI#5",
    "SAT#1",
    "SUN#5",
    "MONL",
    "FRI-FRI",
    "x",
    "1x",
    "1#2",
    "L#2",
    "?x",
    "**",
    "*?",
    "2026",
    "2026,2030",
    "2026-2030",
    "2030-2026",
    "2026/2",
    "2026-",
    "1970",
    "2126",
    "2127",
    "3010",
    "99999999999",
    "2147483647",
    "2147483648",
    "1,2,",
    ",1",
    "1,,2",
    "3L",
    "2#4",
    "7#5",
    "6L",
]
STARTS = [
    "2026-12-21 16:30:45",
    "2026-12-31 23:59:59",
    "2027-01-01 00:00:00",
    "2027-02-28 00:00:00",
    "2028-02-28 12:00:00",
    "2028-02-29 23:59:59",
    "2026-02-27 23:00:00",
    "2026-11-01 00:00:00",
    "2026-05-01 00:30:00",
    "2026-08-31 12:00:00",
    "2026-01-31 23:59:59",
    "2026-12-01 00:00:00",
    "2026-04-30 23:59:00",
    "2026-07-05 01:02:03",
]


def validity(expressions: list[str]) -> list[str]:
    """The jar's answer for each expression: OK, or the exception's class, message and offset."""
    return jdk_oracle.run("CronOracle", "".join(f"V{SEP}{e}{SEP}\n" for e in expressions)).split("\n")[:-1]


def ours(expression: str) -> str:
    try:
        CronExpression(expression)
    except ParseException as error:
        return f"EX{SEP}java.text.ParseException{SEP}{error.message}{SEP}{error.error_offset}"
    except Exception as error:  # noqa: BLE001
        return f"EX{SEP}{type(error).__name__}{SEP}{error}{SEP}-"
    return "OK"


def next_times(expressions: list[str], starts: list[str], count: int) -> list[str]:
    """The jar's next fire times for each (expression, start), one per line, 'null' where it has none."""
    return jdk_oracle.run(
        "CronOracle",
        "".join(f"N{SEP}{e}{SEP}{s}{SEP}{count}\n" for e in expressions for s in starts),
    ).split("\n")[:-1]


def our_next_times(
    expressions: list[str], starts: list[str], count: int, timeout: float = 600
) -> list[str | None]:
    """The port's fire times in the same lines; a computation still running at the timeout leaves
    a None, so a loop that never ends fails the test instead of hanging it."""
    out: list[str | None] = []

    def work() -> None:
        for expression in expressions:
            try:
                cron = CronExpression(expression)
            except Exception:  # noqa: BLE001
                out.append("EX")
                for _ in starts:
                    out.extend([None] * count)
                continue
            for start in starts:
                after = dt.datetime.strptime(start, "%Y-%m-%d %H:%M:%S")
                for _ in range(count):
                    after = cron.get_next_valid_time_after(after)
                    if after is None:
                        out.append("null")
                        break
                    out.append(after.strftime("%Y-%m-%d %H:%M:%S"))

    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(timeout)
    return out


def test_the_parser_reads_the_documented_forms_and_refuses_the_broken_ones():
    cases = DOCUMENTED + ALSO_PARSED + REFUSED
    theirs = validity(cases)
    assert len(theirs) == len(cases)
    bad = [(e, theirs[i], ours(e)) for i, e in enumerate(cases) if theirs[i] != ours(e)]
    assert not bad, bad[:12]
    parsed = len(DOCUMENTED) + len(ALSO_PARSED)
    assert all(line == "OK" for line in theirs[:parsed])
    assert all(line != "OK" for line in theirs[parsed:])


def check_fire_times(expressions: list[str], starts: list[str], count: int) -> list:
    """The (expression, start, rank, the jar's time, the port's time) of every fire time that differs."""
    theirs = next_times(expressions, starts, count)
    mine = our_next_times(expressions, starts, count)
    assert None not in mine, "the port did not finish: a search that never ends"
    assert len(theirs) == len(mine), (len(theirs), len(mine))
    bad = []
    at = 0  # a start with no next time gives one line, 'null', and the next one follows
    for expression in expressions:
        for start in starts:
            for rank in range(count):
                if theirs[at] != mine[at]:
                    bad.append((expression, start, rank, theirs[at], mine[at]))
                at += 1
                if theirs[at - 1] == "null":
                    break
    assert at == len(theirs)
    return bad


def test_fire_times_follow_the_jar():
    bad = check_fire_times(DOCUMENTED + ALSO_PARSED, STARTS, 5)
    assert not bad, bad[:12]


def field_texts() -> list[str]:
    """Expressions made field by field, each field a way of writing it: mostly ones the parser
    takes, with the field that cannot be read where it stands now and then."""
    rng = random.Random(20261221)
    fields = [
        ["*", "0", "5", "*/5", "0/30", "1-5", "0,15,30,45", "59-0", "60", "x", "10/70", "1-3/2"],
        ["*", "0", "30", "*/10", "5/25", "10-50", "0,30", "59", "1,,2", "/5", "5/"],
        ["*", "0", "23", "8-18", "*/2", "24", "0-12", "7", "22-2", "x"],
        [
            "?",
            "*",
            "1",
            "15",
            "L",
            "LW",
            "L-1",
            "15W",
            "1-5",
            "1,15",
            "*/2",
            "31",
            "32",
            "0",
            "L-31",
            "W",
            "#3",
        ],
        ["*", "1", "12", "JAN", "JAN-MAR", "*/3", "DEC-JAN", "13", "FEB", "2-2", "FOO", "1,7"],
        [
            "?",
            "*",
            "1",
            "7",
            "MON",
            "MON-FRI",
            "FRI",
            "6L",
            "1L",
            "FRIL",
            "5#2",
            "MON#1",
            "1-5",
            "SUN-SAT",
            "8",
            "#3",
            "0L",
            "L-",
        ],
        ["*", "2026", "2026-2030", "2027,2029", "2030-2026", "2026/2", "2126", "2127", "1970", "2030-"],
    ]
    out = []
    for _ in range(3000):
        chosen = [rng.choice(field) for field in fields[: 6 if rng.random() < 0.7 else 7]]
        # one of the two day fields is '?', as the parser demands of all but a few expressions
        chosen[4], chosen[5] = (
            ("?", rng.choice(fields[5])) if rng.random() < 0.5 else (rng.choice(fields[4]), "?")
        )
        out.append(rng.choice([" ", " ", "  ", "\t"]).join(chosen))
    return out


def test_random_field_texts():
    rng = random.Random(20261221)
    expressions = field_texts()
    for _ in range(4000):  # and any tokens at all, to reach the refusals
        tokens = [rng.choice(TOKENS) for _ in range(rng.randint(1, 8))]
        expression = rng.choice([" ", "  ", "\t"]).join(tokens)
        if rng.random() < 0.1:
            expression = rng.choice([" ", "  "]) + expression
        if rng.random() < 0.1:
            expression += rng.choice([" ", "  "])
        expressions.append(expression)
    theirs = validity(expressions)
    assert len(theirs) == len(expressions)
    bad = [(e, theirs[i], ours(e)) for i, e in enumerate(expressions) if theirs[i] != ours(e)]
    assert not bad, bad[:12]
    valid = [e for e, line in zip(expressions, theirs) if line == "OK"]
    assert len(valid) > 400, len(valid)
    bad = check_fire_times(valid, [STARTS[i] for i in (0, 3, 8, 12)], 3)
    assert not bad, bad[:12]


def test_a_null_expression_is_a_null_pointer_exception():
    """isValidExpression catches a ParseException only: a null expression reaches the caller."""
    assert CronExpression.is_valid_expression("0 0 0 * * ?")
    assert not CronExpression.is_valid_expression("0 0 0 * * *")
    for work in (lambda: CronExpression(None), lambda: CronExpression.is_valid_expression(None)):
        with pytest.raises(Exception) as raised:
            work()
        assert raised.value.java_class == "java.lang.NullPointerException"
        assert raised.value.message == "cronExpression cannot be null"
