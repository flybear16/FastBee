"""The part of Velocity 2.3 that the generator's templates use, in its default ``lines`` space
gobbling mode.

The Java generator renders its templates with Apache Velocity; the ``vue``, ``js``, ``sql`` and
``xml`` ones are copied here unchanged, so they need an engine that reproduces what Velocity does
with them, newline for newline.  This is a recursive-descent reader over the grammar of Velocity
2.3's ``Parser.jjt``: text and references, ``#set``, ``#if``/``#elseif``/``#else``/``#end``,
``#foreach``/``#break``, ``##`` and ``#* *#`` comments, ``#[[ ... ]]#`` raw blocks, and the
expressions in between.  ``tests/oracle/VelocityOracle.java`` renders the same probes with the
real engine, and ``tests/test_velocity.py`` keeps the two in step.

What a reference renders to follows Velocity too: a value through ``toString``, a null through
its own source text (``$!`` prefixes print nothing).  Strings answer the Java ``String`` methods
the templates call (``substring``, ``indexOf``, ``toUpperCase``, ...), lists and maps the
collection ones, and the port's beans their properties.

    >>> merge("Hello $name!", {"name": "World"})
    'Hello World!'
"""

from __future__ import annotations

import math
import re
from typing import Any

__all__ = ["VelocityError", "Template", "merge"]


class VelocityError(Exception):
    """What Velocity reports as a ParseErrorException or MethodInvocationException: the template
    cannot be rendered."""


class _Break(Exception):
    """#break, unwinding to the innermost #foreach."""


class _Stop(Exception):
    """#stop: the rendering ends here."""


_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_NUMBER = re.compile(r"-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_SPECIAL = "$#\\\r\n"
_WS = " \t"
_DIRECTIVES = frozenset({"if", "elseif", "else", "end", "foreach", "set", "break", "stop"})
_REF_START = re.compile(r"\$!?{?" + _IDENT.pattern)


# ---------------------------------------------------------------- values as Java sees them


def _is_null(value: Any) -> bool:
    return value is None


def _number(value: Any) -> int | float | None:
    """DuckType.asNumber: a Number as itself, a CharSequence when it parses."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        try:
            return int(value.strip())
        except ValueError:
            try:
                return float(value.strip())
            except ValueError:
                return None
    return None


def _java_str(value: Any) -> str | None:
    """toString() of a value Velocity is about to write."""
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (list, tuple, set, frozenset)):
        return "[" + ", ".join(_java_str(item) or "null" for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{_java_str(k)}={_java_str(v)}" for k, v in value.items()) + "}"
    return str(value)


def _truth(value: Any) -> bool:
    """DuckType.asBoolean(value, checkEmpty = true), the default of ``directive.if.empty_check``:
    null, Boolean.FALSE, an empty string, collection or map, and the number 0 are false."""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, (str, list, tuple, set, frozenset, dict)):
        return len(value) > 0
    return True


def _same_class(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return isinstance(left, bool) and isinstance(right, bool)
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return True
    return type(left) is type(right)


def _equals(left: Any, right: Any) -> bool:
    """ASTEQNode: nulls only equal nulls, numbers compare as numbers, other values through
    equals() when their classes are related and as strings otherwise."""
    if left is None or right is None:
        return left is None and right is None
    left_number, right_number = _number(left), _number(right)
    if left_number is not None and right_number is not None:
        return left_number == right_number
    if _same_class(left, right):
        return bool(left == right)
    return _java_str(left) == _java_str(right)


def _compare(left: Any, right: Any) -> int | None:
    if left is None or right is None:
        return None
    left_number, right_number = _number(left), _number(right)
    if left_number is not None and right_number is not None:
        return (left_number > right_number) - (left_number < right_number)
    if isinstance(left, str) and isinstance(right, str):
        return (left > right) - (left < right)
    return None


def _add(left: Any, left_literal: str, right: Any, right_literal: str) -> Any:
    """ASTAddNode: a String on either side concatenates (a null side stands in as its source
    text); otherwise numbers add, and anything else is null."""
    left_string = left if isinstance(left, str) else None
    right_string = right if isinstance(right, str) else None
    if left_string is not None or right_string is not None:
        if left_string is None:
            left_string = _java_str(left) if left is not None else left_literal
        if right_string is None:
            right_string = _java_str(right) if right is not None else right_literal
        return left_string + right_string
    left_number, right_number = _number(left), _number(right)
    if left_number is None or right_number is None:
        return None
    return left_number + right_number


def _arith(op: str, left: Any, right: Any) -> Any:
    left_number, right_number = _number(left), _number(right)
    if left_number is None or right_number is None:
        return None
    if op == "-":
        return left_number - right_number
    if op == "*":
        return left_number * right_number
    if isinstance(left_number, bool) or isinstance(right_number, bool):
        return None
    if right_number == 0:
        raise VelocityError("/ by zero")
    if isinstance(left_number, int) and isinstance(right_number, int):
        if op == "/":
            quotient = abs(left_number) // abs(right_number)
            return quotient if (left_number < 0) == (right_number < 0) else -quotient
        remainder = abs(left_number) % abs(right_number)  # Java's % keeps the dividend's sign
        return remainder if left_number >= 0 else -remainder
    if op == "/":
        return left_number / right_number
    return math.fmod(left_number, right_number)


def _java_trim(text: str) -> str:
    start, end = 0, len(text)
    while start < end and text[start] <= " ":
        start += 1
    while end > start and text[end - 1] <= " ":
        end -= 1
    return text[start:end]


def _need(*args: Any) -> None:
    if any(arg is None for arg in args):
        raise VelocityError("a null argument where the method needs a value")


def _int(value: Any) -> int:
    _need(value)
    return int(value)  # type: ignore[arg-type]


def _str(value: Any) -> str:
    return value if isinstance(value, str) else str(value)


def _substring(text: str, *args: Any) -> str:
    _need(*args)
    begin = int(args[0])
    end = int(args[1]) if len(args) > 1 else len(text)
    if begin < 0 or end > len(text) or begin > end:
        raise VelocityError(f"String index out of range: substring({begin}, {end}) on length {len(text)}")
    return text[begin:end]


def _split(text: str, pattern: str) -> list[str]:
    # String.split() drops trailing empty strings
    parts = re.split(pattern, text)
    while parts and parts[-1] == "":
        parts.pop()
    return parts


def _replace_all(text: str, pattern: str, replacement: str, count: int = 0) -> str:
    # a Java replacement refers to groups as $1, a Python one as \1
    backrefs = re.sub(r"\$(\d+)", r"\\\1", _str(replacement).replace("\\", "\\\\"))
    return re.sub(
        pattern,
        lambda match: re.sub(r"\\(\d)", lambda g: match.group(int(g.group(1))) or "", backrefs),
        text,
        count=count,
    )


def _char_at(text: str, index: Any) -> str:
    index = _int(index)
    if not 0 <= index < len(text):
        raise VelocityError(f"index {index} out of range for length {len(text)}")
    return text[index]


def _java_hash(text: str) -> int:
    code = 0
    for char in text:
        code = (31 * code + ord(char)) & 0xFFFFFFFF
    return code - 0x100000000 if code >= 0x80000000 else code


_STRING_METHODS: dict[str, Any] = {
    "length": len,
    "isEmpty": lambda s: len(s) == 0,
    "isBlank": lambda s: _java_trim(s) == "",
    "charAt": _char_at,
    "substring": _substring,
    "indexOf": lambda s, sub, *rest: s.find(_need(sub) or _str(sub), _int(rest[0]) if rest else 0),
    "lastIndexOf": lambda s, sub: s.rfind(_str(sub)),
    "toUpperCase": str.upper,
    "toLowerCase": str.lower,
    "trim": _java_trim,
    "strip": _java_trim,
    "startsWith": lambda s, prefix, *rest: s.startswith(_str(prefix), _int(rest[0]) if rest else 0),
    "endsWith": lambda s, suffix: s.endswith(_str(suffix)),
    "contains": lambda s, sub: _str(sub) in s,
    "replace": lambda s, old, new: s.replace(_str(old), _str(new)),
    "replaceAll": _replace_all,
    "replaceFirst": lambda s, pattern, replacement: _replace_all(s, pattern, replacement, count=1),
    "split": _split,
    "matches": lambda s, pattern: re.fullmatch(pattern, s) is not None,
    "equals": lambda s, other: isinstance(other, str) and s == other,
    "equalsIgnoreCase": lambda s, other: isinstance(other, str) and s.lower() == other.lower(),
    "concat": lambda s, tail: s + _str(tail),
    "toString": lambda s: s,
    "compareTo": lambda s, other: (s > other) - (s < other),
    "hashCode": _java_hash,
    "intern": lambda s: s,
    "repeat": lambda s, n: s * _int(n),
}


def _list_get(items: Any, index: Any) -> Any:
    index = _int(index)
    if not 0 <= index < len(items):
        raise VelocityError(f"Index {index} out of bounds for length {len(items)}")
    return items[index]


_COLLECTION_METHODS: dict[str, Any] = {
    "size": len,
    "isEmpty": lambda c: len(c) == 0,
    "contains": lambda c, item: item in c,
    "get": _list_get,
    "indexOf": lambda c, item: list(c).index(item) if item in c else -1,
    "toArray": lambda c: list(c),
    "iterator": lambda c: list(c),
    "keySet": lambda c: list(c.keys()) if isinstance(c, dict) else list(c),
    "values": lambda c: list(c.values()) if isinstance(c, dict) else list(c),
    "containsKey": lambda c, key: key in c,
}


# ---------------------------------------------------------------- parse tree


class Text:
    __slots__ = ("text",)

    def __init__(self, text: str) -> None:
        self.text = text


class Ref:
    """``$name``, with the property, method and index steps chained onto it.  ``escaped`` is the
    ``\\$name`` form."""

    __slots__ = ("name", "steps", "quiet", "image", "escaped")

    def __init__(self, name: str, quiet: bool) -> None:
        self.name = name
        self.steps: list[tuple] = []
        self.quiet = quiet
        self.image = ""
        self.escaped = False

    def literal(self) -> str:
        out = "$" + self.name
        for step in self.steps:
            if step[0] == "index":
                out += "[...]"
            else:
                out += "." + step[1] + ("(...)" if step[0] == "call" else "")
        return out


class Lit:
    __slots__ = ("value", "text")

    def __init__(self, value: Any, text: str) -> None:
        self.value = value
        self.text = text

    def literal(self) -> str:
        return self.text


class Un:
    __slots__ = ("op", "operand")

    def __init__(self, op: str, operand: Any) -> None:
        self.op = op
        self.operand = operand

    def literal(self) -> str:
        return self.operand.literal()


class Bin:
    __slots__ = ("op", "left", "right")

    def __init__(self, op: str, left: Any, right: Any) -> None:
        self.op = op
        self.left = left
        self.right = right

    def literal(self) -> str:
        return self.left.literal() + self.right.literal()


class Seq:
    """``[a, b, c]``."""

    __slots__ = ("items",)

    def __init__(self, items: list) -> None:
        self.items = items

    def literal(self) -> str:
        return "[" + ", ".join(item.literal() for item in self.items) + "]"


class If:
    __slots__ = ("branches",)  # [(condition, body)], the condition being None for #else

    def __init__(self, branches: list) -> None:
        self.branches = branches


class Foreach:
    __slots__ = ("var", "iterable", "body", "else_body")

    def __init__(self, var: str, iterable: Any, body: list, else_body: list | None) -> None:
        self.var = var
        self.iterable = iterable
        self.body = body
        self.else_body = else_body


class Set:
    __slots__ = ("name", "expr")

    def __init__(self, name: str, expr: Any) -> None:
        self.name = name
        self.expr = expr


class Break:
    __slots__ = ()


class Stop:
    __slots__ = ()


# ---------------------------------------------------------------- reader


class _Reader:
    """The template as text, read statement by statement the way ``Parser.jjt`` does.  ``i`` is
    where the next token starts.  Every statement returns whether it ended a line, which is what
    decides whether the newline after the next directive is gobbled."""

    def __init__(self, source: str) -> None:
        self.s = source
        self.n = len(source)
        self.i = 0

    def error(self, message: str) -> VelocityError:
        line = self.s.count("\n", 0, self.i) + 1
        column = self.i - self.s.rfind("\n", 0, self.i)
        return VelocityError(f"{message} at line {line}, column {column}")

    def ws(self) -> None:
        """Skip spaces and tabs."""
        while self.i < self.n and self.s[self.i] in _WS:
            self.i += 1

    def after_ws(self, j: int) -> int:
        while j < self.n and self.s[j] in _WS:
            j += 1
        return j

    def skip_blank(self) -> None:
        while self.i < self.n and self.s[self.i] in " \t\r\n":
            self.i += 1

    def newline(self) -> bool:
        """Consume a newline at ``i``, if there is one."""
        if self.i < self.n and self.s[self.i] in "\r\n":
            self.i += 2 if self.s[self.i : self.i + 2] == "\r\n" else 1
            return True
        return False

    def eat_line_end(self) -> bool:
        """``[WHITESPACE] NEWLINE``: whether it was there (and is now eaten)."""
        j = self.after_ws(self.i)
        if j < self.n and self.s[j] in "\r\n":
            self.i = j
            self.newline()
            return True
        return False

    # -- the statement level

    def parse(self) -> list:
        out: list = []
        after_newline = True
        while self.i < self.n:
            after_newline = self.statement(after_newline, out)
        return out

    def peek(self, j: int | None = None) -> str:
        """The kind of the token at ``j``: if, elseif, else, end, foreach, set, break, stop, word,
        comment, raw, escape, ref, ws, newline, suffix, text, inline."""
        j = self.i if j is None else j
        s, n = self.s, self.n
        c = s[j]
        if c in "\r\n":
            return "newline"
        if c in _WS:
            k = self.after_ws(j)
            if k >= n or s[k] in "\r\n":
                return "suffix"
            return "ws" if s[k] in "$#\\" else "text"
        if c == "#":
            return self._peek_hash(j)
        if c == "$":
            return "ref" if _REF_START.match(s, j) else "inline"
        if c == "\\":
            return "escape"
        k = j
        while k < n and s[k] not in _SPECIAL:
            k += 1
        return "text" if k < n and s[k] in "\r\n" else "inline"

    def _peek_hash(self, j: int) -> str:
        s, n = self.s, self.n
        if j + 1 >= n:
            return "inline"
        c = s[j + 1]
        if c in "#*":
            return "comment"
        if c == "[" and s[j + 2 : j + 3] == "[":
            return "raw"
        if c == "{":
            match = _IDENT.match(s, j + 2)
            if match and s[match.end() : match.end() + 1] == "}":
                return match.group(0) if match.group(0) in _DIRECTIVES else "word"
            return "inline"
        match = _IDENT.match(s, j + 1)
        if not match:
            return "inline"
        word = match.group(0)
        if word == "set":
            return "set" if s[self.after_ws(match.end()) : self.after_ws(match.end()) + 1] == "(" else "word"
        return word if word in _DIRECTIVES else "word"

    def statement(self, after_newline: bool, out: list) -> bool:
        kind = self.peek()
        if after_newline and kind == "ws" and self.peek(self.after_ws(self.i)) in _DIRECTIVES:
            self.ws()  # the indentation before a directive that starts a line is dropped
            kind = self.peek()
        if kind in _DIRECTIVES:
            if kind == "if":
                return self.if_statement(after_newline, out)
            if kind == "set":
                return self.set_directive(after_newline, out)
            return self.directive(after_newline, kind, out)
        if kind == "word":
            return self.word(out)
        if kind == "ref":
            start = self.i
            node = self.reference()
            if node is not None:
                out.append(node)
                return False
            self.i = start + 1
            out.append(Text("$"))
            return False
        if kind == "comment":
            return self.comment()
        if kind == "raw":
            end = self.s.find("]]#", self.i + 3)
            if end < 0:
                raise self.error("unterminated #[[ block")
            out.append(Text(self.s[self.i + 3 : end]))
            self.i = end + 3
            return False
        if kind == "escape":
            return self.escape(out)
        start = self.i
        if kind == "newline":
            self.newline()
            out.append(Text(self.s[start : self.i]))
            return True
        if kind == "suffix":
            self.ws()
            self.newline()
            out.append(Text(self.s[start : self.i]))
            return True
        if kind == "ws":
            self.ws()
            out.append(Text(self.s[start : self.i]))
            return False
        if kind == "inline":
            self.i += 1
            out.append(Text(self.s[start : self.i]))
            return False
        # text: to the end of the line, and on over the following lines that hold nothing special
        while self.i < self.n and self.s[self.i] not in _SPECIAL:
            self.i += 1
        ended_line = self.newline()
        while ended_line:
            k = self.i
            while k < self.n and self.s[k] not in _SPECIAL:
                k += 1
            if k >= self.n or self.s[k] not in "\r\n":
                break
            self.i = k
            self.newline()
        out.append(Text(self.s[start : self.i]))
        return ended_line

    def word(self, out: list) -> bool:
        """An unknown ``#name``: text, keeping the indentation before it and the newline after."""
        start = self.i
        self.ws()
        match = _IDENT.match(self.s, self.i + 1)
        if match is None:  # the dispatcher only routes here for '#' + identifier
            raise RuntimeError("velocity parser: expected an identifier after '#'")
        self.i = match.end()
        out.append(Text(self.s[start : self.i]))
        return False

    def comment(self) -> bool:
        if self.s[self.i + 1] == "#":
            end = self.s.find("\n", self.i)
            if end < 0:
                self.i = self.n
            else:
                self.i = end + 1
            self.newline()
            return True
        end = self.s.find("*#", self.i + 2)
        if end < 0:
            raise self.error("unterminated #* comment")
        self.i = end + 2
        return False

    def escape(self, out: list) -> bool:
        s = self.s
        count = 0
        while s.startswith("\\\\", self.i):
            count += 1
            self.i += 2
        if count:
            # each pair stands for one backslash before a directive, for two otherwise
            following = _IDENT.match(s, self.i + 1) if s[self.i : self.i + 1] == "#" else None
            control = following is not None and following.group(0) in _DIRECTIVES
            out.append(Text("\\" * (count if control else count * 2)))
            return False
        self.i += 1  # a lone backslash
        if s.startswith("#", self.i) and _IDENT.match(s, self.i + 1):
            match = _IDENT.match(s, self.i + 1)
            if match is None:  # guarded by the startswith("#") check above
                raise RuntimeError("velocity parser: expected an identifier after '#'")
            out.append(Text(s[self.i : match.end()]))  # \#if is the text "#if"
            self.i = match.end()
            return False
        if s.startswith("$", self.i):
            start = self.i
            node = self.reference()
            if node is not None:
                node.escaped = True
                node.image = s[start : self.i]
                out.append(node)
                return False
            self.i = start
        out.append(Text("\\"))
        return False

    # -- directives

    def _head(self, name: str) -> None:
        """Skip ``#name``, the blanks and the opening parenthesis."""
        self.i += 1 + len(name)
        self.skip_blank()
        if self.s[self.i : self.i + 1] != "(":
            raise self.error(f"#{name} without a parenthesis")
        self.i += 1
        self.skip_blank()

    def if_statement(self, newline_at_start: bool, out: list) -> bool:
        branches: list = []
        while True:
            self._head("if" if not branches else "elseif")
            condition = self.expression()
            self.skip_blank()
            self._close("if")
            self.eat_line_end()  # the newline after a block head always goes
            body: list = []
            after_newline = True
            while not self._at_branch_end(after_newline):
                after_newline = self.statement(after_newline, body)
            branches.append((condition, body))
            self.ws()  # the indentation before #elseif/#else/#end is dropped
            if self.peek() != "elseif":
                break
        if self.peek() == "else":
            self.i += 5
            self.eat_line_end()
            body = []
            after_newline = True
            while not self._at_branch_end(after_newline):
                after_newline = self.statement(after_newline, body)
            branches.append((None, body))
            self.ws()
        if self.peek() != "end":
            raise self.error("#if without #end")
        self.i += 4
        out.append(If(branches))
        return self.eat_line_end() if newline_at_start else False

    def _close(self, name: str) -> None:
        if self.s[self.i : self.i + 1] != ")":
            raise self.error(f"the {name} is missing its closing parenthesis")
        self.i += 1

    def _at_branch_end(self, after_newline: bool) -> bool:
        kind = self.peek()
        if after_newline and kind == "ws":
            return self.peek(self.after_ws(self.i)) in ("elseif", "else", "end")
        return kind in ("elseif", "else", "end")

    def set_directive(self, after_newline: bool, out: list) -> bool:
        self._head("set")
        target = self.reference()
        if not isinstance(target, Ref) or target.steps:
            raise self.error("#set needs a plain reference on the left")
        self.skip_blank()
        if self.s[self.i : self.i + 1] != "=":
            raise self.error("#set without =")
        self.i += 1
        self.skip_blank()
        value = self.expression()
        self.skip_blank()
        self._close("set")
        out.append(Set(target.name, value))
        return after_newline and self.eat_line_end()

    def directive(self, newline_at_start: bool, kind: str, out: list) -> bool:
        if kind == "foreach":
            return self.foreach(newline_at_start, out)
        self.i += 1 + len(kind)
        out.append(Break() if kind == "break" else Stop())
        return self.eat_line_end() if newline_at_start else False

    def foreach(self, newline_at_start: bool, out: list) -> bool:
        self._head("foreach")
        var = self.reference()
        if not isinstance(var, Ref) or var.steps:
            raise self.error("#foreach needs $var in ...")
        self.skip_blank()
        if not re.match(r"in\b", self.s[self.i :]):
            raise self.error("#foreach without in")
        self.i += 2
        self.skip_blank()
        iterable = self.expression()
        self.skip_blank()
        self._close("foreach")
        self.eat_line_end()
        body: list = []
        after_newline = True
        while not self._at_block_end(after_newline, ("end", "else")):
            after_newline = self.statement(after_newline, body)
        self.ws()
        else_body = None
        if self.peek() == "else":
            self.i += 5
            self.eat_line_end()
            else_body = []
            after_newline = True
            while not self._at_block_end(after_newline, ("end",)):
                after_newline = self.statement(after_newline, else_body)
            self.ws()
        if self.peek() != "end":
            raise self.error("#foreach without #end")
        self.i += 4
        out.append(Foreach(var.name, iterable, body, else_body))
        return self.eat_line_end() if newline_at_start else False

    def _at_block_end(self, after_newline: bool, kinds: tuple) -> bool:
        kind = self.peek()
        if after_newline and kind == "ws":
            return self.peek(self.after_ws(self.i)) in kinds
        return kind in kinds

    # -- references

    def reference(self) -> Ref | None:
        """``Reference()``: the reference at ``i``, or None when the text there is not one.  A
        method whose arguments are not VTL ends the reference before it, as in Velocity."""
        s, start = self.s, self.i
        if s[self.i] != "$":
            return None
        i = self.i + 1
        quiet = s[i : i + 1] == "!"
        i += 1 if quiet else 0
        formal = s[i : i + 1] == "{"
        i += 1 if formal else 0
        match = _IDENT.match(s, i)
        if not match:
            return None
        node = Ref(match.group(0), quiet)
        i = match.end()
        while True:
            # a function of the context, $pyName($x): a call on the bare name
            if not node.steps and s[i : i + 1] == "(":
                args = self._arguments(i + 1)
                if args is None:
                    break
                i = self.i
                node.steps.append(("call", node.name, args))
                continue
            name_match = _IDENT.match(s, i + 1) if s[i : i + 1] == "." else None
            if name_match:
                if s[name_match.end() : name_match.end() + 1] == "(":
                    args = self._arguments(name_match.end() + 1)
                    if args is None:
                        break
                    i = self.i
                    node.steps.append(("call", name_match.group(0), args))
                else:
                    i = name_match.end()
                    node.steps.append(("prop", name_match.group(0)))
                continue
            if s[i : i + 1] == "[":
                saved = self.i
                self.i = i + 1
                try:
                    self.skip_blank()
                    index = self.expression()
                    self.skip_blank()
                    if s[self.i : self.i + 1] != "]":
                        raise VelocityError("index")
                    self.i += 1
                except VelocityError:
                    self.i = saved
                    if formal:
                        raise self.error("an index without its closing bracket") from None
                    break
                i = self.i
                node.steps.append(("index", index))
                continue
            break
        if formal:
            if s[i : i + 1] != "}":
                raise self.error(f"unterminated formal reference near {s[start : start + 30]!r}")
            i += 1
        self.i = i
        node.image = s[start:i]
        return node

    def _arguments(self, start: int) -> list | None:
        """The arguments of a method call, from just after its ``(`` through the ``)``; None when
        they are not VTL, which ends the reference before the call."""
        self.i = start
        args: list = []
        try:
            self.skip_blank()
            if self.s[self.i : self.i + 1] == ")":
                self.i += 1
                return args
            while True:
                args.append(self.expression())
                self.skip_blank()
                if self.s[self.i : self.i + 1] == ",":
                    self.i += 1
                    self.skip_blank()
                elif self.s[self.i : self.i + 1] == ")":
                    self.i += 1
                    return args
                else:
                    return None
        except VelocityError:
            return None

    # -- expressions

    def expression(self) -> Any:
        left = self._and()
        while self._operator(("||", "or")):
            left = Bin("||", left, self._and())
        return left

    def _and(self) -> Any:
        left = self._equality()
        while self._operator(("&&", "and")):
            left = Bin("&&", left, self._equality())
        return left

    def _equality(self) -> Any:
        left = self._relational()
        while op := self._operator(("==", "eq", "!=", "ne")):
            left = Bin("==" if op in ("==", "eq") else "!=", left, self._relational())
        return left

    def _relational(self) -> Any:
        left = self._additive()
        while op := self._operator(("<=", "le", ">=", "ge", "<", "lt", ">", "gt")):
            left = Bin({"le": "<=", "ge": ">=", "lt": "<", "gt": ">"}.get(op, op), left, self._additive())
        return left

    def _additive(self) -> Any:
        left = self._multiplicative()
        while op := self._operator(("+", "-")):
            left = Bin(op, left, self._multiplicative())
        return left

    def _multiplicative(self) -> Any:
        left = self._unary()
        while op := self._operator(("*", "/", "%")):
            left = Bin(op, left, self._unary())
        return left

    def _operator(self, ops: tuple) -> str | None:
        self.skip_blank()
        for op in ops:
            if self.s.startswith(op, self.i):
                following = self.s[self.i + len(op) : self.i + len(op) + 1]
                if op.isalpha() and (following.isalnum() or following == "_"):
                    continue
                self.i += len(op)
                self.skip_blank()
                return op
        return None

    def _unary(self) -> Any:
        self.skip_blank()
        if self._operator(("!", "not")):
            return Un("!", self._unary())
        if self.s[self.i : self.i + 1] == "-" and not _NUMBER.match(self.s, self.i):
            self.i += 1
            return Un("-", self._primary())
        return self._primary()

    def _primary(self) -> Any:
        self.skip_blank()
        s = self.s
        c = s[self.i : self.i + 1]
        if c in ("'", '"'):
            end = s.find(c, self.i + 1)
            if end < 0:
                raise self.error("unterminated string")
            text = s[self.i + 1 : end]
            self.i = end + 1
            self.skip_blank()
            return Lit(text, text)
        if c == "(":
            self.i += 1
            node = self.expression()
            self.skip_blank()
            self._close("group")
            self.skip_blank()
            return node
        if c == "[":
            self.i += 1
            self.skip_blank()
            items: list = []
            if s[self.i : self.i + 1] == "]":
                self.i += 1
            else:
                while True:
                    items.append(self.expression())
                    self.skip_blank()
                    if s[self.i : self.i + 1] == ",":
                        self.i += 1
                        self.skip_blank()
                    elif s[self.i : self.i + 1] == "]":
                        self.i += 1
                        break
                    else:
                        raise self.error("a list literal without its closing bracket")
            self.skip_blank()
            return Seq(items)
        if c == "{":
            raise self.error("map literals are not supported")
        if c == "$":
            node = self.reference()
            if node is None:
                raise self.error("a reference was expected")
            self.skip_blank()
            return node
        match = _NUMBER.match(s, self.i)
        if match and not _IDENT.match(s, match.end()):
            text = match.group(0)
            self.i = match.end()
            self.skip_blank()
            return Lit(float(text) if any(ch in text for ch in ".eE") else int(text), text)
        match = _IDENT.match(s, self.i)
        if match and match.group(0) in ("true", "false", "null"):
            word = match.group(0)
            self.i = match.end()
            self.skip_blank()
            return Lit({"true": True, "false": False, "null": None}[word], word)
        raise self.error("an expression was expected")


# ---------------------------------------------------------------- rendering


class _Loop:
    """``$foreach``: where the loop is."""

    __slots__ = ("count", "index", "first", "last", "hasNext", "size")

    def __init__(self, size: int) -> None:
        self.size = size
        self.count = 1
        self.index = 0
        self.first = True
        self.last = size <= 1
        self.hasNext = size > 1

    def advance(self) -> None:
        self.count += 1
        self.index += 1
        self.first = False
        self.last = not self.hasNext
        self.hasNext = self.index + 1 < self.size


def _property(obj: Any, name: str) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        if name in obj:
            return obj[name]
        method = _COLLECTION_METHODS.get(name)
        return method(obj) if method else None
    if isinstance(obj, str):
        method = _STRING_METHODS.get(name)
        return method(obj) if method else None
    if isinstance(obj, (list, tuple, set, frozenset)):
        method = _COLLECTION_METHODS.get(name)
        return method(obj) if method else None
    if hasattr(obj, name):
        value = getattr(obj, name)
        if callable(value):
            try:
                return value()
            except TypeError:
                return None
        return value
    for prefix in ("get", "is"):
        getter = getattr(obj, prefix + name[0].upper() + name[1:], None)
        if callable(getter):
            return getter()
    return None


def _index(obj: Any, index: Any) -> Any:
    if obj is None:
        return None
    if isinstance(obj, (list, tuple, str)):
        return _list_get(obj, index)
    if isinstance(obj, dict):
        return obj.get(index)
    return None


def _call(obj: Any, name: str, args: list) -> Any:
    """A method step: null on a null object, null again when the object has no such method, and
    an exception of the method ends the rendering."""
    if obj is None:
        return None
    if isinstance(obj, str):
        method, bound = _STRING_METHODS.get(name), False
    elif isinstance(obj, (list, tuple, set, frozenset, dict)):
        method, bound = _COLLECTION_METHODS.get(name), False
    else:
        method, bound = getattr(obj, name, None), True
    if method is None or not callable(method):
        return None
    try:
        return method(*args) if bound else method(obj, *args)
    except VelocityError:
        raise
    except (TypeError, ValueError, IndexError, KeyError, ZeroDivisionError, ArithmeticError) as ex:
        raise VelocityError(f"{type(obj).__name__}.{name}() threw {type(ex).__name__}: {ex}") from ex


def _value(node: Any, scope: dict) -> Any:
    """``value()`` of an expression node."""
    if isinstance(node, Ref):
        return _reference_value(node, scope)
    if isinstance(node, Lit):
        return node.value
    if isinstance(node, Un):
        if node.op == "!":
            return not _truth(_value(node.operand, scope))
        number = _number(_value(node.operand, scope))
        return -number if number is not None else None
    if isinstance(node, Seq):
        return [_value(item, scope) for item in node.items]
    if not isinstance(node, Bin):
        raise VelocityError(f"cannot evaluate {node!r}")
    op = node.op
    if op == "||":
        return _truth(_value(node.left, scope)) or _truth(_value(node.right, scope))
    if op == "&&":
        return _truth(_value(node.left, scope)) and _truth(_value(node.right, scope))
    left, right = _value(node.left, scope), _value(node.right, scope)
    if op == "==":
        return _equals(left, right)
    if op == "!=":
        return not _equals(left, right)
    if op == "+":
        return _add(left, node.left.literal(), right, node.right.literal())
    order = _compare(left, right)
    if op in ("<", ">", "<=", ">="):
        if order is None:
            return False
        return {"<": order < 0, ">": order > 0, "<=": order <= 0, ">=": order >= 0}[op]
    return _arith(op, left, right)


def _reference_value(node: Ref, scope: dict) -> Any:
    value = scope.get(node.name)
    for step in node.steps:
        if value is None:
            return None
        if step[0] == "call" and callable(value) and not isinstance(value, type):
            value = value(*[_value(arg, scope) for arg in step[2]])  # a function of the context
            continue
        if step[0] == "prop":
            value = _property(value, step[1])
        elif step[0] == "index":
            value = _index(value, _value(step[1], scope))
        else:
            value = _call(value, step[1], [_value(arg, scope) for arg in step[2]])
    return value


def _render_reference(node: Ref, out: list, scope: dict) -> None:
    value = _reference_value(node, scope)
    if value is None:
        if node.quiet:
            return
        image = node.image
        if node.escaped and not _is_resolvable(node, scope):
            image = "\\" + image
        out.append(image)
        return
    if node.escaped:
        out.append(node.image)
        return
    text = _java_str(value)
    if text is None:
        raise VelocityError(f"{node.image} has a null toString()")
    out.append(text)


def _is_resolvable(node: Ref, scope: dict) -> bool:
    """Whether ``\\$foo`` has a value (it then prints ``$foo``, otherwise ``\\$foo``)."""
    return _reference_value(node, scope) is not None


def _render(nodes: list, out: list, scope: dict) -> None:
    for node in nodes:
        if isinstance(node, (Text,)):
            out.append(node.text)
        elif isinstance(node, Ref):
            _render_reference(node, out, scope)
        elif isinstance(node, Set):
            scope[node.name] = _value(node.expr, scope)
        elif isinstance(node, If):
            for condition, body in node.branches:
                if condition is None or _truth(_value(condition, scope)):
                    _render(body, out, scope)
                    break
        elif isinstance(node, Foreach):
            _render_foreach(node, out, scope)
        elif isinstance(node, Break):
            raise _Break
        elif isinstance(node, Stop):
            raise _Stop
        else:
            raise VelocityError(f"cannot render {node!r}")


def _iterable(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, dict):
        return list(value.values())
    if isinstance(value, (list, tuple, set, frozenset)):
        return list(value)
    if isinstance(value, str):
        return [value]
    return []


def _render_foreach(node: Foreach, out: list, scope: dict) -> None:
    items = _iterable(_value(node.iterable, scope))
    if not items:
        if node.else_body is not None:
            _render(node.else_body, out, scope)
        return
    loop = _Loop(len(items))
    saved = scope.get("foreach")
    scope["foreach"] = loop
    try:
        for item in items:
            scope[node.var] = item
            try:
                _render(node.body, out, scope)
            except _Break:
                break
            loop.advance()
    finally:
        if saved is None:
            scope.pop("foreach", None)
        else:
            scope["foreach"] = saved


# ---------------------------------------------------------------- API


class Template:
    """A parsed template, renderable many times."""

    def __init__(self, source: str) -> None:
        self.nodes = _Reader(source).parse()

    def merge(self, context: dict) -> str:
        out: list = []
        try:
            _render(self.nodes, out, dict(context))
        except (_Break, _Stop):
            pass
        return "".join(out)


def merge(source: str, context: dict) -> str:
    """Render ``source`` once."""
    return Template(source).merge(context)
