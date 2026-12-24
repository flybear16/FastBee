"""org.springframework.data.redis.core.StringRedisTemplate: the template Spring Boot configures
next to RedisConfig's RedisTemplate<Object, Object>, which the cache monitor injects.  Its keys and
values are the strings the server holds, and a callback reaches the connection's own commands.

Also what RedisConnection.info() does with its reply: LettuceServerCommands hands it to
LettuceConverters.stringToProps(), which is Converters.toProperties(), the whole text through
java.util.Properties.load.  So the answer is a Hashtable and iterates in the table's own order
(fastbee.web.jackson.Properties), and a reply Properties cannot decode is a RedisSystemException."""

from __future__ import annotations

import redis

from fastbee.web.errors import JavaError
from fastbee.web.jackson import Properties

_WHITE_SPACE = " \t\f"  # the separators Properties.load skips
_KEY_END = " \t\f=:"  # what ends a key when it is not escaped
_HEX = frozenset("0123456789abcdefABCDEF")
_ESCAPES = {"t": "\t", "r": "\r", "n": "\n", "f": "\f"}


def _logical_lines(text: str) -> list[str]:
    """Properties.LineReader.readLine() over the whole text: comments and blank lines dropped, the
    leading whitespace of every natural line skipped, a trailing backslash joining the next line."""
    lines: list[str] = []
    buf: list[str] = []
    skip_white_space, is_comment, is_new_line, appended_line_begin, preceding_backslash, skip_lf = (
        True,
        False,
        True,
        False,
        False,
        False,
    )
    index, length = 0, len(text)

    def end_of_input() -> None:
        if buf and not is_comment:  # readLine answers -1 for nothing collected, or for a comment
            if preceding_backslash:
                buf.pop()
            lines.append("".join(buf))

    while True:
        if index >= length:
            end_of_input()
            return lines
        char = text[index]
        index += 1
        if skip_lf:
            skip_lf = False
            if char == "\n":
                continue
        if skip_white_space:
            if char in _WHITE_SPACE:
                continue
            if not appended_line_begin and char in "\r\n":
                continue
            skip_white_space, appended_line_begin = False, False
        if is_new_line:
            is_new_line = False
            if char in "#!":
                is_comment = True
                continue
        if char not in "\r\n":
            buf.append(char)
            preceding_backslash = not preceding_backslash if char == "\\" else False
        elif is_comment or not buf:  # EOL on a comment or a blank line: the next line starts over
            buf = []
            is_comment, is_new_line, skip_white_space = False, True, True
        elif index >= length:  # EOL at the end of the input
            end_of_input()
            return lines
        elif preceding_backslash:  # the backslash goes, and the leading whitespace of the following line
            buf.pop()
            skip_white_space, appended_line_begin, preceding_backslash = True, True, False
            skip_lf = char == "\r"
        else:
            lines.append("".join(buf))
            buf = []
            skip_white_space, is_comment, is_new_line, appended_line_begin, preceding_backslash, skip_lf = (
                True,
                False,
                True,
                False,
                False,
                False,
            )


def _load_convert(text: str) -> str:
    """Properties.loadConvert: the escapes of a key or a value.  A malformed \\uxxxx, or a lone
    backslash at the end, is what Properties.load dies of; the reply is lost with it."""
    out: list[str] = []
    index, length = 0, len(text)
    while index < length:
        char = text[index]
        index += 1
        if char != "\\":
            out.append(char)
        elif index >= length:
            raise _unconvertable(
                f"String index out of range: {index}", "java.lang.StringIndexOutOfBoundsException"
            )
        elif text[index] != "u":
            out.append(_ESCAPES.get(text[index], text[index]))
            index += 1
        else:
            digits = text[index + 1 : index + 5]
            if len(digits) < 4 or not _HEX.issuperset(digits):
                raise _unconvertable("Malformed \\uxxxx encoding.")
            out.append(chr(int(digits, 16)))
            index += 5
    return "".join(out)


def _unconvertable(message: str, cause: str = "java.lang.IllegalArgumentException") -> JavaError:
    """The RedisSystemException Converters.toProperties wraps a failing load in."""
    return JavaError(
        f"Cannot read Redis info; nested exception is {cause}: {message}",
        "org.springframework.data.redis.RedisSystemException",
    )


def string_to_props(source: str | None) -> Properties:
    """Converters.toProperties(): the reply through Properties.load, in the order its puts give."""
    props = Properties()
    for line in _logical_lines(source or ""):
        key_length, value_start, has_sep, preceding_backslash = 0, len(line), False, False
        while key_length < len(line):  # the key ends at the first unescaped separator
            char = line[key_length]
            if char in _KEY_END and not preceding_backslash:
                value_start, has_sep = key_length + 1, char in "=:"
                break
            preceding_backslash = not preceding_backslash if char == "\\" else False
            key_length += 1
        while value_start < len(line):  # white space after the key, then the one separator, then more
            char = line[value_start]
            if char not in _WHITE_SPACE and (has_sep or char not in "=:"):
                break
            has_sep = has_sep or char in "=:"
            value_start += 1
        key = _load_convert(line[:key_length])
        props[key] = _load_convert(line[value_start:])  # put() comes after both conversions
    return props


def _utf8(raw: bytes | None) -> str | None:
    return None if raw is None else raw.decode("utf-8", "replace")  # StringRedisSerializer's charset


class _ValueOperations:
    def __init__(self, template: StringRedisTemplate) -> None:
        self._template = template

    def get(self, key: str) -> str | None:
        return _utf8(self._template.redisTemplate.get(key.encode()))

    def set(self, key: str, value: str, timeout_seconds: int | None = None) -> None:
        """ValueOperations.set: with a timeout, SET EX of the Duration's seconds."""
        if timeout_seconds is None:
            self._template.redisTemplate.set(key.encode(), value.encode())
        else:
            self._template.redisTemplate.set(key.encode(), value.encode(), ex=timeout_seconds)

    def setIfAbsent(self, key: str, value: str, timeout_seconds: int | None = None) -> bool | None:  # noqa: N802
        """ValueOperations.setIfAbsent: SET NX, null when the key was there already."""
        reply = self._template.redisTemplate.set(key.encode(), value.encode(), nx=True, ex=timeout_seconds)
        return True if reply else None


class StringRedisTemplate:
    def __init__(self, client: redis.Redis) -> None:
        self.redisTemplate = client

    def keys(self, pattern: str) -> list[str]:
        return [key.decode("utf-8", "replace") for key in self.redisTemplate.keys(pattern.encode())]

    def delete(self, keys) -> int:
        """DEL over one key or a collection of them; an empty collection sends nothing, as
        DefaultValueOperations.delete answers 0."""
        names = list(keys) if isinstance(keys, (list, tuple, set, frozenset)) else [keys]
        if not names:
            return 0
        return int(self.redisTemplate.delete(*[name.encode() for name in names]))

    def opsForValue(self) -> _ValueOperations:  # noqa: N802
        return _ValueOperations(self)

    def info(self, section: str | None = None) -> Properties:
        """RedisConnection.info(): the reply of INFO, or of INFO <section>, as Properties."""
        arguments = ["INFO"] if section is None else ["INFO", section]
        return string_to_props(_utf8(self.execute(*arguments)))

    def dbSize(self) -> int:  # noqa: N802
        return int(self.execute("DBSIZE"))

    def execute(self, *command: str):
        """RedisTemplate.execute(RedisCallback): the connection's own command and its raw reply."""
        connection = self.redisTemplate.connection_pool.get_connection()
        try:
            connection.send_command(*command)
            return connection.read_response()
        finally:
            self.redisTemplate.connection_pool.release(connection)
