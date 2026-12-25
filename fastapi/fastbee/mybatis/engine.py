"""The mapper engine: ``namespace("com.fastbee.x.YMapper")`` returns a proxy whose
attributes are the XML statements, called like the Java mapper methods.

- Parameters: one positional argument is the parameter object (a bean, a dict, a
  list/array wrapped under ``collection``/``list``/``array``, or a simple value
  bound to any name); several arguments arrive as keyword arguments named after
  the Java ``@Param`` names, addressed by name and also as ``param1..paramN``.
- ``#{path}`` binds (options such as ``jdbcType`` are ignored); ``${path}`` splices
  ``str()`` of the value — empty for null, like MyBatis's TextSqlNode — and the
  loader already restricted ``${}`` to plain property paths.
- Every executed statement is appended to ``RequestContext.statements`` as
  ``(sql, params)`` with the sql in JDBC log form (``?`` placeholders).
- Selects map rows the way DefaultResultSetHandler does (engine.py's result
  mapping section: explicit mappings, auto-mapping with underscore to camelCase
  on what the map does not map, nested maps grouped by key) or through
  ``resultType`` — beans, scalars (Integer/Long/String/...) or maps — and return a
  ``Page``-able list, or ``None`` for a single-object Java method with no row. DML returns the affected-row count and ``useGeneratedKeys``
  writes the generated id back into ``keyProperty``.
"""

from __future__ import annotations

import importlib
import re
from decimal import Decimal
from pathlib import Path
from typing import Any, NamedTuple

from fastbee.app import aliases
from fastbee.db import druid_console
from fastbee.db import engine as db
from fastbee.mybatis import jdbc_types, loader, ognl, pagehelper, sql_errors, type_handlers, wall
from fastbee.mybatis.loader import Node, Statement
from fastbee.web import context
from fastbee.web.errors import JavaError
from fastbee.web.jackson import Field

SPRINGBOOT_ROOT = loader.MAPPER_ROOT.parents[2] / "springboot"

PLACEHOLDER = re.compile(r"(#\{.*?\})")
_TYPE_HANDLER = re.compile(r"typeHandler\s*=\s*([\w.]+)")
PARAM_NAME = re.compile(r":p\d+\b")
LIMIT_SUFFIX = " LIMIT :pv_offset,:pv_size"
_MISSING = object()
SIMPLE_TYPES = (str, int, float, bool, bytes, Decimal)


class RenderError(Exception):
    """A statement that cannot render for the given parameters."""


class ForeachNull(RenderError):
    """ExpressionEvaluator.evaluateIterable over a null: MyBatis raises a BuilderException whose
    text names the collection expression."""

    def __init__(self, expression: str):
        super().__init__(f"The expression '{expression}' evaluated to a null value.")


class Rendered(NamedTuple):
    named_sql: str  # SQLAlchemy text() form: :p0, :p1, ...
    jdbc_sql: str  # the form the Java backend logs: ? placeholders
    values: tuple  # values in placeholder order
    paths: list[str]  # property path of every placeholder, in order
    missing: list[str]  # first segments the parameter object lacks
    raw_sql: str = ""  # BoundSql.getSql(): the SQL as MyBatis assembled it, one line, reported when it fails
    bound_sql: str = ""  # BoundSql.getSql() before its blanks are folded: the text the driver prepares

    @property
    def params(self) -> dict[str, Any]:
        return {f"p{index}": value for index, value in enumerate(self.values)}


class Page(list):
    """A result list carrying PageHelper's metadata; the total of an unpaged list
    is its size, the way ``new PageInfo(list).getTotal()`` reads a plain list."""

    def __init__(
        self, rows=(), total: int | None = None, pages: int = 0, page_num: int = 0, page_size: int = 0
    ):
        super().__init__(rows)
        self.total = len(self) if total is None else total
        self.pages = pages
        self.page_num = page_num
        self.page_size = page_size


# ---------------------------------------------------------------- mapper proxies


class MapperProxy:
    def __init__(self, name: str):
        object.__setattr__(self, "_name", name)

    def __getattr__(self, id: str) -> StatementCall:
        return StatementCall(loader.statement(object.__getattribute__(self, "_name"), id))


def namespace(fqn: str) -> MapperProxy:
    return MapperProxy(fqn)


class StatementCall:
    """One mapper method. Callable, with ``render()`` for tests and logs."""

    def __init__(self, stmt: Statement):
        self.statement = stmt

    def __call__(self, *args, **kwargs) -> Any:
        return execute_statement(self.statement, make_binding(self.statement, args, kwargs))

    def render(self, *args, **kwargs) -> Rendered:
        return render_statement(self.statement, make_binding(self.statement, args, kwargs))


# ---------------------------------------------------------------- parameters


class _SimpleRoot:
    """A single String/Number/Date parameter: #{anyName} binds the value itself,
    the way DefaultParameterHandler picks the type-handled parameter object."""

    def __init__(self, value: Any):
        object.__setattr__(self, "_value", value)

    def __getattr__(self, name: str) -> Any:
        return object.__getattribute__(self, "_value")


class _Scope:
    """The parameter root plus the foreach/bind variables bound on the way.

    Property resolution reads the overlay first, then the root bean or dict;
    first segments that exist nowhere land in ``missing`` so tests can report
    which statements need properties the parameter object does not carry.
    """

    def __init__(self, root: Any, param_order: list[str] | None = None):
        object.__setattr__(self, "_vars", {})
        object.__setattr__(self, "_root", root)
        object.__setattr__(self, "missing", set())
        # a MyBatis ParamMap (a mapper method with @Param names): reading a name the map does
        # not hold is the BindingException ParamMap.get throws, not null
        object.__setattr__(self, "_param_order", param_order)

    def lookup(self, name: str) -> Any:
        vars = object.__getattribute__(self, "_vars")
        if name in vars:
            return vars[name]
        root = object.__getattribute__(self, "_root")
        missing = object.__getattribute__(self, "missing")
        if isinstance(root, dict):
            if name in root:
                return root[name]
            param_order = object.__getattribute__(self, "_param_order")
            if param_order is not None:
                from fastbee.web.jackson import java_hash_order  # noqa: PLC0415

                available = "[" + ", ".join(java_hash_order(param_order)) + "]"
                raise JavaError(
                    *sql_errors.system(
                        "org.apache.ibatis.binding.BindingException",
                        f"Parameter '{name}' not found. Available parameters are {available}",
                    )
                )
            missing.add(name)
            return None
        value = getattr(root, name, _MISSING)
        if value is _MISSING:
            missing.add(name)
            return None
        return value

    def __getattr__(self, name: str) -> Any:
        return object.__getattribute__(self, "lookup")(name)

    def bind(self, name: str, value: Any) -> None:
        object.__getattribute__(self, "_vars")[name] = value

    def unbind(self) -> None:
        object.__getattribute__(self, "_vars").clear()

    @property
    def root(self) -> Any:
        return object.__getattribute__(self, "_root")


def make_binding(stmt: Statement, args: tuple, kwargs: dict) -> _Scope:
    if kwargs:
        root = dict(kwargs)
        names = _param_names(stmt.namespace, stmt.id)
        for index, name in enumerate(names or list(kwargs), 1):
            root.setdefault(f"param{index}", root.get(name))
        return _Scope(root)
    if len(args) == 1:
        value = args[0]
        if isinstance(value, (list, tuple)):
            items = value if isinstance(value, list) else list(value)
            return _Scope({"collection": items, "list": items, "array": value, "param1": value})
        if isinstance(value, dict):
            return _Scope(value)
        if isinstance(value, SIMPLE_TYPES):
            return _Scope(_SimpleRoot(value))
        return _Scope(value)  # a bean
    if len(args) > 1:
        declared = _param_names(stmt.namespace, stmt.id)
        names = declared or [f"param{i}" for i in range(1, len(args) + 1)]
        root = dict(zip(names, args))
        for index in range(1, len(args) + 1):
            root.setdefault(f"param{index}", args[index - 1])
        if declared and len(declared) == len(args):
            # ParamNameResolver: each @Param name, then its generic paramN (put in that order)
            order = [item for index, name in enumerate(declared, 1) for item in (name, f"param{index}")]
            return _Scope(root, order)
        return _Scope(root)
    return _Scope({})  # a method with no parameters


# ---------------------------------------------------------------- rendering

_TOKEN = "\x00"  # wraps a placeholder slot so it survives the whitespace collapse
_SLOT = re.compile(re.escape(_TOKEN) + r"p(\d+)" + re.escape(_TOKEN))


class _Out:
    """Collects the bound values while the statement renders. `#{}` resolves
    where MyBatis binds it — while the dynamic tags render, with the foreach
    items and bind variables in scope — and leaves a slot that the whitespace
    collapse cannot touch; the named and JDBC forms come out of `finish`."""

    def __init__(self, binding: _Scope):
        self.binding = binding
        self.values: list[Any] = []
        self.paths: list[str] = []

    def text(self, raw: str) -> str:
        pieces: list[str] = []
        for index, piece in enumerate(PLACEHOLDER.split(raw)):
            if index % 2 == 0:
                pieces.append(piece)
            else:
                path = piece[2:-1].split(",", 1)[0].strip()
                self.values.append(_bound(piece[2:-1], ognl.resolve_path(self.binding, path.split("."))))
                self.paths.append(path)
                pieces.append(f"{_TOKEN}p{len(self.values) - 1}{_TOKEN}")
        return "".join(pieces)


def _bound(placeholder: str, value: Any) -> Any:
    """The value as the parameter's typeHandler binds it (``#{x,typeHandler=...}``); the value
    itself without one.  A null stays null: BaseTypeHandler binds it with setNull."""
    _, _, options = placeholder.partition(",")
    handler = _TYPE_HANDLER.search(options)
    return (
        type_handlers.named(handler.group(1)).setNonNullParameter(value)
        if handler and value is not None
        else value
    )


def render_statement(stmt: Statement, binding: _Scope) -> Rendered:
    out = _Out(binding)
    raw = " ".join(_emit_pieces(stmt.node, binding, out)).strip()  # DynamicContext joins with one space
    sql = " ".join(raw.split())
    named = _SLOT.sub(lambda m: f":p{m.group(1)}", sql)
    jdbc = _SLOT.sub("?", sql)
    folded = _SLOT.sub("?", raw.replace("\n", " ").replace("\r", " ").replace("\t", " ").strip())
    return Rendered(
        named, jdbc, tuple(out.values), out.paths, sorted(binding.missing), folded, _SLOT.sub("?", raw)
    )


def _emit_content(node: Node, binding: _Scope, out: _Out) -> str:
    """The inside of a statement or dynamic element as one string.  A trim, a where and a set
    collect their content without the separating spaces DynamicContext puts between its pieces."""
    return "".join(_emit_pieces(node, binding, out))


def _emit_pieces(node: Node, binding: _Scope, out: _Out) -> list[str]:
    """The inside of a statement or dynamic element, one piece per appendSql: its own character
    data, then each child and the data between the children.  A whitespace-only text is kept as
    its own piece, the way a DOM text node becomes a StaticTextSqlNode."""
    pieces = [_emit_parts(node.parts, binding, out)]
    for child in node.children:
        pieces.extend(_emit_child(child, binding, out))
        if child.tail_parts:
            pieces.append(_emit_parts(child.tail_parts, binding, out))
    return pieces


def _emit_parts(parts: list[tuple[str, str]], binding: _Scope, out: _Out) -> str:
    pieces: list[str] = []
    for kind, value in parts:
        if kind == "raw":
            pieces.append(out.text(value))
        else:  # validated at load to be a property path; TextSqlNode: null -> ""
            pieces.append(out.text(_java_str(ognl.resolve_path(binding, value.split(".")))))
    return "".join(pieces)


def _emit_child(node: Node, binding: _Scope, out: _Out) -> list[str]:
    tag = node.tag
    if tag == loader.TEXT:  # the text of an <include>, a StaticTextSqlNode of its own
        return [_emit_parts(node.parts, binding, out)]
    if tag == "if":
        return _emit_pieces(node, binding, out) if ognl.truthy(node.compiled(binding)) else []
    if tag == "choose":
        for child in node.children:
            if child.tag == "when" and ognl.truthy(child.compiled(binding)):
                return _emit_pieces(child, binding, out)
            if child.tag == "otherwise":
                return _emit_pieces(child, binding, out)
        return []
    if tag == "where":
        node.attrs.setdefault("prefix", "WHERE")
        node.attrs.setdefault("prefixOverrides", "AND |OR ")
    elif tag == "set":
        node.attrs.setdefault("prefix", "SET")
        node.attrs.setdefault("suffixOverrides", ",")
    if tag in ("trim", "where", "set"):
        return [_apply_trim(node, _emit_content(node, binding, out))]
    if tag == "foreach":
        return _emit_foreach(node, binding, out)
    if tag == "bind":
        binding.bind(node.attrs.get("name", ""), node.compiled(binding))
        return []
    return _emit_pieces(node, binding, out)


def _apply_trim(node: Node, content: str) -> str:
    """TrimSqlNode: the content without its outer blanks, with one leading token of prefixOverrides
    and one trailing token of suffixOverrides removed, then the prefix and suffix, each set off by
    a space.  An empty content produces nothing."""
    text = content.strip()
    upper = text.upper()
    if not upper:
        return ""
    for token in _overrides(node.attrs.get("prefixOverrides")):
        if upper.startswith(token):
            text = text[len(token) :]
            break
    if node.attrs.get("prefix") is not None:
        text = f"{node.attrs['prefix']} {text}"
    for token in _overrides(node.attrs.get("suffixOverrides")):
        if upper.endswith(token):
            text = text[: len(text) - len(token)]
            break
    if node.attrs.get("suffix") is not None:
        text = f"{text} {node.attrs['suffix']}"
    return text


def _overrides(raw: str | None) -> list[str]:
    if not raw:
        return []
    return [token.strip().upper() for token in raw.split("|") if token.strip()]


def _emit_foreach(node: Node, binding: _Scope, out: _Out) -> list[str]:
    """ForEachSqlNode: open, then for each item the item's pieces with the separator before the
    first one that is not blank, then close.  Nothing at all for an empty collection."""
    key = node.attrs.get("collection", "")
    items = ognl.resolve_path(binding, key.split("."))
    if items is None:
        raise ForeachNull(key)
    if isinstance(items, (str, bytes)) or not hasattr(items, "__iter__"):
        raise RenderError(f"foreach collection `{key}` is not iterable")
    items = list(items)
    if not items:
        return []
    item_name = node.attrs.get("item")
    index_name = node.attrs.get("index")
    separator = node.attrs.get("separator") or ""
    pieces: list[str] = [node.attrs["open"]] if "open" in node.attrs else []
    first = True
    for index, item in enumerate(items):
        binding.unbind()
        if index_name:
            binding.bind(index_name, index)
        if item_name:
            binding.bind(item_name, item)
        prefixed = False
        for piece in _emit_pieces(node, binding, out):
            if (
                not prefixed and piece.strip()
            ):  # PrefixedContext: the separator goes before the first piece that is not blank
                pieces.append("" if first else separator)
                prefixed = True
            pieces.append(piece)
        if first:
            first = not prefixed
    binding.unbind()
    if "close" in node.attrs:
        pieces.append(node.attrs["close"])
    return pieces


def _java_str(value: Any) -> str:
    """TextSqlNode: null splices empty; booleans print Java style."""
    if value is None:
        return ""
    if value is True:
        return "true"
    if value is False:
        return "false"
    return str(value)


# ---------------------------------------------------------------- execution


def execute_statement(stmt: Statement, binding: _Scope) -> Any:
    try:
        return _execute_statement(stmt, binding)
    except RenderError as error:  # a statement that cannot even be built
        text = (
            str(error) if isinstance(error, ForeachNull) else f"Error evaluating expression.  Cause: {error}"
        )
        raise JavaError(*sql_errors.system("org.apache.ibatis.builder.BuilderException", text)) from None


def _execute_statement(stmt: Statement, binding: _Scope) -> Any:
    page = pagehelper.consume() if stmt.element == "select" else None
    rendered = render_statement(stmt, binding)
    ctx = context.current()
    reading = stmt.element == "select"

    sql, values, params = rendered.named_sql, rendered.values, rendered.params
    jdbc = rendered.jdbc_sql
    text = rendered.raw_sql
    bound = rendered.bound_sql
    total = None
    page_num = 0
    if page is not None and page.needs_count:
        count_named = pagehelper.count_sql(rendered.named_sql)
        _guard(
            stmt,
            PARAM_NAME.sub("?", count_named),
            reading=True,
            statement_id=f"{stmt.namespace}.{stmt.id}_COUNT",
        )
        result = _run(
            stmt,
            count_named,
            params,
            ctx,
            reading=True,
            log=PARAM_NAME.sub("?", count_named),
            values=values,
            statement_id="defaultParameterMap",  # PageHelper's count statement keeps the default map
        )
        total = int(_scalar(result) or 0)
    if page is not None:
        page_num = pagehelper.clamp_page_num(total, page) if total is not None else max(page.page_num, 1)
        if page.order_by:
            sql = f"{sql} order by {page.order_by}"
            jdbc = f"{jdbc} order by {page.order_by}"
            text = f"{text} order by {page.order_by}"
            bound = f"{bound} order by {page.order_by}"
        if page.needs_limit:
            if page.page_size <= 0:  # LIMIT 0: the count ran, the page answers nothing
                sql = jdbc = text = f"{sql} LIMIT 0"
                bound = f"{bound} LIMIT 0"
            else:
                offset = (page_num - 1) * page.page_size
                sql += LIMIT_SUFFIX
                jdbc += " LIMIT ?,?"
                text += " LIMIT ?,?"
                bound += " LIMIT ?,?"
                values = values + (offset, page.page_size)
                params = {**params, "pv_offset": offset, "pv_size": page.page_size}

    _guard(stmt, bound, reading=reading)
    result = _run(stmt, sql, params, ctx, reading=reading, log=jdbc, values=values, text=text)

    if stmt.element != "select":
        _write_generated_key(stmt, binding, result)
        return result.rowcount

    mapped = map_rows(result.rows, stmt, result.columns)
    kind = _return_kind(stmt)
    if kind == "one":
        return mapped[0] if mapped else None
    if kind == "int":
        return mapped[0] if mapped else 0
    if kind == "bool":
        return bool(mapped[0]) if mapped else False
    if kind == "none":
        return None
    if page is not None and page.needs_count:
        pages = max(1, -(-total // page.page_size)) if page.page_size else 0
        return Page(mapped, total=total, pages=pages, page_num=page_num, page_size=page.page_size)
    return Page(mapped)


def _run(
    stmt: Statement,
    sql: str,
    params: dict[str, Any],
    ctx: Any,
    *,
    reading: bool,
    log: str,
    values: tuple,
    text: str | None = None,
    statement_id: str | None = None,
) -> db.Result:
    """Run one rendered statement.  A failure comes out as the exception the Java backend reports
    for it (``sql_errors``): the SQL it quotes is MyBatis's own text, ``text``."""
    try:
        result = db.execute(sql, params)
    except db.SqlError as error:
        raise JavaError(
            *sql_errors.translate(
                stmt, text if text is not None else log, error, reading=reading, statement_id=statement_id
            )
        ) from None
    if ctx is not None:
        ctx.statements.append((log, values))
    return result


def _guard(stmt: Statement, sql: str, *, reading: bool, statement_id: str | None = None) -> None:
    """Druid's wall filter looks at every statement the driver is about to prepare and throws
    before MySQL sees the ones it will not pass."""
    found = wall.violation(sql)
    if found is not None:
        druid_console.STATS.record_refusal(sql)
        raise JavaError(
            *sql_errors.wall_violation(stmt, sql, found, reading=reading, statement_id=statement_id)
        ) from None


def _scalar(result: db.Result) -> Any:
    if not result.rows:
        return None
    row = result.rows[0]
    return row[next(iter(row))]


def _write_generated_key(stmt: Statement, binding: _Scope, result: db.Result) -> None:
    if not stmt.use_generated_keys or not stmt.key_property or not result.lastrowid:
        return
    root = binding.root
    if isinstance(root, dict):
        root[stmt.key_property] = result.lastrowid
    else:
        setattr(root, stmt.key_property, result.lastrowid)


# ---------------------------------------------------------------- result mapping


_type_cache: dict[str, Any] = {}


def resolve_type(name: str) -> Any:
    """aliases.resolve, cached; a missing type name resolves to plain dicts."""
    if not name:
        return dict
    if name not in _type_cache:
        _type_cache[name] = aliases.resolve(name)
    return _type_cache[name]


def map_rows(
    rows: list[dict[str, Any]], stmt: Statement, types: dict[str, tuple[int, int, int]] | None = None
) -> list[Any]:
    """The statement's rows as the Java mapper returns them: through the result map, or through
    resultType (a bean, a Map, or one value read with the type's getter)."""
    columns = _Columns(rows[0] if rows else None, types or {})
    if stmt.result_map is not None:
        return _map_result_map(rows, stmt.result_map, columns)
    if stmt.result_type is None:
        return rows
    target = resolve_type(stmt.result_type)
    if isinstance(target, type) and issubclass(target, dict):
        return [_map_object(row, columns) for row in rows]
    if isinstance(target, type) and issubclass(target, aliases.JavaBean):
        return _auto_map(rows, target, columns)
    return [_first_cell(row, jdbc_types.getter_of(stmt.result_type), columns) for row in rows]


def _first_cell(row: dict[str, Any], getter: str | None, columns: _Columns) -> Any:
    """A resultType with a type handler (Long, int, Integer, String...): the first column, read
    with that type's getter."""
    if not row:
        return None
    label, value = next(iter(row.items()))
    if value is None or getter in (None, "getObject"):
        return value
    return jdbc_types.read(value, getter, columns.type_of(label))


def _map_object(row: dict[str, Any], columns: _Columns) -> dict[str, Any]:
    """A resultType Map: each column through getObject, as the driver's own classes, and without
    the null columns (callSettersOnNulls is off, so a null never reaches the setter)."""
    return {
        label: jdbc_types.read(value, "getObject", columns.type_of(label))
        for label, value in row.items()
        if value is not None
    }


def _auto_map(rows: list[dict[str, Any]], target: type, columns: _Columns) -> list[Any]:
    """A resultType bean: an inline result map with no mappings, so only auto-mapping; a row
    where nothing is found gives None."""
    out = []
    for row in rows:
        obj = target()
        out.append(obj if _auto_mapping(obj, row, frozenset(), frozenset(), columns) else None)
    return out


_CAMEL_WORD = re.compile(r"_([a-zA-Z0-9])")


def _to_camel(column: str) -> str:
    head, _, rest = column.partition("_")
    return head.lower() + _CAMEL_WORD.sub(lambda m: m.group(1).upper(), rest)


_settable_cache: dict[type, dict[str, Field]] = {}


def _settable_map(cls: type) -> dict[str, Field]:
    """The properties a result row may set on a bean: hasSetter plus a registered type handler
    for the property's type (a bean, a collection, Object or an array of them has none).  Keyed
    by the property name without underscores, in upper case, as Reflector looks names up."""
    found = _settable_cache.get(cls)
    if found is None:
        found = {}
        for field in cls.all_fields():
            if not field.derived and (
                jdbc_types.getter_of(field.java_type) is not None or _is_enum(field.java_type)
            ):
                found.setdefault(field.name.replace("_", "").upper(), field)
        _settable_cache[cls] = found
    return found


def _is_enum(java_type: str) -> bool:
    import enum

    try:
        return issubclass(aliases.resolve(java_type), enum.Enum)
    except (KeyError, ImportError, AttributeError, TypeError):
        return False


def _property(obj: Any, column: str) -> Field | str | None:
    """The property a column auto-maps to on obj: findProperty with mapUnderscoreToCamelCase,
    case-insensitive for a bean; the column name itself for a Map.  None when there is none."""
    if isinstance(obj, dict):
        return column
    if isinstance(obj, aliases.JavaBean):
        return _settable_map(type(obj)).get(column.replace("_", "").upper())
    name = _to_camel(column)
    return name if getattr(obj, name, _MISSING) is not _MISSING else None


class _Columns:
    """The result set's columns as MyBatis sees them: the labels upper-cased for the lookups, the
    first column of a label for the reads (ResultSet.getObject(name) reads the first), and each
    one's type as the driver reports it."""

    def __init__(self, row: dict[str, Any] | None, types: dict[str, tuple[int, int, int]]):
        self.labels: dict[str, str] = {}
        self.types: dict[str, jdbc_types.Column] = {}
        for label in row or ():
            self.labels.setdefault(label.upper(), label)
            self.types.setdefault(label.upper(), jdbc_types.Column(*types.get(label, (0, 0, 0))))

    def has(self, column: str) -> bool:
        return column.upper() in self.labels

    def get(self, row: dict[str, Any], column: str) -> Any:
        return row[self.labels[column.upper()]]

    def type_of(self, label: str) -> jdbc_types.Column:
        return self.types.get(label.upper(), jdbc_types.ANY)


def _store(obj: Any, prop: Field | str, value: Any, columns: _Columns, column: str) -> None:
    """MetaObject.setValue through the type handler of the property's type: the getter the
    property's Java type calls on the column.  A Map takes the column through getObject."""
    if isinstance(obj, dict):
        obj[prop] = jdbc_types.read(value, "getObject", columns.type_of(column))
        return
    if isinstance(prop, str):  # not a generated bean: no type to read by
        setattr(obj, prop, value)
        return
    setattr(obj, prop.name, _read(value, prop.java_type, columns.type_of(column)))


def _read(value: Any, java_type: str, column: jdbc_types.Column) -> Any:
    """One cell read as a property (or resultType) of this Java type would read it."""
    getter = jdbc_types.getter_of(java_type)
    if getter is None:  # an enum: EnumTypeHandler reads the name and looks the constant up
        klass = aliases.resolve(java_type)
        name = jdbc_types.read(value, "getString", column)
        if not hasattr(klass, name):
            raise JavaError(
                f"No enum constant {klass.__java_name__}.{name}", "java.lang.IllegalArgumentException"
            )
        return getattr(klass, name)
    return value if getter == "getObject" else jdbc_types.read(value, getter, column)


def _map_result_map(rows: list[dict[str, Any]], rmap: loader.ResultMap, columns: _Columns) -> list[Any]:
    """DefaultResultSetHandler.  A result map without nested maps gives one object per row.  With
    nested maps (handleRowValuesForNestedResultMap) the rows of one key are one object, and each
    nested key makes one nested object, linked into its parent the first time it is seen; a later
    row of the same key only adds nested objects.  A row where nothing is found gives None, and
    the list keeps it, as the Java list keeps null."""
    if not rmap.nested:
        return [_row_value(row, rmap, None, {}, columns) for row in rows]
    objects: dict[tuple, Any] = {}  # nestedResultObjects: combined key -> object
    roots: list[Any] = []
    for row in rows:
        key = _row_key(row, rmap, columns)
        partial = objects.get(key) if key is not None else None
        value = _row_value(row, rmap, key, objects, columns, partial)
        if partial is None:
            roots.append(value)
    return roots


def _row_value(
    row: dict[str, Any],
    rmap: loader.ResultMap,
    key: tuple | None,
    objects: dict[tuple, Any],
    columns: _Columns,
    partial: Any = None,
) -> Any:
    """getRowValue: on a known object only the nested mappings run again; a new one gets
    auto-mapping, then its explicit mappings (which win), then its nested mappings, and is None
    when no value was found (returnInstanceForEmptyRow is off)."""
    if partial is not None:
        _apply_nested(partial, row, rmap, key, objects, columns)
        return partial
    obj = _instantiate(rmap.type_name)
    found = _auto_mapping(obj, row, rmap.own_columns, rmap.own_properties, columns)
    found = _apply_mappings(obj, rmap, columns, row) or found
    found = _apply_nested(obj, row, rmap, key, objects, columns) or found
    value = obj if found else None
    if key is not None:
        objects[key] = value
    return value


def _auto_mapping(
    obj: Any,
    row: dict[str, Any],
    mapped_columns: frozenset[str],
    mapped_properties: frozenset[str],
    columns: _Columns,
) -> bool:
    """applyAutomaticMappings, with autoMappingBehavior=FULL: each column the result map does not
    map itself goes to the property of its name that can take it, unless the map maps that
    property already.  A null value sets nothing.  Returns whether a value was found."""
    found = False
    for label, value in row.items():
        upper = label.upper()
        if upper in mapped_columns:
            continue
        prop = _property(obj, label)
        if prop is None or (prop if isinstance(prop, str) else prop.name) in mapped_properties:
            continue  # a property the map maps itself is not auto-mapped, even when its column is absent
        if value is not None:
            found = True
            _store(obj, prop, value, columns, label)
    return found


def _apply_mappings(obj: Any, rmap: loader.ResultMap, columns: _Columns, row: dict[str, Any]) -> bool:
    """applyPropertyMappings: the result map's own <id> and <result> columns.  Null sets nothing."""
    found = False
    for _, prop, column in rmap.mappings:
        if prop is None or not columns.has(column):
            continue
        value = columns.get(row, column)
        if value is not None:
            found = True
            if prop in rmap.handlers:  # the handler reads the column before the property is set
                value = type_handlers.named(rmap.handlers[prop]).getNullableResult(value)
            _store(obj, _property_of(obj, prop), value, columns, column)
    return found


def _property_of(obj: Any, name: str) -> Field | str:
    if isinstance(obj, aliases.JavaBean):
        return _settable_map(type(obj)).get(name.replace("_", "").upper()) or next(
            (field for field in type(obj).all_fields() if field.name == name), name
        )
    return name


def _apply_nested(
    obj: Any,
    row: dict[str, Any],
    rmap: loader.ResultMap,
    key: tuple | None,
    objects: dict[tuple, Any],
    columns: _Columns,
) -> bool:
    """applyNestedResultMappings: the object of each nested map for this row, linked into obj
    when it is new.  The nested object is remembered by its key combined with the parent's, so
    the rows of one parent and one nested key share it."""
    found = False
    for prop, nested, tag in rmap.nested:
        nested_key = _row_key(row, nested, columns)
        combined = (nested_key, key) if nested_key is not None and key is not None else None
        partial = objects.get(combined) if combined is not None else None
        items = _collection_for(obj, prop, tag)
        value = _row_value(row, nested, combined, objects, columns, partial)
        if value is not None and partial is None:
            if items is not None:
                items.append(value)
            else:
                setattr(obj, prop, value)
            found = True
    return found


def _collection_for(obj: Any, prop: str, tag: str) -> list | None:
    """instantiateCollectionPropertyIfAppropriate: a <collection> property gets its list."""
    if tag != "collection":
        return None
    items = getattr(obj, prop, None)
    if items is None:
        items = []
        setattr(obj, prop, items)
    return items if isinstance(items, list) else None


def _row_key(row: dict[str, Any], rmap: loader.ResultMap, columns: _Columns) -> tuple | None:
    """createRowKey: the map's id, then each <id> column (or each mapped column when there is no
    <id>) with its value, skipping nulls.  None is CacheKey.NULL_CACHE_KEY: no row shares it."""
    key: tuple = (rmap.id,)
    updates: list[Any] = []
    for column in rmap.key_columns:
        if not columns.has(column):
            continue
        value = columns.get(row, column)
        if value is not None:
            updates += [column, value]
    return (key, *updates) if updates else None


def _instantiate(type_name: str) -> Any:
    return resolve_type(type_name)()


# ---------------------------------------------------------------- Java mapper interfaces


_INTERFACE_CACHE: dict[str, dict[str, str]] = {}
_JAVA_INDEX: dict[str, list[Path]] | None = None
_METHOD_RE = re.compile(
    r"^\s*(?:default\s+)?(?:public\s+|protected\s+|private\s+|static\s+|abstract\s+)*"
    r"([\w.<>\[\], ]+?)\s+(\w+)\s*\(",
    re.MULTILINE,
)
_PARAM_RE = re.compile(r'@Param\("([^"]+)"\)')
_END_RE = re.compile(r"\s*(?:throws\s+[\w.,\s]+)?;")
_KINDS = frozenset({"one", "list", "int", "bool", "none"})


def _java_index() -> dict[str, list[Path]]:
    global _JAVA_INDEX
    if _JAVA_INDEX is None:
        _JAVA_INDEX = {}
        if SPRINGBOOT_ROOT.exists():
            for file in SPRINGBOOT_ROOT.rglob("*.java"):
                _JAVA_INDEX.setdefault(file.stem, []).append(file)
    return _JAVA_INDEX


def _interface_file(namespace: str) -> Path | None:
    parts = namespace.split(".")
    candidates = _java_index().get(parts[-1], [])
    for file in candidates:
        if tuple(file.parts[-len(parts) : -1]) == tuple(parts[:-1]):
            return file
    return candidates[0] if candidates else None


def _signatures(text: str):
    """(return type, name, parameter text) of every abstract method: the parameter list is read to
    its closing parenthesis, so ``@Param("x") Type x`` parameters are kept."""
    for match in _METHOD_RE.finditer(text):
        depth, end = 1, match.end()
        while end < len(text) and depth:
            depth += {"(": 1, ")": -1}.get(text[end], 0)
            end += 1
        if _END_RE.match(text, end):  # a declaration; a default method has a body instead
            yield match.group(1), match.group(2), text[match.end() : end - 1]


def _parse_interface(namespace: str) -> dict[str, str]:
    if namespace in _INTERFACE_CACHE:
        return _INTERFACE_CACHE[namespace]
    kinds: dict[str, str] = {}
    file = _interface_file(namespace)
    if file is not None:
        text = file.read_text(encoding="utf-8", errors="replace")
        for signature, name, params in _signatures(text):
            tokens = re.findall(r"[\w.<>\[\]]+", signature)
            if not tokens:
                continue
            return_type = tokens[-1]
            # MyBatis answers a T[] return from selectList and converts the rows (MapperMethod
            # .executeForMany), so an array is the list kind too: selectRuleScriptIdArray is one
            if return_type.startswith(("List<", "java.util.List<")) or return_type.endswith("[]"):
                kinds[name] = "list"
            elif return_type in ("void", "Void"):
                kinds[name] = "none"
            elif return_type in ("boolean", "Boolean"):
                kinds[name] = "bool"
            elif return_type in ("int", "Integer", "long", "Long"):
                kinds[name] = "int"
            else:
                kinds[name] = "one"
            kinds[f"_params:{name}"] = _PARAM_RE.findall(params)
    for name, kind in _generated_returns(namespace).items():
        kinds.setdefault(name, kind)
    _INTERFACE_CACHE[namespace] = kinds
    return kinds


def _generated_returns(namespace: str) -> dict[str, str]:
    """RETURNS of a generated mapper: the code generator renders a mapper's statements as XML
    and, having no Java interface to read, what each returns as ``<Class>_mapper.py`` beside the
    port's own modules.  A hand-written mapper has no such module."""
    from fastbee.app.aliases import module_for

    dotted = module_for(namespace)
    try:
        module = importlib.import_module(dotted)
    except ModuleNotFoundError as error:
        # the mapper module or a package of it is what is missing; anything else is a module it imports
        if not dotted.startswith(error.name or ""):
            raise
        return {}
    returns = getattr(module, "RETURNS", None)
    return {name: kind for name, kind in (returns or {}).items() if kind in _KINDS}


def _param_names(namespace: str, id: str) -> list[str]:
    return list(_parse_interface(namespace).get(f"_params:{id}") or [])


def _return_kind(stmt: Statement) -> str:
    kind = _parse_interface(stmt.namespace).get(stmt.id)
    if kind is None:
        return "list" if stmt.element == "select" else "int"
    if stmt.element != "select" and kind not in ("int", "bool", "none"):
        return "int"
    return kind
