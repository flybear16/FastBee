"""Druid 1.2.23's wall filter, as the backend's datasource configures it (``filters: stat,wall``,
``none-base-statement-allow: true``, dbType mysql): before MySQL sees a statement, the filter
parses it and throws on what it will not pass.  A dynamic statement of the mapper XML that loses
all its optional parts is such a statement: an UPDATE without a SET, an INSERT whose VALUES has
no rows, an IN whose list is empty, a WHERE that is always true.

``violation`` answers the text the filter would throw with (None where it would pass the
statement on), for the shapes a mapper statement can take.  Everything is the jar's own answer
(tests/oracle/WallOracle.java): the parser's error positions, the context it prints and its
wording were read off the compiled classes and measured statement by statement
(tests/test_wall_oracle.py).  A statement this module does not recognise is passed on, and
MySQL's own error is what the client sees."""

from __future__ import annotations

import re
from dataclasses import dataclass

VERSION = "1.2.23"
DB_TYPE = "mysql"
PREFIX = f"sql injection violation, dbType {DB_TYPE}, , druid-version {VERSION}, "

# the words that cannot end a statement: an expression has to follow
_NEEDS_OPERAND = frozenset(
    {
        "in",
        "and",
        "or",
        "where",
        "like",
        "between",
        "by",
        "having",
        "on",
        "not",
        "when",
        "then",
        "else",
        "case",
        "distinct",
        "as",
        "select",
        "from",
        "union",
        "all",
        "exists",
        "is",
        "using",
        "regexp",
        "rlike",
        "div",
        "mod",
        "xor",
        "collate",
        "interval",
        "binary",
        "escape",
    }  # fmt: skip
)
_NEEDS_OPERAND_OPS = frozenset(
    {"=", "<", ">", "<=", ">=", "<>", "!=", "<=>", "(", ",", "+", "-", "*", "/", "%", "&&", "||", "!"}
)
_KEYWORD_TOKEN = {"and": "AND", "or": "OR", "where": "WHERE", "by": "BY", "order": "ORDER", "group": "GROUP"}
_CLAUSE_END = frozenset({"order", "group", "limit", "having", "union", "for", "lock", "procedure", "into"})
_WORD = re.compile(r"[A-Za-z_$\u0080-\uffff][A-Za-z0-9_$\u0080-\uffff]*")
_NUMBER = re.compile(r"(?:0[xX][0-9a-fA-F]+|(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)")
_OPERATORS = (
    "<=>",
    ">=",
    "<=",
    "<>",
    "!=",
    "&&",
    "||",
    ":=",
    "==",
    "=",
    "<",
    ">",
    ",",
    "(",
    ")",
    ".",
    ";",
    "?",
    "+",
    "-",
    "*",
    "/",
    "%",
    "~",
    "!",
    "^",
    "&",
    "|",
    ":",
)


@dataclass(frozen=True)
class Tok:
    kind: str  # id | num | str | op
    text: str
    start: int
    end: int

    @property
    def word(self) -> str:
        """An identifier's text in lower case: how a keyword is matched."""
        return self.text.lower()


def tokenize(sql: str) -> list[Tok] | None:
    """The tokens of a statement, comments dropped (the filter's own verdict on a comment is not
    ported).  None for a text the lexer cannot read: the statement is passed on."""
    tokens: list[Tok] = []
    index, length = 0, len(sql)
    while index < length:
        char = sql[index]
        if char.isspace():
            index += 1
            continue
        if char == "#" or (sql.startswith("--", index) and (index + 2 == length or sql[index + 2].isspace())):
            end = sql.find("\n", index)  # a comment to the end of the line
            index = length if end < 0 else end + 1
            continue
        if sql.startswith("/*", index):
            end = sql.find("*/", index + 2)
            if end < 0:
                return None
            index = end + 2
            continue
        if char == "'" or char == '"':
            end = index + 1
            while True:
                end = sql.find(char, end)
                if end < 0:
                    return None
                if sql[end + 1 : end + 2] == char:  # an escaped quote
                    end += 2
                    continue
                break
            tokens.append(Tok("str", sql[index : end + 1], index, end + 1))
            index = end + 1
            continue
        if char == "`":
            end = sql.find("`", index + 1)
            if end < 0:
                return None
            tokens.append(Tok("id", sql[index + 1 : end], index, end + 1))
            index = end + 1
            continue
        matched = _WORD.match(sql, index)
        if matched:
            tokens.append(Tok("id", matched.group(), index, matched.end()))
            index = matched.end()
            continue
        matched = _NUMBER.match(sql, index)
        if matched and (char.isdigit() or (char == "." and index + 1 < length and sql[index + 1].isdigit())):
            tokens.append(Tok("num", matched.group(), index, matched.end()))
            index = matched.end()
            continue
        for operator in _OPERATORS:
            if sql.startswith(operator, index):
                tokens.append(Tok("op", operator, index, index + len(operator)))
                index += len(operator)
                break
        else:
            return None
    return tokens


# ---- positions, as the lexer reports them


def _line_column(sql: str, index: int) -> tuple[int, int]:
    """The 1-based line and column of a character index."""
    line = sql.count("\n", 0, index) + 1
    return line, index - sql.rfind("\n", 0, index)


def _eof(sql: str) -> str:
    """lexer.info() at the end of the input: pos is the text's length, wherever its whitespace ends."""
    line, column = _line_column(sql, len(sql))
    return f"pos {len(sql)}, line {line}, column {column}, token EOF"


def _at(sql: str, token: Tok, name: str) -> str:
    """lexer.info() while ``token`` is the current one."""
    line, column = _line_column(sql, token.start)
    return f"pos {token.end}, line {line}, column {column}, token {name}"


def _context(sql: str, mark: int) -> str:
    """SQLParser.printError: the text around the token that was expected but did not come."""
    if mark < 0:
        return sql
    if len(sql) <= mark + 30:
        return sql[mark - 5 :] if mark - 5 > 0 else sql[mark:]
    start, end = (mark - 5, mark + 30) if mark - 5 > 0 else (mark, mark + 30)
    if start < 10:
        start = 0
    else:
        for step in range(1, 10):
            if step >= start:
                break
            if sql[start - step] in " \n":
                start = start - step + 1
    return sql[start:end]


# ---- the checks


def violation(sql: str) -> str | None:
    """The Violation's message for ``sql``: what the filter throws on, or None where it passes the
    statement on to MySQL."""
    tokens = tokenize(sql)
    if not tokens:
        return None
    if tokens[0].kind == "id":
        verb = tokens[0].word
        if verb in ("select", "update", "delete") and _always_true(tokens):
            return f"{verb} alway true condition not allow"
    text = _syntax_error(sql, tokens)
    return None if text is None else f"syntax error: {text}"


def exception_message(violation_text: str, sql: str) -> tuple[str, int]:
    """WallFilter.checkInternal: the SQLException's message and its error code.  A syntax error
    carries the parser's exception as its cause and no code; the others carry the violation's."""
    if violation_text.startswith("syntax error"):
        return f"{PREFIX}{violation_text} : {sql}", 0
    return f"{PREFIX}{violation_text} : {sql}", 2100


def _syntax_error(sql: str, tokens: list[Tok]) -> str | None:
    """The parser's error for a statement it cannot read, in the parser's words."""
    first = tokens[0].word if tokens[0].kind == "id" else ""
    if first == "update":
        found = _update_without_assignments(sql, tokens)
        if found is not None:
            return found
    found = _dangling_in(sql, tokens)
    if found is not None:
        return found
    return _ends_too_early(sql, tokens)


def _update_without_assignments(sql: str, tokens: list[Tok]) -> str | None:
    """An UPDATE whose SET is missing, has nothing after it, or whose last assignment has no
    value: the parser stops at WHERE."""
    depth = 0
    for index, token in enumerate(tokens[1:], 1):
        if token.text == "(":
            depth += 1
        elif token.text == ")":
            depth -= 1
        elif depth == 0 and token.kind == "id" and token.word == "where":
            before = tokens[1:index]
            if not any(item.word == "set" for item in before) or before[-1].word == "set":
                return (
                    f"syntax error, error in :'{_context(sql, token.start)}', expect SET, actual WHERE, "
                    + _at(sql, token, "WHERE")
                )
            if before[-1].text == "=":
                return f"ERROR. {_at(sql, token, 'WHERE')}"
            return None
    return None


def _dangling_in(sql: str, tokens: list[Tok]) -> str | None:
    """``expr IN`` whose list is empty and an AND or OR follows: the parser wants the right operand."""
    for token, following in zip(tokens, tokens[1:]):
        if (
            token.kind == "id"
            and token.word == "in"
            and following.kind == "id"
            and following.word in ("and", "or")
        ):
            return f"ERROR. {_at(sql, following, _KEYWORD_TOKEN[following.word])}"
    return None


def _ends_too_early(sql: str, tokens: list[Tok]) -> str | None:
    """A statement that stops where the parser still needs something."""
    last = tokens[-1]
    if last.kind == "id" and last.word == "values":
        return f"syntax error, expect ')', {_eof(sql)}"  # the message names no actual token
    if last.kind == "id" and (last.word == "set" or (len(tokens) > 1 and tokens[-2].word == "set")):
        return f"syntax error, expect EQ, actual EOF {_eof(sql)}"
    if (last.kind == "id" and last.word in _NEEDS_OPERAND) or (
        last.kind == "op" and last.text in _NEEDS_OPERAND_OPS
    ):
        return "EOF"
    return None


def _always_true(tokens: list[Tok]) -> bool:
    """WallVisitorUtils: a WHERE clause that is true whatever the rows hold, at the top of the
    clause or of either side of its ORs (an AND with an unknown operand is not)."""
    where = _top_level(tokens, "where")
    if where is None:
        return False
    depth = 0
    clause: list[Tok] = []
    for token in tokens[where + 1 :]:
        if token.text == "(":
            depth += 1
        elif token.text == ")":
            depth -= 1
        elif depth == 0 and token.kind == "id" and token.word in _CLAUSE_END:
            break
        clause.append(token)
    return _is_true(clause)


def _top_level(tokens: list[Tok], word: str) -> int | None:
    depth = 0
    for index, token in enumerate(tokens):
        if token.text == "(":
            depth += 1
        elif token.text == ")":
            depth -= 1
        elif depth == 0 and token.kind == "id" and token.word == word:
            return index
    return None


def _is_true(clause: list[Tok]) -> bool:
    clause = _unwrap(clause)
    if not clause:
        return False
    sides = _split_on(clause, "or")
    if len(sides) > 1:
        return any(_is_true(side) for side in sides)
    if len(clause) == 3 and clause[1].kind == "op" and clause[1].text in ("=", "<=>"):
        left, right = clause[0], clause[2]
        if _literal(left) and _literal(right):
            return left.word.rstrip("0") == right.word.rstrip("0") if left.kind == "num" else True
        return left.kind == "id" and right.kind == "id" and left.word == right.word
    return len(clause) == 1 and (_literal(clause[0]) or clause[0].word == "true")


def _unwrap(clause: list[Tok]) -> list[Tok]:
    while (
        len(clause) >= 2
        and clause[0].text == "("
        and clause[-1].text == ")"
        and _closes_at(clause, 0) == len(clause) - 1
    ):
        clause = clause[1:-1]
    return clause


def _closes_at(clause: list[Tok], start: int) -> int:
    depth = 0
    for index in range(start, len(clause)):
        if clause[index].text == "(":
            depth += 1
        elif clause[index].text == ")":
            depth -= 1
            if depth == 0:
                return index
    return -1


def _split_on(clause: list[Tok], word: str) -> list[list[Tok]]:
    parts, depth, current = [], 0, []
    for token in clause:
        if token.text == "(":
            depth += 1
        elif token.text == ")":
            depth -= 1
        if depth == 0 and token.kind == "id" and token.word == word:
            parts.append(current)
            current = []
        else:
            current.append(token)
    parts.append(current)
    return parts


def _literal(token: Tok) -> bool:
    return token.kind in ("num", "str") or (token.kind == "id" and token.word == "null")
