"""OGNL ``test`` expressions, compiled once at load time, evaluated per request.

MyBatis compiles every ``test`` of every statement when the mapper is read and
raises ``BuilderException`` on an expression it cannot parse, so the loader here
refuses to start on one we cannot compile. Evaluation then never fails:

- A property path over a missing attribute or dict key reads as ``null``.
- ``and`` / ``or`` short-circuit like Java's ``&&`` / ``||``.
- Comparisons follow OGNL's cross-type rules: when either side is numeric the
  other converts to a number, and ``''`` converts to ``0``, so ``0 == ''`` is
  true — the shape MyBatis's ``x != null and x != ''`` guards rely on.
- ``.size`` / ``.length`` are the Java ``size()`` / ``length`` properties.

The census of the 2563 tests in ``fastbee/mapper_xml`` (docs/notes/data-access-anatomy.md,
section 1) needs: null / string / number equality, ``and`` ``or`` ``&&` `||` `not``,
number and string literals, bare boolean properties, property paths, and
``x.length > 0`` / ``x.size > 0``. Anything else fails compilation, never at request time.
"""

from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

_TOKEN = re.compile(
    r"""\s*(?:
        (?P<num>\d+(?:\.\d+)?) |
        (?P<str>'(?:[^']|'')*'|"(?:[^"]|"")*") |
        (?P<word>[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*) |
        (?P<op>==|!=|<>|<=|>=|&&|\|\||<|>|!|\(|\)|,) |
        (?P<bad>\S)
    )""",
    re.VERBOSE,
)
_WORDS = {"and", "or", "not", "true", "false", "null"}
_SIZE_PROPERTIES = {"size", "length"}


class CompileError(Exception):
    """A test expression this engine cannot compile. Raised at load time."""

    def __init__(self, expression: str, where: str, reason: str):
        super().__init__(f"{where}: cannot compile test `{expression}`: {reason}")
        self.expression = expression
        self.where = where


def compile_expr(expression: str, where: str):
    """Compile a test into ``lambda binding: bool``. Raises CompileError at load."""
    tokens = _tokenize(expression, where)
    parser = _Parser(expression, where, tokens)
    tree = parser.parse()
    return lambda binding: _eval(tree, binding)


# ---------------------------------------------------------------- tokenizer


def _tokenize(expression: str, where: str) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    pos = 0
    while pos < len(expression):
        match = _TOKEN.match(expression, pos)
        if match is None:
            break
        pos = match.end()
        if match.group("num") is not None:
            tokens.append(("num", match.group("num")))
        elif match.group("str") is not None:
            raw = match.group("str")
            tokens.append(("str", raw[1:-1].replace("''", "'").replace('""', '"')))
        elif match.group("word") is not None:
            word = match.group("word")
            head = word.split(".", 1)[0].lower()
            if head in _WORDS:
                tokens.append((head, word))
            else:
                tokens.append(("path", word))
        elif match.group("op") is not None:
            op = match.group("op")
            if op == "&&":
                tokens.append(("and", "&&"))
            elif op == "||":
                tokens.append(("or", "||"))
            else:
                tokens.append(("op", op))
        else:
            bad = match.group("bad")
            raise CompileError(expression, where, f"unexpected character `{bad}` at {match.start()}")
    if expression[pos:].strip():
        raise CompileError(expression, where, f"trailing text `{expression[pos:].strip()}`")
    return tokens


class _Parser:
    """Recursive descent, precedence: or -> and -> equality -> relational -> unary."""

    def __init__(self, expression: str, where: str, tokens: list[tuple[str, str]]):
        self.expression = expression
        self.where = where
        self.tokens = tokens
        self.pos = 0

    def parse(self):
        tree = self._or()
        if self.pos != len(self.tokens):
            raise CompileError(self.expression, self.where, f"unexpected `{self.tokens[self.pos][1]}`")
        return tree

    def _peek(self) -> tuple[str, str] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _take(self, kind: str, value: str | None = None) -> str:
        token = self._peek()
        if token is None or token[0] != kind or (value is not None and token[1] != value):
            want = value or kind
            got = token[1] if token else "end of expression"
            raise CompileError(self.expression, self.where, f"expected `{want}`, got `{got}`")
        self.pos += 1
        return token[1]

    def _or(self):
        tree = self._and()
        while (token := self._peek()) and token[0] == "or":
            self.pos += 1
            tree = ("or", tree, self._and())
        return tree

    def _and(self):
        tree = self._equality()
        while (token := self._peek()) and token[0] == "and":
            self.pos += 1
            tree = ("and", tree, self._equality())
        return tree

    def _equality(self):
        tree = self._relational()
        while (token := self._peek()) and token[0] == "op" and token[1] in ("==", "!=", "<>"):
            op = self._take("op")
            tree = ("cmp", "==" if op == "==" else "!=", tree, self._relational())
        return tree

    def _relational(self):
        tree = self._unary()
        while (token := self._peek()) and token[0] == "op" and token[1] in ("<", ">", "<=", ">="):
            op = self._take("op")
            tree = ("cmp", op, tree, self._unary())
        return tree

    def _unary(self):
        token = self._peek()
        if token == ("op", "!"):
            self.pos += 1
            return ("not", self._unary())
        if token == ("op", "("):
            self.pos += 1
            tree = self._or()
            self._take("op", ")")
            return tree
        return self._primary()

    def _primary(self):
        token = self._peek()
        if token is None:
            raise CompileError(self.expression, self.where, "unexpected end of expression")
        kind, value = token
        if kind == "num":
            self.pos += 1
            return ("lit", float(value) if "." in value else int(value))
        if kind == "str":
            self.pos += 1
            return ("lit", value)
        if kind == "true":
            self.pos += 1
            return ("lit", True)
        if kind == "false":
            self.pos += 1
            return ("lit", False)
        if kind == "null":
            self.pos += 1
            return ("lit", None)
        if kind == "path":
            self.pos += 1
            segments = value.split(".")
            if segments[-1] in _SIZE_PROPERTIES and len(segments) > 1:
                return ("size", segments[:-1])
            return ("path", segments)
        raise CompileError(self.expression, self.where, f"unexpected `{value}`")


# ---------------------------------------------------------------- evaluation


def truthy(value: Any) -> bool:
    """ExpressionEvaluator.evaluateBoolean: Boolean as-is, Number != 0, String != '', else != null."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float, Decimal)):
        return value != 0
    if isinstance(value, str):
        return value != ""
    return value is not None


def as_number(value: Any) -> float | None:
    """OGNL's numeric coercion. ``''`` -> 0.0; unparseable text is not numeric."""
    if isinstance(value, bool):
        return 1.0 if value else 0.0
    if isinstance(value, (int, float, Decimal)):
        return float(value)
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return 0.0
        try:
            return float(text)
        except ValueError:
            return None
    return None


def _java_number(value: Any) -> bool:
    """A java.lang.Number: not a Boolean, not text."""
    return isinstance(value, (int, float, Decimal)) and not isinstance(value, bool)


def java_equal(left: Any, right: Any) -> bool:
    """OgnlOps.equal, the comparison behind == and !=: null only equals null, then equals(); with a
    Number on either side the two are compared as numbers, so 0 equals '' while "0" does not."""
    if left is None or right is None:
        return left is right
    if left is right or left == right:
        return True
    if _java_number(left) or _java_number(right):
        a, b = as_number(left), as_number(right)
        return a is not None and b is not None and a == b
    return False


def java_compare(left: Any, right: Any, op: str) -> bool:
    """OgnlOps.compareWithConversion: two non-numbers compare as text, anything with a Number as a number."""
    if left is None or right is None or not (_java_number(left) or _java_number(right)):
        if isinstance(left, str) and isinstance(right, str):
            a, b = left, right
        else:
            return False  # OGNL raises; MyBatis would fail the request, we treat it as unmatched
    else:
        a, b = as_number(left), as_number(right)
        if a is None or b is None:
            return False
    if op == "<":
        return a < b
    if op == ">":
        return a > b
    if op == "<=":
        return a <= b
    return a >= b


def resolve_path(binding: Any, segments: list[str]) -> Any:
    """A property path over bean attributes and dict keys; missing reads as null."""
    current = binding
    for segment in segments:
        if current is None:
            return None
        if isinstance(current, dict):
            current = current.get(segment)
        else:
            current = getattr(current, segment, None)
    return current


def resolve_size(binding: Any, segments: list[str]) -> Any:
    base = resolve_path(binding, segments)
    if base is None:
        return None
    if isinstance(base, (list, tuple, dict, set, frozenset, str, bytes)):
        return len(base)
    size = getattr(base, "size", None) or getattr(base, "length", None)
    return size() if callable(size) else size


def _eval(tree, binding: Any) -> Any:
    kind = tree[0]
    if kind == "lit":
        return tree[1]
    if kind == "path":
        return resolve_path(binding, tree[1])
    if kind == "size":
        return resolve_size(binding, tree[1])
    if kind == "not":
        return not truthy(_eval(tree[1], binding))
    if kind == "and":
        return truthy(_eval(tree[1], binding)) and truthy(_eval(tree[2], binding))
    if kind == "or":
        return truthy(_eval(tree[1], binding)) or truthy(_eval(tree[2], binding))
    if kind == "cmp":
        op = tree[1]
        left = _eval(tree[2], binding)
        right = _eval(tree[3], binding)
        return (
            java_equal(left, right)
            if op == "=="
            else (not java_equal(left, right) if op == "!=" else java_compare(left, right, op))
        )
    raise AssertionError(f"unknown node {kind}")
