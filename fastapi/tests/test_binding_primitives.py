"""A primitive number parameter (``@RequestParam int deviceChip``) converts as its wrapper class
through the conversion service, where an empty text is a NumberFormatException and not the null
a property editor reads; an absent value never reaches this conversion (handleNullValue answers it)."""

import pytest

from fastbee.web.binding import convert
from fastbee.web.convert import ConversionError


def test_primitive_int_reads_like_its_wrapper():
    assert convert("1", "int") == 1
    assert convert(" 10 ", "int") == 10  # trimAllWhitespace
    assert convert("0x1F", "int") == 31
    assert convert("2147483647", "int") == 2147483647


def test_primitive_float_and_double():
    assert convert("1.5", "double") == 1.5
    assert convert("1.5", "float") == 1.5
    assert convert("3", "long") == 3
    assert convert("7", "short") == 7
    assert convert("7", "byte") == 7


def test_primitive_elements_of_an_array():
    assert convert("1, 2", "int[]") == [1, 2]
    assert convert(["3", "4"], "long[]") == [3, 4]


@pytest.mark.parametrize("text", ["", "x", "1.5", "2147483648"])
def test_primitive_int_refuses_what_its_wrapper_refuses(text):
    with pytest.raises(ConversionError):
        convert(text, "int")
