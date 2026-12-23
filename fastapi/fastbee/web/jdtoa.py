"""Double.toString and Float.toString as JDK 8 writes them.

A port of the digit generation in ``sun.misc.FloatingDecimal`` (``BinaryToASCIIBuffer.dtoa``,
``developLongDigits`` and ``getChars``).  JDK 8 does not print the shortest decimal that reads
back as the value: it stops as soon as the remainder lies within half an ulp on both sides,
which keeps one digit more than the shortest form in some values (``Float.toString`` of 2^53
is ``9.0071993E15``, not ``9.007199E15``; in the pattern sample of tests/test_jdtoa_oracle.py
6 of 84,266 doubles and 4,277 of 68,891 floats), and JDK 19 prints differently again.  The
oracle runs on JDK 8, so this file follows JDK 8.

The two "small" branches keep Java's 32- and 64-bit wrap-around arithmetic.  Everything else
is exact integer arithmetic.  tests/test_jdtoa_oracle.py compares with the real JDK value by
value.
"""

from __future__ import annotations

import struct

_EXP_SHIFT, _EXP_BIAS = 52, 1023  # DoubleConsts: SIGNIFICAND_WIDTH - 1, EXP_BIAS
_FRACT_HOB = 1 << _EXP_SHIFT  # the hidden bit of a normalized double
_SIGNIF_MASK = _FRACT_HOB - 1
_EXP_ONE = _EXP_BIAS << _EXP_SHIFT  # the bits of 1.0
_SINGLE_EXP_SHIFT, _SINGLE_EXP_BIAS = 23, 127
_SINGLE_FRACT_HOB = 1 << _SINGLE_EXP_SHIFT
_MAX_SMALL_BIN_EXP, _MIN_SMALL_BIN_EXP = 62, -(63 // 3)
_SMALL_5_POW = [5**n for n in range(14)]  # FDBigInteger.SMALL_5_POW
_LONG_5_POW = [5**n for n in range(27)]  # FDBigInteger.LONG_5_POW
_N_5_BITS = (
    0,
    3,
    5,
    7,
    10,
    12,
    14,
    17,
    19,
    21,
    24,
    26,
    28,
    31,
    33,
    35,
    38,
    40,
    42,
    45,
    47,
    49,
    52,
    54,
    56,
    59,
    61,
)  # approximately ceil(log2(5^n))
_LOG10_2, _LOG10_3_OVER_2 = 0.301029995663981, 0.289529654


def _narrow(width: int):
    """Java int or long arithmetic: keep the low ``width`` bits as a signed number."""
    sign, mask = 1 << (width - 1), (1 << width) - 1

    def wrap(value: int) -> int:
        value &= mask
        return value - (mask + 1) if value & sign else value

    return wrap


_int32 = _narrow(32)


def _div(a: int, b: int) -> int:
    """Java's ``/``: it truncates toward zero."""
    quotient = abs(a) // abs(b)
    return quotient if (a < 0) == (b < 0) else -quotient


def _insignificant_for_pow2(p2: int) -> int:
    """insignificantDigitsForPow2: the number of decimal digits of 2^p2, minus one."""
    return len(str(1 << p2)) - 1 if 1 < p2 < 64 else 0


def _layout(negative: bool, dec_exponent: int, digits: str) -> str:
    """getChars: plain for 10^-3 <= |x| < 10^7, else d.dddEn; always a fraction digit."""
    sign = "-" if negative else ""
    if 0 < dec_exponent < 8:
        head = digits[:dec_exponent]
        if len(head) < dec_exponent:
            return sign + head.ljust(dec_exponent, "0") + ".0"
        return sign + head + "." + (digits[dec_exponent:] or "0")
    if -3 < dec_exponent <= 0:
        return sign + "0." + "0" * -dec_exponent + digits
    if dec_exponent > 0:
        return f"{sign}{digits[0]}.{digits[1:] or '0'}E{dec_exponent - 1}"
    return f"{sign}{digits[0]}.{digits[1:] or '0'}E-{1 - dec_exponent}"


def _roundup(digits: list[str]) -> tuple[list[str], bool]:
    """Add one to the last digit.  True when the carry left the first digit: the digits become
    a 1 followed by zeroes and the exponent grows."""
    i = len(digits) - 1
    if digits[i] == "9":
        while digits[i] == "9" and i > 0:
            digits[i] = "0"
            i -= 1
        if digits[i] == "9":
            return ["1"] + ["0"] * (len(digits) - 1), True
    digits[i] = chr(ord(digits[i]) + 1)
    return digits, False


def _finish(
    dec_exp: int, digits: list[str], high: bool, low: bool, low_digit_difference: int
) -> tuple[int, str]:
    """The last digit is rounded up when the value lies above the middle of its interval; a tie
    goes to the odd digit."""
    if high and (not low or low_digit_difference > 0 or low_digit_difference == 0 and digits[-1] in "13579"):
        digits, carried = _roundup(digits)
        if carried:
            dec_exp += 1
    return dec_exp + 1, "".join(digits)


def _develop_long_digits(dec_exponent: int, lvalue: int, insignificant: int) -> tuple[int, str]:
    """An integer value: its lowest digits are rounded away, its trailing zeroes dropped."""
    if insignificant:
        pow10 = _LONG_5_POW[insignificant] << insignificant
        residue = lvalue % pow10
        lvalue //= pow10
        dec_exponent += insignificant
        if residue >= pow10 >> 1:
            lvalue += 1
    out: list[int] = []
    digit = lvalue % 10
    lvalue //= 10
    while digit == 0:
        dec_exponent += 1
        digit = lvalue % 10
        lvalue //= 10
    while lvalue:
        out.append(digit)
        dec_exponent += 1
        digit = lvalue % 10
        lvalue //= 10
    out.append(digit)
    return dec_exponent + 1, "".join(map(str, reversed(out)))


def _estimate_dec_exp(fract_bits: int, bin_exp: int) -> int:
    """floor(log10(d)), from a linear approximation evaluated in double arithmetic."""
    d2 = struct.unpack("<d", struct.pack("<Q", _EXP_ONE | (fract_bits & _SIGNIF_MASK)))[0]
    d = (d2 - 1.5) * _LOG10_3_OVER_2 + 0.176091259 + float(bin_exp) * _LOG10_2
    d_bits = struct.unpack("<Q", struct.pack("<d", d))[0]
    exponent = ((d_bits >> _EXP_SHIFT) & 0x7FF) - _EXP_BIAS
    negative = bool(d_bits >> 63)
    if 0 <= exponent < _EXP_SHIFT:
        mask = _SIGNIF_MASK >> exponent
        r = _int32((((d_bits & _SIGNIF_MASK) | _FRACT_HOB) >> (_EXP_SHIFT - exponent)) & 0xFFFFFFFF)
        if negative:
            return _int32(-r if not mask & d_bits else -r - 1)
        return r
    if exponent < 0:
        return 0 if not d_bits & ((1 << 63) - 1) else (-1 if negative else 0)
    return _int32(d)


def _small_digits(wrap, b: int, s: int, m: int, dec_exp: int) -> tuple[int, str]:
    """The int and the long branch: a digit is taken while the remainder is far enough from
    both neighbours; ``m`` overflowing ends the loop at once."""
    tens = wrap(s * 10)
    digits: list[str] = []
    q = _div(b, s)
    b = wrap(10 * (b - q * s))
    m = wrap(m * 10)
    low, high = b < m, wrap(b + m) > tens
    if q == 0 and not high:
        dec_exp -= 1
    else:
        digits.append(chr(ord("0") + q))
    if dec_exp < -3 or dec_exp >= 8:  # E notation always shows a fraction digit
        low = high = False
    while not low and not high:
        q = _div(b, s)
        b = wrap(10 * (b - q * s))
        m = wrap(m * 10)
        if m > 0:
            low, high = b < m, wrap(b + m) > tens
        else:
            low = high = True
        digits.append(chr(ord("0") + q))
    return _finish(dec_exp, digits, high, low, wrap((b << 1) - tens))


def _big_digits(b: int, s: int, m: int, tens: int, dec_exp: int) -> tuple[int, str]:
    """The FDBigInteger branch; ``m`` and ``tens`` arrive already multiplied by ten."""
    digits: list[str] = []
    q = b // s
    b = 10 * (b - q * s)
    low, high = b < m, tens <= b + m
    if q == 0 and not high:
        dec_exp -= 1
    else:
        digits.append(chr(ord("0") + q))
    if dec_exp < -3 or dec_exp >= 8:
        low = high = False
    while not low and not high:
        q = b // s
        b = 10 * (b - q * s)
        m *= 10
        low, high = b < m, tens <= b + m
        digits.append(chr(ord("0") + q))
    return _finish(dec_exp, digits, high, low, 2 * b - tens if high and low else 0)


def _digits(bin_exp: int, fract_bits: int, n_significant_bits: int) -> tuple[int, str]:
    """dtoa: (decExponent, digits), the value being 0.<digits> * 10^decExponent.  ``fract_bits``
    holds the normalized significand in the double layout, ``bin_exp`` its unbiased exponent."""
    tail_zeros = (fract_bits & -fract_bits).bit_length() - 1
    n_fract_bits = _EXP_SHIFT + 1 - tail_zeros  # the bits that carry information
    n_tiny_bits = max(0, n_fract_bits - bin_exp - 1)  # of those, the bits right of the point
    if (
        _MIN_SMALL_BIN_EXP <= bin_exp <= _MAX_SMALL_BIN_EXP
        and n_tiny_bits < len(_LONG_5_POW)
        and n_fract_bits + _N_5_BITS[n_tiny_bits] < 64
        and n_tiny_bits == 0
    ):
        # an integer: round away what a significand of this width does not keep
        insignificant = (
            _insignificant_for_pow2(bin_exp - n_significant_bits - 1) if bin_exp > n_significant_bits else 0
        )
        shifted = (
            fract_bits << (bin_exp - _EXP_SHIFT)
            if bin_exp >= _EXP_SHIFT
            else fract_bits >> (_EXP_SHIFT - bin_exp)
        )
        return _develop_long_digits(0, shifted, insignificant)

    # d = B / S with 1 <= B / S < 10, and M = half an ulp of d, scaled like B
    dec_exp = _estimate_dec_exp(fract_bits, bin_exp)
    b5 = max(0, -dec_exp)
    b2 = b5 + n_tiny_bits + bin_exp
    s5 = max(0, dec_exp)
    s2 = s5 + n_tiny_bits
    m2 = b2 - n_significant_bits
    fract_bits >>= tail_zeros
    b2 -= n_fract_bits - 1
    common = min(b2, s2)
    b2, s2, m2 = b2 - common, s2 - common, m2 - common
    if n_fract_bits == 1:
        m2 -= 1  # an exact power of two: the neighbour below is half an ulp away
    if m2 < 0:
        b2, s2, m2 = b2 - m2, s2 - m2, 0

    b_bits = n_fract_bits + b2 + (_N_5_BITS[b5] if b5 < len(_N_5_BITS) else b5 * 3)
    ten_s_bits = s2 + 1 + (_N_5_BITS[s5 + 1] if s5 + 1 < len(_N_5_BITS) else (s5 + 1) * 3)
    if b_bits < 64 and ten_s_bits < 64:
        if b_bits < 32 and ten_s_bits < 32:
            wrap = _narrow(32)
            b = wrap(wrap(wrap(fract_bits) * _SMALL_5_POW[b5]) << (b2 & 31))
            return _small_digits(
                wrap, b, wrap(_SMALL_5_POW[s5] << (s2 & 31)), wrap(_SMALL_5_POW[b5] << (m2 & 31)), dec_exp
            )
        wrap = _narrow(64)
        b = wrap(wrap(fract_bits * _LONG_5_POW[b5]) << (b2 & 63))
        return _small_digits(
            wrap, b, wrap(_LONG_5_POW[s5] << (s2 & 63)), wrap(_LONG_5_POW[b5] << (m2 & 63)), dec_exp
        )

    s = 5**s5 << s2
    top_word = s >> (32 * ((s.bit_length() + 31) // 32 - 1))
    zeros = 32 - top_word.bit_length()
    bias = 28 + zeros if zeros < 4 else zeros - 4  # getNormalizationBias: the top word starts with 0001
    s <<= bias
    b = fract_bits * 5**b5 << (b2 + bias)
    m = 5 ** (b5 + 1) << (m2 + bias + 1)
    tens = 5 ** (s5 + 1) << (s2 + bias + 1)
    return _big_digits(b, s, m, tens, dec_exp)


def _to_string(bits: int, single: bool) -> str:
    """Double.toString / Float.toString of the value whose raw bits are given."""
    width, shift, bias, hob = (
        (8, _SINGLE_EXP_SHIFT, _SINGLE_EXP_BIAS, _SINGLE_FRACT_HOB)
        if single
        else (11, _EXP_SHIFT, _EXP_BIAS, _FRACT_HOB)
    )
    total = 32 if single else 64
    negative = bool(bits >> (shift + width))
    fract = bits & (hob - 1)
    bin_exp = (bits >> shift) & ((1 << width) - 1)
    if bin_exp == (1 << width) - 1:
        return "NaN" if fract else ("-Infinity" if negative else "Infinity")
    if bin_exp == 0:
        if not fract:
            return "-0.0" if negative else "0.0"
        leading = total - fract.bit_length()
        shift_up = leading - (total - 1 - shift)  # normalize a denormal
        fract <<= shift_up
        bin_exp = 1 - shift_up
        significant = total - leading
    else:
        fract |= hob
        significant = shift + 1
    dec_exponent, digits = _digits(bin_exp - bias, fract << (_EXP_SHIFT - shift), significant)
    return _layout(negative, dec_exponent, digits)


def java_double(value: float) -> str:
    """Double.toString: plain decimal for 10^-3 <= |x| < 10^7, else d.dddEn."""
    return _to_string(struct.unpack("<Q", struct.pack("<d", float(value)))[0], single=False)


def java_float(value: float) -> str:
    """Float.toString of the float nearest to value.  A value no float holds (a double beyond
    the float range) is printed as the double it is."""
    try:
        single = struct.unpack("<f", struct.pack("<f", value))[0]
    except OverflowError:
        return java_double(value)
    return _to_string(struct.unpack("<I", struct.pack("<f", single))[0], single=True)
