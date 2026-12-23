"""com.fastbee.common.utils.Arith (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/Arith.java):
double arithmetic through BigDecimal built from each double's shortest decimal text, so the
results are what a hand calculator with the printed numbers gives."""

from __future__ import annotations

import math
from decimal import ROUND_HALF_UP, Decimal, DivisionByZero, localcontext

from fastbee.web.errors import JavaError

DEF_DIV_SCALE = 10


def _decimal(value) -> Decimal:
    """new BigDecimal(Double.toString(v)): NaN and infinity have no decimal text."""
    number = float(value)
    if math.isnan(number) or math.isinf(number):
        raise JavaError(None, "java.lang.NumberFormatException")
    return Decimal(repr(number))


def _double(value: Decimal) -> float:
    return float(value)  # BigDecimal.doubleValue(): the nearest double


def add(v1, v2) -> float:
    a, b = _decimal(v1), _decimal(v2)
    with localcontext() as context:
        context.prec = (
            max(len(a.as_tuple().digits), len(b.as_tuple().digits)) + abs(a.adjusted() - b.adjusted()) + 3
        )
        return _double(a + b)


def sub(v1, v2) -> float:
    a, b = _decimal(v1), _decimal(v2)
    with localcontext() as context:
        context.prec = (
            max(len(a.as_tuple().digits), len(b.as_tuple().digits)) + abs(a.adjusted() - b.adjusted()) + 3
        )
        return _double(a - b)


def mul(v1, v2) -> float:
    a, b = _decimal(v1), _decimal(v2)
    with localcontext() as context:
        context.prec = len(a.as_tuple().digits) + len(b.as_tuple().digits) + 2
        return _double(a * b)


def _half_up(value: Decimal, scale: int, guard: int) -> float:
    """BigDecimal.divide(divisor, scale, HALF_UP): enough precision that the quantize is exact;
    the guard digits let a quotient's division stand in for its digits at the scale."""
    with localcontext() as context:
        context.prec = max(1, value.adjusted() + 1) + scale + guard
        rounded = value.quantize(Decimal(1).scaleb(-scale), rounding=ROUND_HALF_UP)
        return 0.0 if not rounded else _double(rounded)  # BigDecimal has no negative zero


def div(v1, v2, scale: int = DEF_DIV_SCALE) -> float:
    if scale < 0:
        raise JavaError("The scale must be a positive integer or zero", "java.lang.IllegalArgumentException")
    a, b = _decimal(v1), _decimal(v2)
    if a == 0:
        return 0.0
    try:
        with localcontext() as context:
            context.prec = max(1, a.adjusted() - b.adjusted() + 1) + scale + 60
            return _half_up(a / b, scale, 0)
    except DivisionByZero:
        raise JavaError("/ by zero", "java.lang.ArithmeticException") from None


def round(v, scale: int) -> float:  # noqa: A001
    if scale < 0:
        raise JavaError("The scale must be a positive integer or zero", "java.lang.IllegalArgumentException")
    return _half_up(_decimal(v), scale, 2)
