"""JSON input that matches Jackson 2.12.7 (jackson-databind 2.12.7.1) on the Spring Boot web side.

``read_value(text, target)`` turns a ``@RequestBody`` into the value Jackson would build, and on
any failure raises ``JsonBodyError`` carrying exactly the text ``HttpMessageNotReadableException
.getMessage()`` gives ``GlobalExceptionHandler`` (``"JSON parse error: <original>; nested
exception is <cause class>: <original with location and reference chain>"``; a String into an
array type becomes Spring's ``"Type definition error: ..."`` instead).  ``target`` is a
``JavaBean`` subclass or a type string as the ``Field`` tables write them: ``"Long"``, ``"int"``,
``"SysUser"``, a FQCN, ``"List<SysRole>"``, ``"Set<String>"``, ``"Map<String,Object>"``,
``"Long[]"``, ``"java.util.Date"``, ``"LocalDateTime"``, ``"JSONObject"``, ``"byte[]"``, ``"T"``.
It returns the populated bean or Python value; ``Content-Length: 0`` never reaches this module
(the dispatcher answers "Required request body is missing" itself).

Every rule below was measured against the jars themselves.  tests/oracle/JsonReaderOracle.java
builds the ObjectMapper Boot gives Spring MVC (Jackson2ObjectMapperBuilder defaults, FastBee's
ApplicationConfig timeZone customizer, WRITE_DATES_AS_TIMESTAMPS off) and wraps the body the way
``AbstractJackson2HttpMessageConverter.readJavaType`` does; tests/test_jackson_reader_oracle.py
runs tests/fixtures/jackson_reader/corpus.txt through both sides line by line.  The corpus comes
from tools/gen_reader_corpus.py: a body for each kind of trouble under every type, and the date
texts at the edges of their forms.  The date rules were read off the JDK 8 sources on this
machine too, which fastbee/web/zones.py and fastbee/web/tztable.py follow.

Tokens
- The quoted Source is always ``org.springframework.util.StreamUtils$NonClosingInputStream``
  because Spring wraps the UTF-8 body in ``StreamUtils.nonClosing``.  Core parse errors report
  the position after the offending character (column = 1-based position of the next unread
  char); data-binding errors report the position where the value token starts; empty input
  reports ``line: 1, column: 0``.
- End of input inside a document is ``com.fasterxml.jackson.core.io.JsonEOFException``:
  "Unexpected end-of-input: expected close marker for Object/Array (start marker at [...])"
  after a value or an opening bracket, "Unexpected end-of-input within/between Object/Array
  entries" after a name or a colon, "... in VALUE_STRING" inside a string, "... in character
  escape sequence" inside an escape.  Right after a comma the parser reads the next entry
  itself and raises a plain ``JsonParseException`` with the "within/between ... entries" text.

Values
- Empty or whitespace-only content raises "No content to map due to end-of-input" for structured
  targets (beans, containers, byte[]) and is null for scalars and ``Object``; the literal ``null``
  is null everywhere, the primitive defaults for ``int``/``long``/``boolean``/``double``.
- Numbers: JSON ints parse with Java semantics (Unicode digits, leading ``+``); a JSON number
  beyond long says "Numeric value (n) out of range of long (-9223372036854775808 -
  9223372036854775807)" for ``Long`` and ``long``, "... of int (-2147483648 - 2147483647)" for
  ``Integer``, ``int`` and ``Short`` (an ``InputCoercionException`` at the position after the
  number); a JSON float in range truncates toward zero (1.5 -> 1); a JSON string out of range
  for int says "Overflow: numeric value (n) out of range of int (-2147483648 -2147483647)" (mind
  the missing space) and for long "not a valid ``long`` value".
- Strings: any scalar converts (numbers keep their raw JSON text, 1.50 stays "1.50"); into a
  number a String is trimmed, ``""`` is null, blank raises "Cannot coerce blank String (all
  whitespace) to ...".  Booleans accept only the true/false spellings, 1/0, and null; floats
  don't convert.  ``BigDecimal`` reads "-0.0" as 0.0.
- Enums: a number is the ordinal, outside the constants "index value outside legal index range
  [0..n]"; a blank String says "Cannot coerce empty String ("") to `X` value (but could if
  coercion was enabled using `CoercionConfig`)"; the name is trimmed before it is matched; plain
  ASCII digits (no sign) name the constant by ordinal; anything else "not one of the values
  accepted for Enum class: [...]".
- ``byte[]`` decodes base64 MIME-NO-LINEFEEDS (spaces skipped, padding required); the error text
  quotes the input from just past the offending character.  It yields Python ``bytes``.
- ``Object`` (and an erased ``T``) yields a dict in JSON order for objects, a list for arrays,
  Python ints for any JSON int, floats for JSON floats.

Dates
- ``java.util.Date`` with a ``@JsonFormat`` pattern parses with a lenient SimpleDateFormat in
  the application zone (month 13 and hour 24 roll over, trailing text is ignored, failure says
  ``expected format "yyyy-MM-dd HH:mm:ss"``); epoch millis keep working.
- Without a pattern StdDateFormat reads the trimmed text.  ``null`` is null.  A plain number is
  epoch millis; beyond long a positive one says "not compatible with any of standard forms
  (...)" and a negative one "Timestamp value X out of 64-bit value range", which the caller
  repeats without its "Cannot parse date" wrapper.  What looks like ISO-8601 (eight characters
  at least, a digit of any script at 0, 3 and 5, a dash at 4) takes the fast path: ``yyyy-MM-dd``,
  or ``yyyy-MM-dd'T'HH:mm:ss`` with an optional fraction of up to nine digits and an optional
  zone ``Z``, ``±HH``, ``±HHMM`` or ``±HH:MM`` whose size nobody checks (``+25:00`` and ``+08:60``
  parse, a lowercase ``z`` does not, and no zone means the application zone); more than nine
  digits say "invalid fractional seconds '...'; can use at most 9 digits", and a text that only
  looks the part "while it seems to fit format 'yyyy-MM-dd'" (no T, ten characters at most)
  or "... 'yyyy-MM-dd'T'HH:mm:ss.SSSX', parsing fails (leniency? null)".  Anything else is read
  as RFC 1123, ``EEE, dd MMM yyyy HH:mm:ss zzz``, lenient: spaces and tabs are skipped before
  each field, digits come in any count, the weekday is not checked, text after the last field
  is ignored, and the zone is ``+hhmm``, ``GMT`` with an optional ``±hh:mm``, or a name from the
  JDK's zone table (fastbee/web/tztable.py, tried in the formatter's zone, the default zone, then
  row by row): a standard name gives the raw offset, a daylight name the raw one plus the saving,
  and where the zone saves nothing or names both alike the zone's history decides.  What fits
  none of these says "not compatible with any of standard forms (...)".
- The calendar is GregorianCalendar's: a lenient field rolls into the others, dates before
  1582-10-15 are Julian, and before a zone's first transition its raw offset applies.
- ``LocalDateTime`` parses its pattern with java.time's SMART rules (24:00:00 rolls, month 13 and
  24:30:00 fail), otherwise ISO_LOCAL_DATE_TIME; raw timestamps are refused for it.  The
  messages come from fastbee/web/jtime.py.

Beans and containers
- A failure is born without a path and gains one segment per level on the way out: a bean
  property wraps whatever its own deserializer raised with ``Bean["prop"]``, a collection what
  the element's deserializer raised with ``Raw[size]``, and arrays and String collections also
  the token errors of their own loop (``java.lang.Object[][i]``); a Map wraps a value's failure
  unless it is a bare core exception; an untyped ``Object`` adds nothing.  A wrapped core
  exception is renamed ``com.fasterxml.jackson.databind.JsonMappingException``, a databind one
  keeps its class, and the chain prints as ``(through reference chain: ...->...)``.
- Beans: JSON names map to ``__fields__``, unknown properties are skipped, getter-only properties
  (``admin``) are ignored, null assigns the Java default (0/false for primitives), duplicate keys
  keep the last value, and a scalar body goes through the bean's single-value constructor
  (``SysUser(Long)``, ``SysRole(Long)``, ``PageResult(Long)`` -- the only such constructors in the
  Java sources; a number without one says "Cannot construct instance of ... no int/Int-argument
  constructor/factory method to deserialize from Number value (5)"; a String "null" is a String
  there, so into a ``long`` it says "not a valid ``long`` value").
- Containers: ``List`` and arrays become lists, ``Set`` a set, ``Map`` and ``JSONObject`` dicts
  in JSON order (Jackson fills an abstract Map with a LinkedHashMap, fastjson2's extends one).
  A message naming a Map type says the class its own deserializer reports with,
  ``java.util.LinkedHashMap`` for an abstract Map and ``java.util.HashMap`` for a HashMap; a
  container naming its element type says the declared class (``java.util.ArrayList<java.util.Map<
  java.lang.String,java.lang.Object>>``, ``[Ljava.util.Map;``).  A String into an array type is
  a Type definition error, into a List a token mismatch, into a Set or a Map "Cannot construct
  instance of `java.util.HashSet`" or "of `java.util.LinkedHashMap`"; an empty String into
  ``String[]`` names the element type, into ``Long[]`` the array class.

Known limits
- The body always arrives as decoded text, so a body that is not valid UTF-8 cannot raise
  Jackson's "Invalid UTF-8 start byte 0x.." (a dispatcher concern).
- A ``datetime`` holds the years 1..9999 and microseconds.  A date that names an instant outside
  them (any year before 1, the two Julian days before 0001-01-01, the year 10000 on) raises
  ``UnsupportedValue`` for a Date and fails its parse for a LocalDateTime, where Java would
  build the value; a LocalDateTime keeps microseconds where Java keeps nanoseconds.
- Zones are the JDK 8 table as it stands, transitions up to 2037: a zone whose rule goes on
  past its last transition keeps the last transition's offset there, which never matters for the
  application zone and only for RFC 1123 texts that name such a zone with a date after 2037.
- A SimpleDateFormat that matched a named zone keeps that zone for the parses that follow on
  the same thread; this reader reads every text as a fresh formatter does.
- A ``@JsonFormat`` pattern is read with the letters G, y, M, d, H, h, K, k, m, s, S, E, a, X
  and Z; day-of-year and week fields are refused as "expected format".
- Where java.time prints the fields of a failed parse, their order is the parse order, not the
  HashMap's (fastbee/web/jtime.py).
"""

from __future__ import annotations

import datetime as dt
import math
import re
import unicodedata
from decimal import Decimal
from typing import Any

from fastbee.web import jackson, zones
from fastbee.web.convert import ConversionError, _bigDecimal, _double, float32
from fastbee.web.errors import JsonBodyError
from fastbee.web.jackson import (
    Field,
    HashSet,
    JavaBean,
    JavaEnum,
    JFloat,
    LinkedHashMap,
    java_double,
    java_hash_order,
)
from fastbee.web.jtime import JTimeError, local_date_time, parse_local_date_time

# The class Jackson names as the Source, measured on the wrapped body stream.
_SOURCE = "org.springframework.util.StreamUtils$NonClosingInputStream"
_JSON_PARSE = "com.fasterxml.jackson.core.JsonParseException"
_JSON_EOF = "com.fasterxml.jackson.core.io.JsonEOFException"
_INPUT_COERCION = "com.fasterxml.jackson.core.exc.InputCoercionException"
_VALUE_INSTANTIATION = "com.fasterxml.jackson.databind.exc.ValueInstantiationException"
_VALID_VALUE = (
    "expected a valid value (JSON String, Number, Array, Object or token 'null', 'true' or 'false')"
)
_MAPPING = "com.fasterxml.jackson.databind.JsonMappingException"
# Jackson fills an abstract Map with a LinkedHashMap; the deserializer reports with that class, its
# callers with the declared one
_MAP_FALLBACK = {"java.util.Map": "java.util.LinkedHashMap", "java.util.HashMap": "java.util.HashMap"}
_MAP_KINDS = ("Map", "HashMap", "LinkedHashMap")
_INVALID_FORMAT = "com.fasterxml.jackson.databind.exc.InvalidFormatException"
_MISMATCHED = "com.fasterxml.jackson.databind.exc.MismatchedInputException"
_INVALID_DEFINITION = "com.fasterxml.jackson.databind.exc.InvalidDefinitionException"
_HEX = "0123456789abcdefABCDEF"

EPOCH_8 = dt.datetime(
    1970, 1, 1, 8
)  # the epoch as a naive GMT+8 wall clock, like the JDBC driver's datetimes

# The beans with a single-value constructor, found by grep over the Java sources; the constructor
# takes a Long and sets the named property.
_CREATORS = {
    "SysUser": ("Long", "userId", {}),
    "SysRole": ("Long", "roleId", {}),
    "PageResult": ("Long", "total", {"list": []}),
}


class _Fail(Exception):
    """A Jackson failure: its class, its message without location, and where it happened.

    ``core`` marks the jackson-core exceptions, which Spring renames to JsonMappingException when
    a bean property or array element wraps them.  ``prefix`` replaces the "JSON parse error: "
    head for the InvalidDefinitionException route.
    """

    def __init__(
        self,
        java_class: str,
        original: str,
        line: int | None = None,
        column: int = 0,
        *,
        core: bool = False,
        prefix: str | None = None,
    ):
        super().__init__(original)
        self.java_class = java_class
        self.original = original
        self.line, self.column = line, column
        self.core = core
        self.prefix = prefix
        self.chain: list[str] = []


def _fail(java_class: str, message: str, line: int | None, column: int, chain: list[str], **kwargs) -> _Fail:
    fail = _Fail(java_class, message, line, column, **kwargs)
    fail.chain = list(chain)
    return fail


def _raise(fail: _Fail) -> None:
    """The final message Spring's converter hands the GlobalExceptionHandler."""
    message = fail.original
    if fail.line is not None:
        message += f"\n at [Source: ({_SOURCE}); line: {fail.line}, column: {fail.column}]"
    java_class = fail.java_class
    if fail.chain:
        message += " (through reference chain: " + "->".join(fail.chain) + ")"
        if fail.core:
            java_class = _MAPPING
    prefix = fail.prefix if fail.prefix is not None else "JSON parse error: " + fail.original
    raise JsonBodyError(f"{prefix}; nested exception is {java_class}: {message}")


def _wrap(fail: _Fail, segment: str) -> _Fail:
    """Prepend one reference chain segment, the way JsonMappingException.wrapWithPath does."""
    fail.chain.insert(0, segment)
    return fail


class _ParseError(Exception):
    """A date text that the pattern or the standard forms refuse."""


class _FractionError(_ParseError):
    """More than 9 fractional-seconds digits."""


def _char_desc(code: int) -> str:
    """Jackson's _getCharDesc: control chars name their code, others the character."""
    if code == 0x20:
        return "' ' (code 32)"
    if code < 0x20 or code == 0x7F:
        return f"(CTRL-CHAR, code {code})"
    return f"'{chr(code)}' (code {code})"


# ---------------------------------------------------------------- the parser


class _Parser:
    """The UTF8StreamJsonParser rules at text level: tokens, messages and positions.

    A value token leaves its decoded text in ``token_raw`` and its number or boolean in
    ``token_value``; ``token_line``/``token_column`` are where it starts.  A string's content is
    read on first use: a failure in it happens inside the element's deserializer, which wraps it.
    """

    def __init__(self, text: str):
        self.text = text
        self.pos = 0
        self.row = 1
        self.row_start = 0
        self.token_line, self.token_column = 1, 0  # the "no token yet" location: (1, 0)
        self._raw, self._value = "", None
        self.pending = False  # a string token whose content no one has asked for yet
        self.last = None  # the last completed token; an EOF inside a value is reported "in" it, as "null" at the start
        self.open: list[tuple[str, int, int]] = []  # the open Object/Array contexts and where they started
        self.non_ascii = False  # the current row holds a character wider than one byte in UTF-8
        self.after_comma = False  # a separator was read in the current context

    # -- the token's text

    @property
    def token_raw(self) -> str:
        if self.pending:
            self._raw = self._value = self.read_string()
            self.pending = False
        return self._raw

    @property
    def token_value(self) -> Any:
        return self.token_raw if self.pending else self._value

    # -- positions and failures

    def location(self) -> tuple[int, int]:
        if not self.non_ascii:  # the common case: as many bytes as characters
            return self.row, self.pos - self.row_start + 1
        return self.row, len(self.text[max(self.row_start, 0) : self.pos].encode("utf-8")) + 1

    def mark_token(self) -> None:
        self.token_line, self.token_column = self.location()

    def fail(self, message: str, after: int = 0) -> None:
        """A JsonParseException at the position ``after`` more characters on."""
        self.pos += after
        raise _fail(_JSON_PARSE, message, *self.location(), [], core=True)

    def fail_eof(self, message: str, java_class: str = _JSON_EOF) -> None:
        raise _fail(java_class, message, *self.location(), [], core=True)

    def eof_in_value(self) -> None:
        self.fail_eof(f"Unexpected end-of-input in {self.last or 'null'}")

    def context_start(self) -> str:
        """JsonReadContext.startToString(): the root, or the open container and where it started."""
        if not self.open:
            return "root starting at [Source: (" + _SOURCE + "); line: 1, column: 0]"
        kind, line, column = self.open[-1]
        return f"{'Array' if kind == '[' else 'Object'} starting at [Source: ({_SOURCE}); line: {line}, column: {column}]"

    def close_marker_fail(self, ch: str) -> None:
        """A close marker that does not close the open context."""
        expected = "]" if ch == "}" else "}"
        self.fail(
            f"Unexpected close marker '{ch}': expected '{expected}' (for {self.context_start()})", after=1
        )

    # -- lexing

    def skip_ws(self) -> bool:
        """Skip whitespace; False at end of input.  \\r\\n counts as one line like Jackson's _skipCRLF."""
        while self.pos < len(self.text):
            ch = self.text[self.pos]
            if ch == "\n":
                self.pos += 1
                self.row += 1
                self.row_start = self.pos
                self.non_ascii = False
            elif ch == "\r":
                self.pos += 1
                if self.pos < len(self.text) and self.text[self.pos] == "\n":
                    self.pos += 1
                self.row += 1
                self.row_start = self.pos
                self.non_ascii = False
            elif ch in " \t":
                self.pos += 1
            elif ch == "﻿" and self.pos == 0:
                self.pos = 1  # the byte-level reader skips the UTF-8 byte-order mark at the start
                self.non_ascii = True
            else:
                self.non_ascii = self.non_ascii or ord(ch) > 127
                return True
        return False

    def next(self) -> str | None:
        """The next token at the root level, or None at end of input."""
        if not self.skip_ws():
            return None
        return self.value()

    def entry_done(self) -> bool:
        """Whether the open Object or Array holds a finished entry, after which a separator or the
        close marker must come."""
        return self.last not in (None, "START_OBJECT", "START_ARRAY", "FIELD_NAME") and not self.after_comma

    def next_token(self) -> str | None:
        """JsonParser.nextToken() in whatever context the parser stands: the next token anywhere,
        or None once the root value is complete and the input is at its end."""
        if self.last == "FIELD_NAME":
            return self.field_value()
        kind = self.open[-1][0] if self.open else None
        if kind == "{":
            if self.entry_done() and self.after_object_value() == "}":
                return self._done("END_OBJECT")
            if self.field_name() is None:
                return self._done("END_OBJECT")
            return self.last  # FIELD_NAME: the name is in token_raw
        if kind == "[":
            if self.entry_done() and self.after_array_value() == "]":
                return self._done("END_ARRAY")
            return self.array_value()
        if not self.skip_ws():
            self.last = None
            return None
        return self.value()

    def value(self, expected_value: bool = False) -> str:
        """Lex one value token at the current position, whitespace already skipped.  ``expected_value``
        marks the position after ``:`` inside an Object, where a close marker has its own message."""
        self.mark_token()
        self.after_comma = False
        ch = self.text[self.pos]
        if ch == "{":
            self.pos += 1
            self.open.append(("{", self.token_line, self.token_column))
            self.after_comma = False
            return self._done("START_OBJECT")
        if ch == "[":
            self.pos += 1
            self.open.append(("[", self.token_line, self.token_column))
            self.after_comma = False
            return self._done("START_ARRAY")
        if ch == '"':
            self.pending = True
            return self._done("VALUE_STRING")
        if ch == "-" or ch.isdigit():
            token = self.read_number()
            if not self.open:
                self.verify_root_space()
            return token
        if ch == "+":
            self.plus_number()
        if ch.isascii() and ch.isalpha():
            return self.read_word()
        self.odd_value(ch, expected_value)

    def _done(self, token: str) -> str:
        self.last = token
        return token

    def verify_root_space(self) -> None:
        """After a root-level number only whitespace or the end may follow (_verifyRootSpace)."""
        if self.pos < len(self.text) and self.text[self.pos] not in " \t\r\n":
            self.fail(
                f"Unexpected character ({_char_desc(ord(self.text[self.pos]))}): Expected space separating root-level values",
                after=1,
            )

    def odd_value(self, ch: str, expected_value: bool = False) -> str:
        """_handleOddValue: what stands where a value should."""
        if ch in "]}":
            if expected_value:
                self.fail(
                    f"Unexpected character ({_char_desc(ord(ch))}): {'expected a value' if ch == '}' else _VALID_VALUE}",
                    after=1,
                )
            self.close_marker_fail(ch)
        self.pos += 1
        self.fail(
            f"Unexpected character ({_char_desc(ord(ch))}): {'expected a value' if ch == ',' else _VALID_VALUE}"
        )

    def read_word(self, prefix: str = "") -> str:
        """true, false or null; NaN and Infinity are refused; anything else is an unrecognized token."""
        word = ""
        while self.pos < len(self.text):
            ch = self.text[self.pos]
            if ch.isascii() and ch.isalpha():
                word += ch
                self.pos += 1
                continue
            break
        if word in ("NaN", "Infinity"):
            self.fail(
                f"Non-standard token '{prefix}{word}': enable JsonParser.Feature.ALLOW_NON_NUMERIC_NUMBERS to allow"
            )
        if word in ("true", "false", "null") and not self._identifier_char():
            self._raw, self._value = word, {"true": True, "false": False, "null": None}[word]
            return self._done("VALUE_" + word.upper())
        self.unrecognized(word)

    def _identifier_char(self) -> bool:
        """Whether the character at the position continues an identifier (Character.isJavaIdentifierPart)."""
        if self.pos >= len(self.text):
            return False
        ch = self.text[self.pos]
        return ch in "_$" or ch.isalpha() or ch.isdigit()

    def unrecognized(self, matched: str) -> str:
        """_reportInvalidToken: the rest of the identifier is appended, its terminator consumed."""
        while self.pos < len(self.text):
            ch = self.text[self.pos]
            self.pos += 1
            if not (ch in "_$" or ch.isalpha() or ch.isdigit()):
                break
            matched += ch
        self.fail(
            f"Unrecognized token '{matched}': was expecting (JSON String, Number, Array, Object or token 'null', 'true' or 'false')"
        )

    def read_number(self) -> str:
        """An int or float token; the raw text is kept for coercions."""
        start = self.pos
        if self.text[self.pos] == "-":
            self.pos += 1
            if self.pos < len(self.text) and self.text[self.pos] == "I":
                return self.read_word("-")  # -Infinity, refused like Infinity
        if self.pos >= len(self.text):
            self.eof_in_value()
        ch = self.text[self.pos]
        if not ch.isdigit():
            self.fail(
                f"Unexpected character ({_char_desc(ord(ch))}) in numeric value: expected digit (0-9) to follow minus sign, for valid numeric value",
                after=1,
            )
        if ch == "0" and self.pos + 1 < len(self.text) and self.text[self.pos + 1].isdigit():
            self.fail("Invalid numeric value: Leading zeroes not allowed", after=1)
        self._digits()
        is_float = False
        if self.pos < len(self.text) and self.text[self.pos] == ".":
            self.pos += 1
            is_float = True
            self._decimal_digits()
        if self.pos < len(self.text) and self.text[self.pos] in "eE":
            self.pos += 1
            is_float = True
            if self.pos < len(self.text) and self.text[self.pos] in "+-":
                self.pos += 1
            if self.pos >= len(self.text):
                self.eof_in_value()
            self._decimal_digits("Exponent indicator not followed by a digit")
        self._raw = self.text[start : self.pos]
        self._value = float(self._raw) if is_float else int(self._raw)
        return self._done("VALUE_NUMBER_FLOAT" if is_float else "VALUE_NUMBER_INT")

    def _decimal_digits(self, message: str = "Decimal point not followed by a digit") -> None:
        if self.pos >= len(self.text):
            self.fail(f"Unexpected character ('.' (code 46)) in numeric value: {message}")  # hmm: only '.'?
        ch = self.text[self.pos]
        if not ch.isdigit():
            self.fail(f"Unexpected character ({_char_desc(ord(ch))}) in numeric value: {message}", after=1)
        self._digits()

    def _digits(self) -> None:
        while self.pos < len(self.text) and self.text[self.pos].isdigit():
            self.pos += 1

    def read_string(self) -> str:
        """Decode a quoted string; field names share the same rules."""
        self.pos += 1  # the opening quote
        out: list[str] = []
        while True:
            if self.pos >= len(self.text):
                self.fail_eof("Unexpected end-of-input in VALUE_STRING")
            ch = self.text[self.pos]
            if ch == '"':
                self.pos += 1
                return "".join(out)
            if ch == "\\":
                self.pos += 1
                out.append(self.escape())
                continue
            code = ord(ch)
            if code < 0x20:
                self.fail(
                    f"Illegal unquoted character ((CTRL-CHAR, code {code})): has to be escaped using backslash to be included in string value",
                    after=1,
                )
            out.append(ch)
            self.pos += 1
            self.non_ascii = self.non_ascii or code > 127

    def escape(self) -> str:
        if self.pos >= len(self.text):
            self.fail_eof("Unexpected end-of-input in character escape sequence")
        ch = self.text[self.pos]
        simple = {'"': '"', "/": "/", "\\": "\\", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
        if ch in simple:
            self.pos += 1
            return simple[ch]
        if ch != "u":
            self.fail(f"Unrecognized character escape '{ch}' (code {ord(ch)})", after=1)
        digits = ""
        for _ in range(4):
            if self.pos + 1 >= len(self.text):
                self.fail_eof("Unexpected end-of-input in character escape sequence")
            ch = self.text[self.pos + 1]
            if ch not in _HEX:
                self.fail(
                    f"Unexpected character ({_char_desc(ord(ch))}): expected a hex-digit for character escape sequence",
                    after=2,
                )
            self.pos += 1
            digits += ch
        self.pos += 1
        value = int(digits, 16)
        if 0xD800 <= value < 0xDC00 and self.text[self.pos : self.pos + 2] == "\\u":
            low = self.text[self.pos + 2 : self.pos + 6]
            if len(low) == 4 and all(c in _HEX for c in low) and 0xDC00 <= int(low, 16) < 0xE000:
                self.pos += 6
                return chr(0x10000 + ((value - 0xD800) << 10) + (int(low, 16) - 0xDC00))
        return (
            "?" if 0xD800 <= value < 0xE000 else chr(value)
        )  # a lone surrogate reads as '?', like the JDK's decoder

    def plus_number(self) -> None:
        """'+' takes the numeric path and always fails on the next character, as measured."""
        self.pos += 1
        if self.pos >= len(self.text):
            self.eof_in_value()
        ch = self.text[self.pos]
        self.fail(
            f"Unexpected character ({_char_desc(ord(ch))}) in numeric value: expected digit (0-9) to follow minus sign, for valid numeric value",
            after=1,
        )

    # -- object entries

    def field_name(self) -> str | None:
        """The next object entry: '"' -> decode the name, '}' -> None."""
        if not self.skip_ws():
            if self.after_comma:  # the parser's own read of the next entry name, a plain parse error
                self.fail_eof("Unexpected end-of-input within/between Object entries", _JSON_PARSE)
            self.eof_close()
        ch = self.text[self.pos]
        if ch == "}" and not self.after_comma:
            self.pos += 1
            self.open.pop()
            self._done("END_OBJECT")
            return None
        if ch == "]" and not self.after_comma:
            self.close_marker_fail(ch)
        if ch != '"':
            self.fail(
                f"Unexpected character ({_char_desc(ord(ch))}): was expecting double-quote to start field name",
                after=1,
            )
        self.mark_token()
        self._raw = self.read_string()
        self.after_comma = False
        self.last = "FIELD_NAME"  # an EOF inside the value that follows is reported "in" it
        return self._raw

    def field_value(self) -> str:
        """The ':' after a field name, then the value token."""
        if not self.skip_ws():
            self.eof_entries()
        if self.text[self.pos] != ":":
            got = self.text[self.pos]
            self.fail(
                f"Unexpected character ({_char_desc(ord(got))}): was expecting a colon to separate field name and value",
                after=1,
            )
        self.pos += 1
        if not self.skip_ws():
            self.eof_entries()
        return self.value(expected_value=True)

    def after_object_value(self) -> str:
        """',' (more entries) or '}' (done)."""
        if not self.skip_ws():
            self.eof_close()
        ch = self.text[self.pos]
        if ch == ",":
            self.pos += 1
            self.after_comma = True
            return ","
        if ch == "}":
            self.pos += 1
            self.open.pop()
            self.after_comma = False
            return "}"
        if ch == "]":
            self.close_marker_fail(ch)
        self.fail(
            f"Unexpected character ({_char_desc(ord(ch))}): was expecting comma to separate Object entries",
            after=1,
        )

    def eof_entries(self) -> None:
        self.fail_eof("Unexpected end-of-input within/between Object entries")

    # -- array elements

    def array_value(self) -> str:
        """A value token or ']' right after '[' or after ','."""
        if not self.skip_ws():
            if self.after_comma:
                self.fail_eof("Unexpected end-of-input within/between Array entries", _JSON_PARSE)
            self.eof_close()
        ch = self.text[self.pos]
        if ch == "]" and not self.after_comma:
            self.pos += 1
            self.open.pop()
            return self._done("END_ARRAY")
        if ch == "}" and not self.after_comma:
            self.close_marker_fail(ch)
        if ch in ",]}" and self.after_comma or ch == ",":
            self.fail(f"Unexpected character ({_char_desc(ord(ch))}): expected a value", after=1)
        return self.value()

    def after_array_value(self) -> str:
        """',' (more) or ']' (done)."""
        if not self.skip_ws():
            self.eof_close()
        ch = self.text[self.pos]
        if ch == ",":
            self.pos += 1
            self.after_comma = True
            return ","
        if ch == "]":
            self.pos += 1
            self.open.pop()
            self.after_comma = False
            return "]"
        if ch == "}":
            self.close_marker_fail(ch)
        self.fail(
            f"Unexpected character ({_char_desc(ord(ch))}): was expecting comma to separate Array entries",
            after=1,
        )

    def eof_close(self) -> None:
        kind, line, column = self.open[-1]
        name = "Object" if kind == "{" else "Array"
        self.fail_eof(
            f"Unexpected end-of-input: expected close marker for {name} (start marker at [Source: ({_SOURCE}); line: {line}, column: {column}])"
        )

    def skip_value(self, token: str) -> None:
        """Skip one value's structure; parse errors surface unchanged (the unknown-property skip
        does not wrap them)."""
        if token == "VALUE_STRING":
            self.token_raw
        elif token == "START_OBJECT":
            self.walk(lambda name, inner: self.skip_value(inner), object=True)
        elif token == "START_ARRAY":
            self.walk(lambda inner: self.skip_value(inner))

    def walk(self, visit, object: bool = False) -> None:
        """p.skipChildren(): the entries or elements of the open container, each handed to ``visit``."""
        if object:
            while True:
                name = self.field_name()
                if name is None:
                    return
                visit(name, self.field_value())
                if self.after_object_value() == "}":
                    return
        else:
            while True:
                inner = self.array_value()
                if inner == "END_ARRAY":
                    return
                visit(inner)
                if self.after_array_value() == "]":
                    return


# ---------------------------------------------------------------- measured coercion helpers


_TOKEN_TEXT = {
    "START_OBJECT": "Object value (token `JsonToken.START_OBJECT`)",
    "START_ARRAY": "Array value (token `JsonToken.START_ARRAY`)",
    "VALUE_STRING": "String value (token `JsonToken.VALUE_STRING`)",
    "VALUE_NUMBER_INT": "Integer value (token `JsonToken.VALUE_NUMBER_INT`)",
    "VALUE_NUMBER_FLOAT": "Floating-point value (token `JsonToken.VALUE_NUMBER_FLOAT`)",
    "VALUE_TRUE": "Boolean value (token `JsonToken.VALUE_TRUE`)",
    "VALUE_FALSE": "Boolean value (token `JsonToken.VALUE_FALSE`)",
}

_WRAPPERS = {
    "str": "java.lang.String",
    "Integer": "java.lang.Integer",
    "int": "int",
    "Long": "java.lang.Long",
    "long": "long",
    "Boolean": "java.lang.Boolean",
    "boolean": "boolean",
    "Double": "java.lang.Double",
    "double": "double",
    "Float": "java.lang.Float",
    "float": "float",
    "Short": "java.lang.Short",
    "BigDecimal": "java.math.BigDecimal",
    "Date": "java.util.Date",
    "LocalDateTime": "java.time.LocalDateTime",
}

_BLANK = "Cannot coerce blank String (all whitespace) to `{}` value (but could if coercion was enabled using `CoercionConfig`)"


def canonical(jtype: tuple) -> str:
    """JavaType.toCanonical(): the type name Jackson prints in its messages."""
    kind = jtype[0]
    if kind == "scalar":
        return _WRAPPERS[jtype[1]]
    if kind == "object":
        return "java.lang.Object"
    if kind == "bytes":
        return "byte[]"
    if kind in ("bean", "enum"):
        return jtype[1].__java_name__
    if kind == "map":
        return f"{jtype[2] if len(jtype) > 2 else 'java.util.Map'}<java.lang.String,{canonical(jtype[1])}>"
    if kind == "list":
        return f"{jtype[2] if len(jtype) > 2 else 'java.util.ArrayList'}<{canonical(jtype[1])}>"
    if kind == "set":
        return f"{jtype[2] if len(jtype) > 2 else 'java.util.HashSet'}<{canonical(jtype[1])}>"
    if kind == "array":
        return canonical(jtype[1]) + "[]"
    raise TypeError(kind)


_LOW = "".join(chr(code) for code in range(0x21))


def _trim(text: str) -> str:
    """String.trim(): the characters up to U+0020 at both ends."""
    return text.strip(_LOW)


def _is_blank(text: str) -> bool:
    """StdDeserializer._isBlank: nothing but characters up to U+0020."""
    return not text.strip(_LOW)


class UnsupportedValue(Exception):
    """A value Jackson builds that no Python value holds: a date outside the years 1..9999."""


def _java_integer(text: str) -> int | None:
    """What Long.parseLong reads: an optional sign and Unicode decimal digits; None for anything else."""
    sign = 1
    if text[:1] in ("+", "-"):
        sign, text = (-1 if text[0] == "-" else 1), text[1:]
    if not text:
        return None
    value = 0
    for ch in text:
        if unicodedata.category(ch) != "Nd":
            return None
        value = value * 10 + unicodedata.digit(ch)
    return sign * value


def _weird_string(parser: _Parser, target: str, text: str, reason: str, chain: list[str]) -> _Fail:
    return _fail(
        _INVALID_FORMAT,
        f'Cannot deserialize value of type `{target}` from String "{text}": {reason}',
        parser.token_line,
        parser.token_column,
        chain,
    )


def _mismatch(parser: _Parser, target: str, token: str, chain: list[str]) -> _Fail:
    return _fail(
        _MISMATCHED,
        f"Cannot deserialize value of type `{target}` from {_TOKEN_TEXT[token]}",
        parser.token_line,
        parser.token_column,
        chain,
    )


def _construct(
    parser: _Parser, target: str, token: str, raw: str, chain: list[str], creators: bool = True
) -> _Fail:
    """The "no X-argument constructor" message for a bean or a Map without a matching creator."""
    if token == "VALUE_STRING":
        detail = (
            f"no String-argument constructor/factory method to deserialize from String value ('{_trim(raw)}')"
        )
    elif token == "VALUE_NUMBER_INT":
        value = int(raw)
        if not -(2**63) <= value < 2**63:
            detail = (
                f"no BigInteger-argument constructor/factory method to deserialize from Number value ({raw})"
            )
        elif -(2**31) <= value < 2**31:
            detail = (
                f"no int/Int-argument constructor/factory method to deserialize from Number value ({raw})"
            )
        else:
            detail = (
                f"no long/Long-argument constructor/factory method to deserialize from Number value ({raw})"
            )
    elif token == "VALUE_NUMBER_FLOAT":
        detail = f"no double/Double-argument constructor/factory method to deserialize from Number value ({java_double(float(raw))})"
    else:
        detail = f"no boolean/Boolean-argument constructor/factory method to deserialize from boolean value ({str(token == 'VALUE_TRUE').lower()})"
    noted = " (although at least one Creator exists)" if creators else ""
    return _fail(
        _MISMATCHED,
        f"Cannot construct instance of `{target}`{noted}: {detail}",
        parser.token_line,
        parser.token_column,
        chain,
    )


def _typedef(
    parser: _Parser, target: str, token: str, raw: str, chain: list[str], component_text: str
) -> _Fail:
    detail = f"no String-argument constructor/factory method to deserialize from String value ('{raw}')"
    return _fail(
        _INVALID_DEFINITION,
        f"Cannot construct instance of `{target}`: {detail}",
        parser.token_line,
        parser.token_column,
        chain,
        prefix=f"Type definition error: [array type, component type: {component_text}]",
    )


def _blank(parser: _Parser, target: str, chain: list[str]) -> _Fail:
    return _fail(_INVALID_FORMAT, _BLANK.format(target), parser.token_line, parser.token_column, chain)


_EMPTY = 'Cannot coerce empty String ("") to {} (but could if coercion was enabled using `CoercionConfig`)'


def _empty(parser: _Parser, what: str, chain: list[str]) -> _Fail:
    """An empty or blank String where Jackson would have to invent a bean, a collection or a map."""
    return _fail(_INVALID_FORMAT, _EMPTY.format(what), parser.token_line, parser.token_column, chain)


def _unsigned_zero(value: Decimal) -> Decimal:
    """BigDecimal keeps no sign for zero: "-0.0" reads as 0.0."""
    return value.copy_abs() if not value else value


def _number_coercion_fail(parser: _Parser, raw: str, width: int, chain: list[str]) -> _Fail:
    """A JSON number out of range of the int or long it is read into: an InputCoercionException
    the parser raises once it has read the number, hence at the position after it."""
    if width == 64:
        message = f"Numeric value ({raw}) out of range of long (-9223372036854775808 - 9223372036854775807)"
    else:
        message = f"Numeric value ({raw}) out of range of int (-2147483648 - 2147483647)"
    return _fail(_INPUT_COERCION, message, *parser.location(), chain, core=True)


# ---------------------------------------------------------------- java.util.Date

_DATE_TIME = re.compile(
    r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2})(?::([0-9]{2})(?:\.([0-9]{1,}))?)?([Zz]|[+-][0-9]{2}(?::?[0-9]{2})?)?\Z"
)
_DATE_ONLY = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})\Z")
_PLAIN_NUMBER = re.compile(r"-?[0-9]+\Z")
_STD_FORMS = '"yyyy-MM-dd\'T\'HH:mm:ss.SSSX", "yyyy-MM-dd\'T\'HH:mm:ss.SSS", "EEE, dd MMM yyyy HH:mm:ss zzz", "yyyy-MM-dd"'
_ISO_PATTERN = "yyyy-MM-dd'T'HH:mm:ss.SSSX"
_PLAIN_PATTERN = "yyyy-MM-dd"
_RFC1123_PATTERN = "EEE, dd MMM yyyy HH:mm:ss zzz"
_MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_MONTHS_SHORT = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_WEEKDAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")
_WEEKDAYS_SHORT = ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat")
_SDF_TOKEN = re.compile(r"G+|y+|M+|d+|H+|h+|K+|k+|m+|s+|S+|E+|a|X+|Z+|z+|''|'[^']+'|[^a-zA-Z']+")
_SDF_NUMBER = re.compile(r"-?\d+")  # DecimalFormat: an optional minus, then decimal digits of any script
_ANCHOR = dt.datetime(1970, 1, 1)
_ANCHOR_ORDINAL = _ANCHOR.toordinal()


class _ParseError(Exception):
    """A date text that the pattern or the standard forms refuse."""


class _FractionError(_ParseError):
    """More than 9 fractional-seconds digits."""


class _SdfError(_ParseError):
    """A text that does not fit its SimpleDateFormat pattern."""


def _shift(moment: dt.datetime, ms: int) -> dt.datetime:
    """The moment moved by whole milliseconds; outside the years 1..9999 there is no datetime."""
    try:
        return moment + dt.timedelta(milliseconds=ms)
    except (OverflowError, ValueError):
        raise UnsupportedValue(f"{moment.isoformat()} shifted by {ms} ms") from None


def _from_epoch_ms(ms: int) -> dt.datetime:
    """A java.util.Date epoch value as the naive GMT+8 wall clock the DB layer uses."""
    return _shift(EPOCH_8, ms)


_BEFORE_HISTORY = dt.datetime(1, 1, 1)  # any instant before the first transition of every zone
_FIRST_ORDINAL = (
    dt.date(1970, 1, 1).toordinal() - 719468
)  # turns a count of days since 0000-03-01 into one where 0001-01-01 is day 1


def _proleptic(year: int, month: int) -> int:
    """jackson.ordinal beyond datetime's years: the first of the month as a proleptic Gregorian
    day number, for a year that is past the cutover, so never a Julian one."""
    shifted, march = year - (month <= 2), month + (-3 if month > 2 else 9)  # a year that starts in March
    return (
        shifted * 365
        + shifted // 4
        - shifted // 100
        + shifted // 400
        + (153 * march + 2) // 5
        + _FIRST_ORDINAL
    )


def _lenient_fields(
    year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0, millis: int = 0
) -> tuple[int, int]:
    """The GregorianCalendar reading of calendar fields, lenient, as a day number (0001-01-01 of
    the Gregorian calendar is day 1) and a time of day in milliseconds.  A month or a day of any
    size rolls into the others, and a day before 1582-10-15 is a Julian one.  A year before 1 is
    refused: this port has no era."""
    month_total = month - 1
    year, month = year + month_total // 12, month_total % 12 + 1
    if year < 1:
        raise UnsupportedValue(f"year {year}")
    day_number = (_proleptic(year, month) if year > 9999 else jackson.ordinal(year, month)) + (day - 1)
    if year < 1582 or (year == 1582 and day_number < jackson.CUTOVER_ORDINAL):
        day_number = jackson.ordinal(year, month, julian=True) + (day - 1)
    return day_number, ((hour * 60 + minute) * 60 + second) * 1000 + millis


def _wall_clock(day_number: int, time_ms: int) -> dt.datetime:
    """A wall clock given as a day number and a time of day, as a naive datetime."""
    try:
        return _shift(dt.datetime.fromordinal(day_number), time_ms)
    except (ValueError, OverflowError):
        raise UnsupportedValue(f"day number {day_number}") from None


def _zone_wall(day_number: int, time_ms: int) -> dt.datetime:
    """The wall clock a zone lookup needs.  Outside the years 1..9999 there is none.  Before the
    year 1 every zone is still on its raw offset, which any early instant reads off; after 9999
    no instant this port could build comes of it whatever the offset."""
    try:
        return _wall_clock(day_number, time_ms)
    except UnsupportedValue:
        return _BEFORE_HISTORY


def _app_offset_ms(day_number: int, time_ms: int) -> int:
    """The application zone's offset for a wall clock."""
    return zones.offset_at_wall(jackson.APP_ZONE, _zone_wall(day_number, time_ms)) * 1000


def _from_parts(day_number: int, time_ms: int, offset_ms: int) -> dt.datetime:
    """The GMT+8 wall clock of the instant at a wall clock that lies ``offset_ms`` east of Greenwich."""
    return _shift(_ANCHOR, (day_number - _ANCHOR_ORDINAL) * 86400000 + time_ms - offset_ms + 8 * 3600 * 1000)


def _from_wall(fields: tuple[int, int]) -> dt.datetime:
    """A wall-clock time read in the application zone, as the GMT+8 wall clock of its instant."""
    return _from_parts(*fields, _app_offset_ms(*fields))


def _read_date(
    parser: _Parser, fmt: str | None, token: str, raw: str, value: float, chain: list[str]
) -> dt.datetime | None:
    if token == "VALUE_NUMBER_INT":
        if not -(2**63) <= value < 2**63:
            raise _fail(
                _INVALID_FORMAT,
                f"Cannot deserialize value of type `java.util.Date` from number {value}: not a valid 64-bit `long` for creating `java.util.Date`",
                parser.token_line,
                parser.token_column,
                chain,
            )
        return _from_epoch_ms(value)
    if token == "VALUE_NUMBER_FLOAT":
        raise _mismatch(parser, "java.util.Date", token, chain)
    if token != "VALUE_STRING":
        raise _mismatch(parser, "java.util.Date", token, chain)
    text = _trim(raw)
    if text == "":
        return None
    if fmt:
        try:
            return _sdf_parse(text, fmt)
        except _ParseError:
            raise _weird_string(parser, "java.util.Date", text, f'expected format "{fmt}"', chain) from None
    return _std_date(parser, text, chain)


def _looks_iso(text: str) -> bool:
    """StdDateFormat.looksLikeISO8601: eight characters at least, a decimal digit of any script at
    0, 3 and 5, a dash at 4."""
    digit = lambda at: unicodedata.category(text[at]) == "Nd"  # noqa: E731
    return len(text) >= 8 and digit(0) and digit(3) and text[4] == "-" and digit(5)


def _std_date(parser: _Parser, text: str, chain: list[str]) -> dt.datetime | None:
    """StdDateFormat.parse: a number is epoch millis, what looks like ISO-8601 takes the fast
    path, anything else the RFC 1123 format."""
    if text == "null":
        return None
    if _PLAIN_NUMBER.fullmatch(text):
        value = int(text)
        if not -(2**63) <= value < 2**63:
            if text[0] == "-":  # the ParseException of parseAsISO8601, which the caller repeats as it is
                raise _weird_string(
                    parser,
                    "java.util.Date",
                    text,
                    f"not a valid representation (error: Failed to parse Date value '{text}': Timestamp value {text} out of 64-bit value range)",
                    chain,
                )
            raise _std_fail(parser, text, chain, _std_not_compatible(text))
        return _from_epoch_ms(value)
    if _looks_iso(text):
        try:
            parsed = _parse_std_iso(text)
        except _FractionError as error:
            raise _std_fail(
                parser, text, chain, f"invalid fractional seconds '{error.args[0]}'; can use at most 9 digits"
            ) from None
        if parsed is not None:
            return parsed
        pattern = _PLAIN_PATTERN if "T" not in text and len(text) <= 10 else _ISO_PATTERN
        raise _std_fail(
            parser, text, chain, f"while it seems to fit format '{pattern}', parsing fails (leniency? null)"
        )
    try:
        return _sdf_parse(text, _RFC1123_PATTERN)
    except _SdfError:
        raise _std_fail(parser, text, chain, _std_not_compatible(text)) from None


def _std_fail(parser: _Parser, text: str, chain: list[str], reason: str) -> _Fail:
    return _weird_string(
        parser,
        "java.util.Date",
        text,
        f"not a valid representation (error: Failed to parse Date value '{text}': Cannot parse date \"{text}\": {reason})",
        chain,
    )


def _std_not_compatible(text: str) -> str:
    return f"not compatible with any of standard forms ({_STD_FORMS})"


def _parse_std_iso(text: str) -> dt.datetime | None:
    """StdDateFormat.parseAsISO8601: a plain date, or a datetime whose fields are two digits each,
    with a fraction of up to nine digits and an optional zone.  A zone has two-digit hours and
    minutes that no range bounds.  None means the fast path refuses the text."""
    only = _DATE_ONLY.fullmatch(text)
    if only is not None:
        return _from_wall(_lenient_fields(int(only[1]), int(only[2]), int(only[3])))
    found = _DATE_TIME.fullmatch(text)
    if found is None:
        return None
    fraction = found[7] or ""
    if len(fraction) > 9:
        raise _FractionError(fraction)
    offset = _zone_offset(found[8])
    if offset is None:
        return None
    fields = _lenient_fields(
        int(found[1]),
        int(found[2]),
        int(found[3]),
        int(found[4]),
        int(found[5]),
        int(found[6] or 0),
        int((fraction + "000")[:3]),
    )
    return _from_wall(fields) if found[8] is None else _from_parts(*fields, offset * 1000)


def _zone_offset(zone: str | None) -> int | None:
    """The ISO zone in seconds: no zone reads as the application zone, a lowercase z fits nothing."""
    if zone is None or zone == "Z":
        return 0
    if zone == "z":
        return None
    digits = zone[1:].replace(":", "")
    offset = int(digits[:2]) * 3600 + (int(digits[2:]) * 60 if len(digits) == 4 else 0)
    return -offset if zone[0] == "-" else offset


def _int_value(digits: str) -> int:
    """What intValue() keeps of the NumberFormat number: a long's low 32 bits, a double's saturation."""
    value = int(digits)
    if -(2**63) <= value < 2**63:
        return ((value + 2**31) % 2**32) - 2**31
    return -(2**31) if value < 0 else 2**31 - 1


def _century_window(formatter: int, now: dt.datetime) -> tuple[int, int]:
    """initializeDefaultCentury for a formatter made at ``now``: the year its two-digit years are
    read against, 80 years back, and that moment in milliseconds, both on the formatter's clock."""
    wall = now.astimezone(zones.Zone(formatter))
    try:
        start = wall.replace(year=wall.year - 80)
    except ValueError:  # a February 29: GregorianCalendar.add lands on the 28th
        start = wall.replace(year=wall.year - 80, day=28)
    offset = zones.offset_at_wall(formatter, start.replace(tzinfo=None))
    return start.year, (start.replace(tzinfo=None) - _ANCHOR) // dt.timedelta(milliseconds=1) - offset * 1000


def _sdf_parse(
    text: str, pattern: str, formatter_zone: int | None = None, now: dt.datetime | None = None
) -> dt.datetime:
    """SimpleDateFormat.parse over a wall-clock text, lenient and in the application zone (or the
    zone of row ``formatter_zone`` of the zone table, for a formatter made with another one;
    ``now`` is when it was made, where its two-digit-year window opens 80 years back, by default
    now, a fresh one): the fields of ``pattern`` in order, a literal matching one character each,
    spaces and tabs skipped before a field, digits in any count (at most the pattern's count when
    another field follows), text after the last field ignored.  Raises _SdfError when the text
    does not fit."""
    day_number, time_ms, offset_ms = _sdf_fields(text, pattern, formatter_zone, now)
    return (
        _from_wall((day_number, time_ms))
        if offset_ms is None
        else _from_parts(day_number, time_ms, offset_ms)
    )


def _sdf_fields(
    text: str, pattern: str, formatter_zone: int | None = None, now: dt.datetime | None = None
) -> tuple[int, int, int | None]:
    """The fields a SimpleDateFormat reads from ``text``, as _sdf_parse does: (day number, time
    of day in milliseconds, the zone offset in milliseconds or None for the formatter's zone)."""
    formatter = jackson.APP_ZONE if formatter_zone is None else formatter_zone
    tokens = _SDF_TOKEN.findall(pattern)
    fields: dict[str, int] = {
        "year": 1970,
        "month": 1,
        "day": 1,
        "hour": 0,
        "hour12": 0,
        "pm": 0,
        "minute": 0,
        "second": 0,
        "millis": 0,
    }
    offset: int | None = None  # an explicit zone offset in seconds; None leaves the zone to the calendar
    pos = 0
    window: tuple[int, int] | None = None  # the two-digit-year window, read once the pattern has one
    ambiguous = False
    zone_at: int | None = None  # where the z field's zone begins, to read it again for another century
    zone_start = 0

    def fail() -> None:
        raise _SdfError(text)

    def parsed() -> tuple[int, int]:
        """The fields read so far as a day number and a time of day."""
        hour = fields["hour"] % 12 + 12 * fields["pm"] if fields["hour12"] else fields["hour"]
        return _lenient_fields(
            fields["year"],
            fields["month"],
            fields["day"],
            hour,
            fields["minute"],
            fields["second"],
            fields["millis"],
        )

    def instant(day_number: int, time_ms: int) -> int:
        """The fields as an instant, at the offset the zone field gave or the formatter's zone."""
        offset_ms = (
            offset * 1000
            if offset is not None
            else zones.offset_at_wall(formatter, _zone_wall(day_number, time_ms)) * 1000
        )
        return (day_number - _ANCHOR_ORDINAL) * 86400000 + time_ms - offset_ms

    def skip() -> bool:
        """subParse skips the spaces and tabs before a field; reaching the end fails."""
        nonlocal pos
        while pos < len(text) and text[pos] in " \t":
            pos += 1
        return pos < len(text)

    def read(count: int, obey: bool) -> tuple[int, int]:
        """The digits of the next field as intValue() keeps them, and how many characters they
        take: all the digits, or at most ``count`` characters counted from before the skipped
        spaces when another field follows."""
        nonlocal pos
        start = pos
        if not skip():
            fail()
        actual = pos
        found = _SDF_NUMBER.match(text, pos, start + count if obey else len(text))
        if found is None or found[0] == "-":
            fail()
        pos = found.end()
        return _int_value(found[0]), pos - actual

    def number(count: int, obey: bool) -> int:
        return read(count, obey)[0]

    def names(long: tuple[str, ...], short: tuple[str, ...]) -> int:
        """matchString: the long names first, then the short ones, each the longest that fits,
        ignoring case; the index of the name in its tuple.  A name is matched where the field
        starts, before any spaces: only numbers and zones skip over those."""
        nonlocal pos
        if pos >= len(text):
            fail()
        for candidates in (long, short):
            best, found = 0, 0
            for index, name in enumerate(candidates):
                if name and len(name) > best and text[pos : pos + len(name)].lower() == name.lower():
                    best, found = len(name), index
            if best:
                pos += best
                return found
        fail()

    def named_zone(zone_at: int, zone_start: int) -> tuple[int, int]:
        """The z field at ``zone_at``: its zone's offset in seconds for the fields read so far, and
        how many characters it takes."""
        found = zones.zone_field(
            text, zone_at, _zone_wall(*parsed()), formatter, jackson.APP_ZONE, prefix_at=zone_start
        )  # as a formatter that has not matched a zone yet
        if found is None:
            fail()
        return found

    def signed_zone(colon: bool, count: int) -> None:
        nonlocal pos, offset
        if not skip():
            fail()
        sign = {"+": 1, "-": -1}.get(text[pos])
        found = None if sign is None else zones.numeric_zone(text, pos + 1, colon=colon, count=count)
        if found is None:
            fail()
        offset, taken = found
        pos += taken + (sign is not None)
        offset = sign * offset  # type: ignore[operator]

    for index, token in enumerate(tokens):
        if token.startswith("'"):
            for ch in token[1:-1] or "'":
                if pos >= len(text) or text[pos] != ch:
                    fail()
                pos += 1
            continue
        kind, count = token[0], len(token)
        if not kind.isalpha():  # a run of literal characters
            for ch in token:
                if pos >= len(text) or text[pos] != ch:
                    fail()
                pos += 1
            continue
        if kind not in "yMdHhKkmsSEaXZz":
            fail()  # a field this port does not read: day of year, week of year, era
        obey = kind in "yMdHhKkmsS" and index + 1 < len(tokens) and tokens[index + 1][0].isalpha()
        if kind == "y":
            value, taken = read(count, obey)
            if (
                count <= 2
                and taken == 2
                and all(unicodedata.category(ch) == "Nd" for ch in text[pos - 2 : pos])
            ):
                if window is None:
                    window = _century_window(formatter, now or dt.datetime.now(dt.timezone.utc))
                pivot = window[0]
                ambiguous = value == pivot % 100
                value += pivot // 100 * 100 + (100 if value < pivot % 100 else 0)
            fields["year"] = value
        elif kind == "M" and count <= 2:
            fields["month"] = number(count, obey)
        elif kind == "M":
            fields["month"] = names(_MONTHS, _MONTHS_SHORT) + 1
        elif kind == "d":
            fields["day"] = number(count, obey)
        elif kind == "H":
            fields["hour"] = number(count, obey)
        elif kind in "hk":  # the day hour that starts at 1: 24 is 0
            fields["hour"] = number(count, obey) % 24
        elif kind == "K":
            fields["hour"], fields["hour12"] = number(count, obey), 1
        elif kind == "h":
            fields["hour"], fields["hour12"] = number(count, obey) % 12, 1
        elif kind == "m":
            fields["minute"] = number(count, obey)
        elif kind == "s":
            fields["second"] = number(count, obey)
        elif kind == "S":  # a fraction of a second as it is written: "5" is five milliseconds
            fields["millis"] = number(count, obey)
        elif kind == "E":
            names(_WEEKDAYS, _WEEKDAYS_SHORT)  # looked up, not checked against the date
        elif kind == "a":  # matchString on AM and PM, where the field starts
            if text[pos : pos + 2].upper() not in ("AM", "PM"):
                fail()
            fields["pm"] = text[pos : pos + 2].upper() == "PM"
            pos += 2
        elif kind == "X":
            if not skip():
                fail()
            if text[pos] == "Z":
                pos += 1
                offset = 0
            else:
                signed_zone(colon=count == 3, count=count)
        elif kind == "Z" and count <= 3:
            signed_zone(colon=False, count=0)
        elif kind in "Zz":
            zone_start = pos  # where the JDK looks for a GMT prefix: before the spaces it skips
            if not skip():
                fail()
            zone_at = pos
            offset, taken = named_zone(zone_at, zone_start)
            pos += taken
        else:
            fail()
    day_number, time_ms = parsed()
    if ambiguous and instant(day_number, time_ms) < window[1]:  # type: ignore[index]
        fields["year"] += 100  # calb.addYear(100): the year that opens the window lies in the next century
        day_number, time_ms = parsed()
        if zone_at is not None:  # the zone's offset follows the date: a century on, it may be another one
            offset = named_zone(zone_at, zone_start)[0]
    return day_number, time_ms, offset * 1000 if offset is not None else None


# ---------------------------------------------------------------- LocalDateTime

_LDT = "java.time.LocalDateTime"


def _read_local_date_time(reader: "_Reader", fmt: str | None, chain: list[str]) -> dt.datetime | None:
    """LocalDateTimeDeserializer.deserialize for the token the parser holds (the caller fetched
    it); ``fmt`` is the field's @JsonFormat pattern, None the default ISO form."""
    p = reader.p
    token = p.last
    if token == "VALUE_STRING":
        text = _trim(p.token_raw)
        if text == "":
            return None  # an empty or blank text is null under the default lenient handling
        # the default form accepts a trailing UTC marker leniently and drops it
        body = (
            text[:-1] if fmt is None and len(text) > 10 and text[10] == "T" and text.endswith("Z") else text
        )
        try:
            return parse_local_date_time(body, fmt)
        except JTimeError as error:
            raise _weird_string(
                p,
                _LDT,
                text,
                f"Failed to deserialize {_LDT}: (java.time.format.DateTimeParseException) {error.args[0]}",
                chain,
            ) from None
    if token == "START_OBJECT":
        raise _mismatch(p, _LDT, token, chain)
    if token == "START_ARRAY":
        return reader.local_date_time_array(chain)
    if token == "VALUE_NUMBER_INT":
        raise _fail(
            _MISMATCHED,
            f"raw timestamp ({int(p.token_raw)}) not allowed for `{_LDT}`: need additional information such as an offset or time-zone (see class Javadocs)",
            p.token_line,
            p.token_column,
            chain,
        )
    raise _fail(_MISMATCHED, "Expected array or string.", p.token_line, p.token_column, chain)


# ---------------------------------------------------------------- target resolution


def _split_generics(text: str) -> list[str]:
    parts, depth, current = [], 0, ""
    for ch in text:
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif ch == "," and depth == 0:
            parts.append(current.strip())
            current = ""
            continue
        current += ch
    parts.append(current.strip())
    return parts


def _simple_type(name: str) -> tuple | None:
    return {
        "String": ("scalar", "str"),
        "java.lang.String": ("scalar", "str"),
        "Integer": ("scalar", "Integer"),
        "int": ("scalar", "int"),
        "Long": ("scalar", "Long"),
        "long": ("scalar", "long"),
        "Boolean": ("scalar", "Boolean"),
        "boolean": ("scalar", "boolean"),
        "Double": ("scalar", "Double"),
        "double": ("scalar", "double"),
        "Float": ("scalar", "Float"),
        "float": ("scalar", "float"),
        "Short": ("scalar", "Short"),
        "BigDecimal": ("scalar", "BigDecimal"),
        "java.math.BigDecimal": ("scalar", "BigDecimal"),
        "Object": ("object",),
        "java.lang.Object": ("object",),
        "T": ("object",),
        "Date": ("scalar", "Date"),
        "java.util.Date": ("scalar", "Date"),
        "LocalDateTime": ("scalar", "LocalDateTime"),
        "java.time.LocalDateTime": ("scalar", "LocalDateTime"),
        "byte[]": ("bytes",),
        "JSONObject": ("jsonobject", ("object",)),
        "com.alibaba.fastjson2.JSONObject": ("jsonobject", ("object",)),
    }.get(name)


def _resolve(target: Any) -> tuple:
    """A target class or type string -> an internal type tuple."""
    if isinstance(target, str):
        spec = target.strip()
        if spec.endswith("[]") and spec != "byte[]":
            return ("array", _resolve(spec[:-2]))
        found = re.fullmatch(r"(?:java\.util\.)?(List|Set|Map|HashMap|LinkedHashMap)<(.+)>", spec, re.S)
        if found:
            if found[1] in _MAP_KINDS:
                args = _split_generics(found[2])
                return ("map", _resolve(args[1]), "java.util." + found[1])
            return (found[1].lower(), _resolve(found[2]), "java.util." + found[1])
        simple = _simple_type(spec)
        if simple is not None:
            return simple
        klass = _bean_class(spec)
    elif isinstance(target, type):
        klass = target
    else:
        raise TypeError(f"no target type for {target!r}")
    if isinstance(klass, type) and issubclass(klass, JavaEnum):
        return ("enum", klass)
    if isinstance(klass, type) and issubclass(klass, JavaBean):
        return ("bean", klass)
    raise TypeError(f"no target type for {target!r}")


def _bean_class(spec: str) -> type:
    """A bean, by simple name or fully qualified Java name."""
    from fastbee.app import aliases

    klass = aliases.resolve(spec)
    if not (isinstance(klass, type) and issubclass(klass, (JavaBean, JavaEnum))):
        raise TypeError(f"no bean class for {spec}")
    return klass


def _field_type(java_type: str) -> tuple:
    """A Field table's java_type string -> an internal type tuple."""
    resolved = _resolve(java_type)
    if resolved[0] == "scalar" and resolved[1] in ("Float", "Short"):
        pass  # kept scalar below
    return resolved


_BEAN_FIELDS: dict[type, dict[str, Field]] = {}


def _bean_fields(cls: type) -> dict[str, Field]:
    fields = _BEAN_FIELDS.get(cls)
    if fields is None:
        fields = {field.out_name: field for field in cls.all_fields() if field.json_name is not None}
        _BEAN_FIELDS[cls] = fields
    return fields


# ---------------------------------------------------------------- the value reader


class _Reader:
    def __init__(self, parser: _Parser):
        self.p = parser

    def read(self, jtype: tuple, token: str) -> Any:
        """Read one value whose token the caller already fetched.  A failure is born without a
        path; the bean property, collection element, map entry or array slot it passes through on
        its way out prepends its own segment, as JsonMappingException.wrapWithPath does."""
        return self._read(jtype, token, [])

    def _read(self, jtype: tuple, token: str, chain: list[str]) -> Any:
        kind = jtype[0]
        if token == "VALUE_STRING":
            self.p.token_raw  # read here, inside this value's deserializer, so its failures are wrapped
        if kind == "bean":
            return self.bean(jtype[1], token, chain)
        if kind == "object":
            return self.object(token)
        if kind in ("map", "jsonobject"):
            return self.map(jtype, token, chain)
        if kind in ("list", "set", "array"):
            return self.container(jtype, token, chain)
        if kind == "enum":
            return self.enum(jtype[1], token, chain)
        if kind == "bytes":
            return self.bytes(token, chain)
        return self.scalar(jtype, token, chain)

    # -- beans

    def bean(self, cls: type, token: str, chain: list[str]) -> Any:
        name = cls.__java_name__
        if token != "START_OBJECT":
            if token == "START_ARRAY":
                raise _mismatch(self.p, name, token, chain)
            if token == "VALUE_STRING" and _is_blank(self.p.token_raw):
                raise _empty(self.p, f"`{name}` value", chain)
            creator = _CREATORS.get(cls.__name__)
            if creator:
                return self.creator(cls, creator, token, chain)
            raise _construct(self.p, name, token, self.p.token_raw, chain)
        fields = _bean_fields(cls)
        instance = cls()
        while True:
            name = self.p.field_name()
            if name is None:
                return instance
            token = self.p.field_value()
            field = fields.get(name)
            if field is None or self._getter_only(instance, field):
                self.p.skip_value(token)
            else:
                try:
                    value = self.field_value(field, token, chain)
                except _Fail as fail:
                    raise _wrap(fail, f'{cls.__java_name__}["{name}"]') from None
                setattr(instance, field.name, value)
            if self.p.after_object_value() == "}":
                return instance

    def _getter_only(self, instance: Any, field: Field) -> bool:
        """A derived property with no setter is ignored, like a getter-only Java bean property."""
        if not field.derived:
            return False
        attr = getattr(type(instance), field.name, None)
        return isinstance(attr, property) and attr.fset is None

    def creator(self, cls: type, creator: tuple, token: str, chain: list[str]) -> Any:
        """The bean's single-long constructor takes a JSON number, or a String that reads as a long."""
        _, field_name, extra = creator
        if token in ("VALUE_NUMBER_INT", "VALUE_NUMBER_FLOAT"):
            value = self.p.token_value
            if isinstance(value, int) and -(2**63) <= value < 2**63:
                return self._from_creator(cls, field_name, value, extra)
            raise _construct(self.p, cls.__java_name__, token, self.p.token_raw, chain)
        if token == "VALUE_STRING":
            text = _trim(self.p.token_raw)
            value = _java_integer(text)
            if value is not None and -(2**63) <= value < 2**63:
                return self._from_creator(cls, field_name, value, extra)
            raise _weird_string(self.p, "long", text, "not a valid `long` value", chain)
        raise _construct(self.p, cls.__java_name__, token, self.p.token_raw, chain)

    @staticmethod
    def _from_creator(cls: type, field_name: str, value: int, extra: dict) -> Any:
        instance = cls(**extra)
        setattr(instance, field_name, value)
        return instance

    def field_value(self, field: Field, token: str, chain: list[str]) -> Any:
        if token == "VALUE_NULL":
            return _null_value(field.java_type)
        return self.typed(field.java_type, token, chain, field.format)

    # -- bean field types

    def typed(self, java_type: str, token: str, chain: list[str], fmt: str | None = None) -> Any:
        """One bean field: its declared type, with the field's @JsonFormat pattern for a date."""
        jtype = _resolve(java_type)
        if jtype == ("scalar", "Date"):
            return self.date(fmt, token, chain)
        if jtype == ("scalar", "LocalDateTime"):
            return self.local_date_time(fmt, token, chain)
        return self.read(jtype, token)

    def date(self, fmt: str | None, token: str, chain: list[str]) -> Any:
        return _read_date(self.p, fmt, token, self.p.token_raw, self.p.token_value, chain)

    def local_date_time(self, fmt: str | None, token: str, chain: list[str]) -> Any:
        return _read_local_date_time(self, fmt, chain)

    def local_date_time_array(self, chain: list[str]) -> Any:
        """The array form [year, month, day, hour, minute, second, nano]: [] is null, the numbers
        may stop early, and the parser then reads on past the array, as the JDK's deserializer does."""
        p = self.p
        token = p.next_token()
        if token == "END_ARRAY":
            return None
        if token != "VALUE_NUMBER_INT":
            raise _fail(
                _MISMATCHED,
                f"Unexpected token ({token}) within Array, expected VALUE_NUMBER_INT",
                p.token_line,
                p.token_column,
                chain,
            )
        numbers = [self._int_value(chain)]
        for _ in range(4):
            numbers.append(self._int_value(chain) if p.next_token() == "VALUE_NUMBER_INT" else -1)
        if p.next_token() == "END_ARRAY":
            return self._local_date_time(numbers + [0, 0], chain)
        numbers.append(self._int_value(chain))
        if p.next_token() == "END_ARRAY":
            return self._local_date_time(numbers + [0], chain)
        nano = self._int_value(chain)
        if nano < 1000:
            nano *= 1_000_000  # READ_DATE_TIMESTAMPS_AS_NANOSECONDS is off: the number is milliseconds
        if p.next_token() != "END_ARRAY":
            raise _fail(
                _MISMATCHED,
                f"Unexpected token ({p.last}), expected END_ARRAY: Expected array to end",
                p.token_line,
                p.token_column,
                chain,
            )
        return self._local_date_time(numbers + [nano], chain)

    def _local_date_time(self, numbers: list[int], chain: list[str]) -> Any:
        """LocalDateTime.of: its DateTimeException is not caught in the array form.  A bean
        property wraps it without a location; at the root it leaves the message converter."""
        try:
            return local_date_time(*numbers)
        except JTimeError as error:
            if not chain:
                raise
            raise _fail(_MAPPING, error.args[0], None, 0, chain) from None

    def _int_value(self, chain: list[str]) -> int:
        """p.getIntValue() on the token the parser holds."""
        p = self.p
        if p.last == "VALUE_NUMBER_INT":
            value = p.token_value
            if -(2**31) <= value < 2**31:
                return value
            raise _number_coercion_fail(p, p.token_raw, 32, chain)
        if p.last == "VALUE_NUMBER_FLOAT":  # a cast: toward zero, stopping at the int bounds
            value = p.token_value
            return int(value) if math.isfinite(value) else 2**31 - 1 if value > 0 else -(2**31)
        if p.last is None:
            raise _fail(
                _JSON_PARSE,
                "Internal error: _parseNumericValue called when parser instance closed",
                *p.location(),
                chain,
                core=True,
            )
        raise _fail(
            _JSON_PARSE,
            f"Current token ({p.last}) not numeric, can not use numeric value accessors",
            *p.location(),
            chain,
            core=True,
        )

    # -- scalars

    def scalar(self, jtype: tuple, token: str, chain: list[str]) -> Any:
        name = jtype[1]
        if name == "str":
            return self.string(token, chain)
        if name in ("Integer", "int", "Long", "long", "Short"):
            return self.integer(name, token, chain)
        if name in ("Boolean", "boolean"):
            return self.boolean(name == "boolean", token, chain)
        if name in ("Double", "double", "Float", "float"):
            return self.floating(name, token, chain)
        if name == "BigDecimal":
            return self.bigDecimal(token, chain)
        if name == "Date":
            return _read_date(self.p, None, token, self.p.token_raw, self.p.token_value, chain)
        if name == "LocalDateTime":
            return _read_local_date_time(self, None, chain)
        raise TypeError(f"no scalar reader for {name}")

    def string(self, token: str, chain: list[str]) -> Any:
        if token in ("VALUE_STRING", "VALUE_NUMBER_INT", "VALUE_NUMBER_FLOAT", "VALUE_TRUE", "VALUE_FALSE"):
            return self.p.token_raw  # a number or boolean keeps its JSON text (1.50 stays "1.50")
        raise _mismatch(self.p, "java.lang.String", token, chain)

    def integer(self, name: str, token: str, chain: list[str]) -> Any:
        """int/Integer, long/Long and Short, from a JSON number (an in-range float truncates) or a
        String.  A JSON number is read as an int first, then as a long, then checked for a short."""
        p = self.p
        primitive = name in ("int", "long")
        wrapper = _WRAPPERS[name]
        wide = name in ("Long", "long")
        if token in ("VALUE_NUMBER_INT", "VALUE_NUMBER_FLOAT"):
            value = p.token_value
            width = 64 if wide else 32
            if token == "VALUE_NUMBER_INT":
                if not -(2**63) <= value < 2**63:
                    raise _number_coercion_fail(p, p.token_raw, width, chain)
                result = value
            else:
                if not math.isfinite(value) or not -(2.0**63) <= value <= 2.0**63:
                    raise _number_coercion_fail(p, p.token_raw, width, chain)
                result = max(-(2**63), min(2**63 - 1, int(value)))  # a cast saturates
            if not wide and not -(2**31) <= result < 2**31:
                raise _number_coercion_fail(p, p.token_raw, 32, chain)
            if name == "Short" and not -(2**15) <= result < 2**15:
                raise _fail(
                    _INPUT_COERCION,
                    f"Numeric value ({p.token_raw}) out of range of Java short",
                    *p.location(),
                    chain,
                    core=True,
                )
            return result
        if token != "VALUE_STRING":
            raise _mismatch(p, wrapper, token, chain)
        text = p.token_raw
        if _is_blank(text):  # "" is an empty coercion, anything else blank a failure
            if text == "":
                return 0 if primitive else None
            raise _blank(p, wrapper, chain)
        text = _trim(text)
        if text == "null":
            return 0 if primitive else None
        value = _java_integer(text)
        fits_long = value is not None and -(2**63) <= value < 2**63
        if name in ("Integer", "int"):
            if fits_long and -(2**31) <= value < 2**31:
                return value
            if fits_long:
                raise _weird_string(
                    p,
                    "int",
                    text,
                    f"Overflow: numeric value ({text}) out of range of int (-2147483648 -2147483647)",
                    chain,
                )
            raise _weird_string(p, "int", text, "not a valid `int` value", chain)
        if wide:
            if fits_long:
                return value
            raise _weird_string(p, "long", text, "not a valid `long` value", chain)
        if not fits_long or not -(2**31) <= value < 2**31:  # read as an int first
            raise _weird_string(p, "java.lang.Short", text, "not a valid Short value", chain)
        if -(2**15) <= value < 2**15:
            return value
        raise _weird_string(
            p, "java.lang.Short", text, "overflow, value cannot be represented as 16-bit value", chain
        )

    def boolean(self, primitive: bool, token: str, chain: list[str]) -> bool | None:
        """The wrapper reads a String case-insensitively, the primitive only in its six spellings."""
        p = self.p
        target = "boolean" if primitive else "java.lang.Boolean"
        if token in ("VALUE_TRUE", "VALUE_FALSE"):
            return p.token_value
        if token == "VALUE_NUMBER_INT":
            return p.token_value != 0
        if token != "VALUE_STRING":
            raise _mismatch(p, target, token, chain)
        text = p.token_raw
        if _is_blank(text):
            if text == "":
                return False if primitive else None
            raise _blank(p, target, chain)
        text = _trim(text)
        if text == "null":
            return False if primitive else None
        if text in ("true", "True", "TRUE") or not primitive and text.lower() == "true":
            return True
        if text in ("false", "False", "FALSE") or not primitive and text.lower() == "false":
            return False
        if primitive:
            raise _weird_string(
                p, target, text, 'only "true"/"True"/"TRUE" or "false"/"False"/"FALSE" recognized', chain
            )
        raise _weird_string(p, target, text, 'only "true" or "false" recognized', chain)

    def floating(self, name: str, token: str, chain: list[str]) -> Any:
        p = self.p
        primitive = name in ("double", "float")
        wrapper = _WRAPPERS[name]
        narrow = name == "double"
        if token in ("VALUE_NUMBER_INT", "VALUE_NUMBER_FLOAT"):
            return (
                JFloat(float32(float(p.token_value))) if name in ("Float", "float") else float(p.token_value)
            )
        if token != "VALUE_STRING":
            raise _mismatch(p, wrapper, token, chain)
        text = p.token_raw
        if _is_blank(text):
            if text == "":
                return 0.0 if primitive else None
            raise _blank(p, wrapper, chain)
        text = _trim(text)
        if text == "null":
            return 0.0 if primitive else None
        try:
            result = _double(text)
        except ConversionError:
            reason = f"not a valid `{wrapper.rsplit('.', 1)[-1]}` value" + (
                " (as String to convert)" if narrow else ""
            )
            raise _weird_string(p, wrapper, text, reason, chain) from None
        return JFloat(float32(result)) if name in ("Float", "float") else result

    def bigDecimal(self, token: str, chain: list[str]) -> Any:
        p = self.p
        if token in ("VALUE_NUMBER_INT", "VALUE_NUMBER_FLOAT"):
            return _unsigned_zero(Decimal(p.token_raw))
        if token != "VALUE_STRING":
            raise _mismatch(p, "java.math.BigDecimal", token, chain)
        text = p.token_raw
        if _is_blank(text):
            if text == "":
                return None
            raise _blank(p, "java.math.BigDecimal", chain)
        text = _trim(text)
        if text == "null":
            return None
        try:
            return _unsigned_zero(_bigDecimal(text))
        except ConversionError:
            raise _weird_string(
                p, "java.math.BigDecimal", text, "not a valid representation", chain
            ) from None

    # -- containers

    def object(self, token: str) -> Any:
        if token == "START_OBJECT":
            result = LinkedHashMap()
            self.walk_object(lambda name, inner: result.__setitem__(name, self.untyped_value(inner)))
            return result
        if token == "START_ARRAY":
            result = []
            self.walk_array(lambda inner: result.append(self.untyped_value(inner)))
            return result
        if token == "VALUE_STRING":
            return self.p.token_raw
        if token in ("VALUE_NUMBER_INT", "VALUE_NUMBER_FLOAT"):
            return self.p.token_value
        if token in ("VALUE_TRUE", "VALUE_FALSE"):
            return self.p.token_value
        return None  # VALUE_NULL

    def untyped_value(self, token: str) -> Any:
        return self.object(token)

    def map(self, jtype: tuple, token: str, chain: list[str]) -> Any:
        """java.util.Map, and fastjson2's JSONObject: a Map whose single-int constructor takes a String."""
        if jtype[0] == "jsonobject":
            if token == "VALUE_STRING":
                return self.jsonobject_from_string(chain)
            return self.map_entries(
                jtype[1],
                token,
                chain,
                "com.alibaba.fastjson2.JSONObject",
                "java.util.HashMap",
                hash_order=False,
            )
        raw = _MAP_FALLBACK.get(jtype[2] if len(jtype) > 2 else "java.util.Map", "java.util.LinkedHashMap")
        name = f"{raw}<java.lang.String,{canonical(jtype[1])}>"
        if token == "VALUE_STRING":
            if _is_blank(self.p.token_raw):
                raise _empty(self.p, f"element of `{name}`", chain)
            raise _construct(self.p, raw, token, self.p.token_raw, chain)
        # a LinkedHashMap keeps the text's order; a HashMap iterates by hash
        return self.map_entries(jtype[1], token, chain, name, raw, hash_order=raw == "java.util.HashMap")

    def jsonobject_from_string(self, chain: list[str]) -> Any:
        p = self.p
        if _is_blank(p.token_raw):
            raise _empty(p, "element of `com.alibaba.fastjson2.JSONObject`", chain)
        text = _trim(p.token_raw)
        value = _java_integer(text)
        if value is not None and -(2**31) <= value < 2**31:
            if value < 0:  # new JSONObject(int): a negative capacity is refused by the HashMap
                raise _fail(
                    _VALUE_INSTANTIATION,
                    f"Cannot construct instance of `com.alibaba.fastjson2.JSONObject`, problem: Illegal initial capacity: {value}",
                    p.token_line,
                    p.token_column,
                    chain,
                )
            return LinkedHashMap()  # an empty map
        if value is not None and -(2**63) <= value < 2**63:
            reason = f"Overflow: numeric value ({text}) out of range of int (-2147483648 -2147483647)"
        else:
            reason = "not a valid `int` value"
        raise _weird_string(p, "int", text, reason, chain)

    def map_entries(
        self, value_type: tuple, token: str, chain: list[str], name: str, raw: str, hash_order: bool
    ) -> Any:
        if token != "START_OBJECT":
            raise _mismatch(self.p, name, token, chain)
        result: dict = LinkedHashMap()

        def set_entry(key: str, inner: str) -> None:
            try:
                result[key] = None if inner == "VALUE_NULL" else self.read(value_type, inner)
            except _Fail as fail:
                if fail.core and not fail.chain:
                    raise  # a bare parse error passes; a failure that already carries a path is wrapped
                raise _wrap(fail, f'{raw}["{key}"]') from None

        self.walk_object(set_entry)
        if hash_order:
            return {key: result[key] for key in java_hash_order(list(result))}
        return result

    def container(self, jtype: tuple, token: str, chain: list[str]) -> Any:
        """List -> ArrayList, Set -> HashSet, X[] -> an array."""
        kind, value_type = jtype[0], jtype[1]
        p = self.p
        raw = {"list": "java.util.ArrayList", "set": "java.util.HashSet"}.get(kind)
        name = f"{raw}<{canonical(value_type)}>" if raw else canonical(jtype)
        if token != "START_ARRAY":
            if kind == "array":
                if token == "VALUE_STRING":
                    if _is_blank(p.token_raw):
                        what = name if value_type == ("scalar", "str") else _class_name(jtype)
                        raise _empty(p, f"element of `{what}`", chain)
                    raise _typedef(
                        p, name, token, p.token_raw, chain, _component_text(_class_name(value_type))
                    )
                raise _mismatch(p, _class_name(jtype), token, chain)
            if token == "VALUE_STRING" and _is_blank(p.token_raw):
                raise _empty(p, f"element of `{name}`", chain)
            if token == "VALUE_STRING" and value_type == ("scalar", "str"):
                raise _construct(p, raw, token, p.token_raw, chain)  # a collection of Strings
            raise _mismatch(p, name, token, chain)
        # ObjectArrayDeserializer and StringCollectionDeserializer wrap everything inside their
        # loop; CollectionDeserializer only what the element's deserializer raises
        tight = kind == "array" or value_type == ("scalar", "str")
        result = HashSet() if kind == "set" else []

        def place() -> str:
            return f"java.lang.Object[][{len(result)}]" if kind == "array" else f"{raw}[{len(result)}]"

        def add(inner: str) -> None:
            try:
                if inner == "VALUE_NULL":
                    item = None
                elif inner == "START_OBJECT" and value_type == ("scalar", "str"):
                    # an Object element is reported against the container itself
                    raise _mismatch(
                        p, _class_name(jtype) if kind == "array" else f"{raw}<java.lang.Object>", inner, chain
                    )
                else:
                    item = self.read(value_type, inner)
            except _Fail as fail:
                raise _wrap(fail, place()) from None
            if kind == "set":
                result.add(item)
            else:
                result.append(item)

        try:
            self.walk_array(add)
        except _Fail as fail:
            if tight and not fail.chain:  # the loop's own token fetch
                raise _wrap(fail, place()) from None
            raise
        return result

    def enum(self, cls: type, token: str, chain: list[str]) -> Any:
        name = cls.__java_name__
        constants = [value for value in vars(cls).values() if isinstance(value, cls)]
        if token == "VALUE_STRING":
            if _is_blank(self.p.token_raw):  # all blank texts read as the empty one
                raise _empty(self.p, f"`{name}` value", chain)
            text = _trim(self.p.token_raw)  # the name, and the message, carry the trimmed text
            for constant in constants:
                if str(constant) == text:
                    return constant
            if text.isascii() and text.isdigit() and int(text) < len(constants):
                return constants[int(text)]  # plain digits name the constant by ordinal
            listed = ", ".join(str(constant) for constant in constants)
            raise _weird_string(
                self.p, name, text, f"not one of the values accepted for Enum class: [{listed}]", chain
            )
        if token == "VALUE_NUMBER_INT":
            if not -(2**31) <= self.p.token_value < 2**31:  # read as an int first
                raise _number_coercion_fail(self.p, self.p.token_raw, 32, chain)
            if 0 <= self.p.token_value < len(constants):
                return constants[self.p.token_value]
            raise _fail(
                _INVALID_FORMAT,
                f"Cannot deserialize value of type `{name}` from number {self.p.token_raw}: "
                f"index value outside legal index range [0..{len(constants) - 1}]",
                self.p.token_line,
                self.p.token_column,
                chain,
            )
        raise _mismatch(self.p, name, token, chain)

    def bytes(self, token: str, chain: list[str]) -> Any:
        if token == "VALUE_STRING":
            try:
                return _decode_base64(self.p.token_raw)
            except _Base64Error as error:
                detail, rest = error.args
                raise _weird_string(
                    self.p,
                    "byte[]",
                    rest,
                    f"Failed to decode VALUE_STRING as base64 (MIME-NO-LINEFEEDS): {detail}",
                    chain,
                ) from None
        if token == "VALUE_NULL":
            return None
        raise _mismatch(self.p, "[B", token, chain)

    # -- shared walking

    def walk_object(self, set_entry) -> None:
        """Entries until '}', with the entry loop's own EOF error."""
        while True:
            name = self.p.field_name()
            if name is None:
                return
            token = self.p.field_value()
            set_entry(name, token)
            if self.p.after_object_value() == "}":
                return

    def walk_array(self, add) -> None:
        while True:
            token = self.p.array_value()
            if token == "END_ARRAY":
                return
            add(token)
            if self.p.after_array_value() == "]":
                return


class _Base64Error(Exception):
    """(detail message, text from the offending position on)."""


_B64 = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"


def _decode_base64(text: str) -> bytes:
    """Base64Variant MIME-NO-LINEFEEDS: whitespace skipped, padding required, exact messages."""
    out = bytearray()
    unit = 0
    bits = 0
    for position, ch in enumerate(text):
        if ch == "=":
            if unit < 2:
                rest = text[position + 1 :]
                raise _Base64Error(
                    f"Unexpected padding character ('=') as character #{unit + 1} of 4-char base64 unit: "
                    "padding only legal as 3rd or 4th character",
                    rest,
                )
            if unit == 2:
                if position + 1 >= len(text) or text[position + 1] != "=":
                    rest = text[position + 1 :]
                    raise _Base64Error(
                        "Unexpected end of base64-encoded String: base64 variant 'MIME-NO-LINEFEEDS' "
                        "expects padding (one or more '=' characters) at the end. This Base64Variant "
                        "might have been incorrectly configured",
                        rest,
                    )
                out.append((bits >> 4) & 0xFF)
                return bytes(out)
            out.append((bits >> 2) & 0xFF)
            out.append(((bits & 0x3) << 6) & 0xFF)
            return bytes(out)
        index = _B64.find(ch)
        if index < 0:
            if ch <= " ":
                continue  # MIME-NO-LINEFEEDS still skips sub-space characters
            raise _Base64Error(
                f"Illegal character '{ch}' (code 0x{ord(ch):02x}) in base64 content", text[position + 1 :]
            )
        bits = (bits << 6) | index
        unit += 1
        if unit == 4:
            out.extend([(bits >> 16) & 0xFF, (bits >> 8) & 0xFF, bits & 0xFF])
            unit, bits = 0, 0
    if unit == 3:
        out.append((bits >> 4) & 0xFF)
        raise _Base64Error(
            "Unexpected end of base64-encoded String: base64 variant 'MIME-NO-LINEFEEDS' expects padding "
            "(one or more '=' characters) at the end. This Base64Variant might have been incorrectly configured",
            "",
        )
    if unit == 2:
        out.append((bits >> 4) & 0xFF)
    elif unit == 1:
        raise _Base64Error(
            "Unexpected end of base64-encoded String: base64 variant 'MIME-NO-LINEFEEDS' expects padding "
            "(one or more '=' characters) at the end. This Base64Variant might have been incorrectly configured",
            "",
        )
    return bytes(out)


def _null_value(java_type: str) -> Any:
    """null into a bean field: None for wrappers and objects, the Java default for primitives."""
    if java_type in ("int", "long", "Integer", "Long"):
        return 0 if java_type in ("int", "long") else None
    if java_type == "boolean":
        return False
    if java_type in ("double", "float"):
        return 0.0
    return None


_CLASS = {
    "str": "java.lang.String",
    "Integer": "java.lang.Integer",
    "int": "int",
    "Long": "java.lang.Long",
    "long": "long",
    "Boolean": "java.lang.Boolean",
    "boolean": "boolean",
    "Double": "java.lang.Double",
    "double": "double",
    "Float": "java.lang.Float",
    "float": "float",
    "Short": "java.lang.Short",
    "BigDecimal": "java.math.BigDecimal",
    "Date": "java.util.Date",
    "LocalDateTime": "java.time.LocalDateTime",
}
_DESCRIPTORS = {
    "int": "I",
    "long": "J",
    "boolean": "Z",
    "double": "D",
    "float": "F",
    "short": "S",
    "byte": "B",
    "char": "C",
}


def _class_name(jtype: tuple) -> str:
    """Class.getName(): what an array type is called in a mismatch message, ``[Ljava.lang.Long;``."""
    kind = jtype[0]
    if kind == "map":
        return jtype[2] if len(jtype) > 2 else "java.util.Map"
    if kind == "array":
        component = _class_name(jtype[1])
        return "[" + (
            component if component.startswith("[") else _DESCRIPTORS.get(component) or f"L{component};"
        )
    if kind == "scalar":
        return _CLASS[jtype[1]]
    if kind in ("bean", "enum"):
        return jtype[1].__java_name__
    return "java.lang.Object"


def _component_text(component: str) -> str:
    return f"[simple type, class {component}]"


# ---------------------------------------------------------------- the entry point


def read_value(text: str, target: Any) -> Any:
    """Deserialize a JSON body the way Spring MVC's Jackson converter does; failures raise
    JsonBodyError with HttpMessageNotReadableException's exact message."""
    jtype = _resolve(target)
    parser = _Parser(text)
    try:
        token = parser.next()
        if token is None:
            raise _fail(_MISMATCHED, "No content to map due to end-of-input", 1, 0, [])
        if token == "VALUE_NULL":
            return (
                _null_value(jtype[1])
                if jtype[0] == "scalar" and jtype[1] in ("int", "long", "boolean", "double", "float")
                else None
            )
        return _Reader(parser).read(jtype, token)
    except _Fail as fail:
        _raise(fail)
