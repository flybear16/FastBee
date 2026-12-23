"""Arith against the compiled fastbee-common (tests/oracle/ArithOracle.java): both are fed the same
doubles, named by their bits, and must answer the same double or the same exception."""

from __future__ import annotations

import random
import struct

from fastbee.app.common.utils import arith
from fastbee.web.errors import JavaError
from tests import jdk_oracle

pytestmark = jdk_oracle.requires_jdk

# ties and trouble first: 2.675 and 1.005 are not what they print as, half-up reads the printed text
CASES = [
    "add 4591870187671007744 4576918225301482374",  # 0.7 + 0.1
    "sub 4608083138725491507 4591870187671007744",  # 0.9 - 0.7
    "mul 4611686018427387905 4611686018427387905",  # 1.1 * 1.1
    "mul 4613937818241073152 4613937818241073152",  # 1.1e15 * itself
    "add 9218868437227405311 0",  # near the largest double
    "add 9218868437227405311 9218868437227405311",  # over it
    "div 4614788310049468416 4607182418800017408 2",  # 2.675 / 1
    "div 4612651148645606195 4607182418800017408 2",  # 1.005 / 1
    "div 4607182418800017408 4607182418800017408 0",  # 1.5 / 1: away from zero
    "div 4611123068473966592 4607182418800017408 0",  # 2.5 / 1
    "div 4611686018427387904 4611686018427387904 2",  # 1 / 2
    "div 4613937818241073152 4613937818241073152",  # 1.1e15 / 0
    "div 0 0 4",  # no division: a zero dividend answers 0.0
    "div 4614788310049468416 0 4",
    "div 4614788310049468416 4611686018427387904 -1",
    "div 4618441417868443648 4607182418800017408 2",  # 1e5 / 1
    "round 4614788310049468416 2",
    "round 4612651148645606195 2",
    "round 4611123068473966592 0",
    "round -4611123068473966592 0",  # -2.5
    "round 4613937818241073152 -1",
    "round 9218868437227405311 17",
    "add NaN 0",
    "mul 0 Infinity",
    "sub 0 -Infinity",
    "div Infinity 1 3",
]


def bits(value: float) -> str:
    if value != value:
        return "NaN"
    if value in (float("inf"), float("-inf")):
        return "Infinity" if value > 0 else "-Infinity"
    return str(struct.unpack("<q", struct.pack("<d", value))[0])


def unbits(text: str) -> float:
    return {"NaN": float("nan"), "Infinity": float("inf"), "-Infinity": float("-inf")}.get(
        text
    ) or struct.unpack("<d", struct.pack("<q", int(text)))[0]


def port(case: str):
    parts = case.split(" ")
    v1 = unbits(parts[1])
    try:
        if parts[0] == "add":
            return arith.add(v1, unbits(parts[2]))
        if parts[0] == "sub":
            return arith.sub(v1, unbits(parts[2]))
        if parts[0] == "mul":
            return arith.mul(v1, unbits(parts[2]))
        if parts[0] == "div":
            return (
                arith.div(v1, unbits(parts[2]), int(parts[3]))
                if len(parts) > 3
                else arith.div(v1, unbits(parts[2]))
            )
        return arith.round(v1, int(parts[2]))
    except JavaError as error:
        return f"{error.java_class}: {'null' if error.message is None else error.message}"


def same(answer, text: str) -> bool:
    if text.startswith("java."):
        return answer == text
    if not isinstance(answer, float):
        return False
    expected = {"NaN": "nan", "Infinity": "inf", "-Infinity": "-inf"}.get(text)
    value = float(expected) if expected else float(text)
    if value != value:
        return answer != answer
    return struct.pack("<d", answer) == struct.pack("<d", value)


def test_the_recorded_cases_and_random_ones():
    rng = random.Random(11)
    cases = CASES + [
        f"{rng.choice(['add', 'sub', 'mul'])} {bits(rng.uniform(-1e6, 1e6))} {bits(rng.uniform(-1e6, 1e6))}"
        for _ in range(60)
    ]
    cases += [
        f"div {bits(rng.uniform(-1e9, 1e9))} {bits(rng.uniform(-1e9, 1e9))} {rng.randrange(0, 12)}"
        for _ in range(60)
    ]
    cases += [f"round {bits(rng.uniform(-1e12, 1e12))} {rng.randrange(0, 10)}" for _ in range(40)]
    lines = jdk_oracle.run("ArithOracle", "\n".join(cases) + "\n").splitlines()
    assert len(lines) == len(cases)
    for case, text in zip(cases, lines):
        assert same(port(case), text), f"{case}: Java answers {text}"


def test_java_text_of_the_recorded_ties():
    """What the cases above pin, in decimal: the printed text is what is rounded, half up."""
    assert arith.round(2.675, 2) == 2.68
    assert arith.round(1.005, 2) == 1.01
    assert arith.round(2.5, 0) == 3.0 and arith.round(-2.5, 0) == -3.0
    assert arith.mul(1.1, 1.1) == 1.21
    assert arith.div(1, 3, 4) == 0.3333
