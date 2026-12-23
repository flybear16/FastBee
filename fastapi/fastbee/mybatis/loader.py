"""Read every mapper XML under ``fastbee/mapper_xml`` once into statement trees.

Strictness comes from MyBatis itself: the framework parses a mapper file when it
registers it and refuses to start on anything it does not understand. Here the
same rule applies to the supported tag set (``if`` ``choose`` ``when``
``otherwise`` ``trim`` ``where`` ``set`` ``foreach`` ``bind`` ``sql`` ``include``
``resultMap`` ``id`` ``result`` ``association`` ``collection``): anything else
fails the load with the file and line. ``<include refid>`` resolves inside the
same namespace (``namespace.refid`` also accepted), every ``test`` expression is
compiled at load (per MyBatis's own behavior, so requests never hit a compile
error), and every ``${...}`` must name a parameter property.

Parsing uses expat directly so each element keeps its line number for the error
messages, and CDATA sections arrive as ordinary character data.
"""

from __future__ import annotations

import copy
import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.parsers import expat

from fastbee.mybatis import ognl

MAPPER_ROOT = Path(__file__).resolve().parents[1] / "mapper_xml"

STATEMENT_TAGS = {"select", "insert", "update", "delete"}
DYNAMIC_TAGS = {"if", "choose", "when", "otherwise", "trim", "where", "set", "foreach", "bind"}
RESULT_TAGS = {"id", "result", "association", "collection"}
MAPPER_TAGS = STATEMENT_TAGS | DYNAMIC_TAGS | {"sql", "include", "resultMap"}
TEXT = "#text"  # a text node an <include> spliced in, neither element nor statement text

PROPERTY_PATH = re.compile(r"[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*\Z")
SPLICE_TOKEN = re.compile(r"\$\{([^}]*)\}")


class LoadError(Exception):
    """A mapper file this engine cannot load. The process refuses to start."""


@dataclass
class Node:
    """One XML element of a statement body, with the text around its children.

    ``text`` is the character data between the open tag and the first child,
    ``tail`` the data between this element and the next sibling. ``parts`` holds
    the load-validated ``${property}`` split of ``text``; ``test`` holds the
    compiled ``test`` (``bind``: ``value``) expression.
    """

    tag: str
    attrs: dict[str, Any] = field(default_factory=dict)
    children: list[Node] = field(default_factory=list)
    text: str = ""
    tail: str = ""
    line: int = 0
    parts: list[tuple[str, str]] = field(default_factory=list)  # ("raw", s) | ("splice", path)
    tail_parts: list[tuple[str, str]] = field(default_factory=list)
    compiled: Callable | None = None

    def walk(self):
        yield self
        for child in self.children:
            yield from child.walk()


@dataclass
class ResultMap:
    id: str
    type_name: str
    mappings: list[tuple[str, str, str]] = field(default_factory=list)  # (id|result, property, column)
    nested: list[tuple[str, ResultMap, str]] = field(default_factory=list)  # (property, map, tag)
    nested_refs: list[tuple[str, str, str, int]] = field(default_factory=list)  # deferred references
    key_columns: list[str] = field(default_factory=list)  # <id> columns, else every mapped column
    own_columns: frozenset[str] = frozenset()  # this map's <id>/<result> columns, upper-cased (mappedColumns)
    own_properties: frozenset[str] = frozenset()  # ... and their properties, nested ones included
    handlers: dict[str, str] = field(
        default_factory=dict
    )  # property -> the typeHandler class of its <id>/<result>
    linked: bool = False

    def finalize(self) -> None:
        self.own_columns = frozenset(column.upper() for _, _, column in self.mappings)
        self.own_properties = frozenset(prop for _, prop, _ in self.mappings) | {
            prop for prop, _, _ in self.nested
        }
        for _, nested, _ in self.nested:
            nested.finalize()
        id_columns = [column for kind, _, column in self.mappings if kind == "id"]
        self.key_columns = id_columns or [column for _, _, column in self.mappings]


@dataclass
class Statement:
    namespace: str
    id: str
    element: str  # select | insert | update | delete
    node: Node
    file: str
    line: int
    result_map: ResultMap | None = None
    result_type: str | None = None
    use_generated_keys: bool = False
    key_property: str | None = None


class Namespace:
    def __init__(self, name: str):
        self.name = name
        self.statements: dict[str, Statement] = {}
        self.fragments: dict[str, Node] = {}
        self.result_maps: dict[str, ResultMap] = {}


_lock = threading.Lock()
_namespaces: dict[str, Namespace] = {}


def statement(namespace: str, id: str) -> Statement:
    load_all()
    stmt = _namespaces.get(namespace, Namespace(namespace)).statements.get(id)
    if stmt is None:
        raise LoadError(f"no statement {namespace}.{id}")
    return stmt


def all_statements() -> list[Statement]:
    load_all()
    return [stmt for ns in _namespaces.values() for stmt in ns.statements.values()]


def load_all() -> dict[str, Namespace]:
    if _namespaces:
        return _namespaces
    with _lock:
        if _namespaces:
            return _namespaces
        # First pass parses every file so cross-namespace resultMap/include
        # references resolve; the second expands includes and compiles tests.
        parsed: list[tuple[Path, Node]] = []
        for file in sorted(MAPPER_ROOT.rglob("*.xml")):
            parsed.append(_parse_file(file))
        for file, root in parsed:
            _register_statements(file, root)
        return _namespaces


def reset() -> None:
    """Reload from disk; used when the mapper root moves (tests)."""
    with _lock:
        _namespaces.clear()


# ---------------------------------------------------------------- XML parsing


def _parse_file(file: Path) -> tuple[Path, Node]:
    parser = expat.ParserCreate()
    stack: list[Node] = []
    root: list[Node] = []

    def start(tag: str, attrs: dict[str, str]) -> None:
        node = Node(tag, dict(attrs), line=parser.CurrentLineNumber)
        if stack:
            stack[-1].children.append(node)
        else:
            root.append(node)
        stack.append(node)

    def characters(data: str) -> None:
        if not stack:
            return
        current = stack[-1]
        if current.children:
            current.children[-1].tail += data
        else:
            current.text += data

    parser.StartElementHandler = start
    parser.EndElementHandler = lambda tag: stack.pop()
    parser.CharacterDataHandler = characters
    try:
        parser.Parse(file.read_bytes(), True)
    except expat.ExpatError as error:
        raise LoadError(f"{_where(file, parser.CurrentLineNumber)}: XML parse error: {error}") from error
    if not root or root[0].tag != "mapper":
        raise LoadError(f"{file}: root element must be <mapper>")
    return file, root[0]


# ---------------------------------------------------------------- registration


def _register_statements(file: Path, root: Node) -> None:
    namespace = root.attrs.get("namespace")
    if not namespace:
        raise LoadError(f"{_where(file, root.line)}: <mapper> needs a namespace")
    ns = _namespaces.setdefault(namespace, Namespace(namespace))
    statements: list[tuple[Node, str]] = []
    for child in root.children:
        where = _where(file, child.line)
        if child.tag in STATEMENT_TAGS:
            statements.append((child, where))
        elif child.tag == "sql":
            ns.fragments[child.attrs.get("id", "")] = child
        elif child.tag == "resultMap":
            _register_result_map(ns, child, file, where)
        else:
            raise LoadError(f"{where}: tag <{child.tag}> is not supported in a mapper")
    # MyBatis resolves references after parsing the whole file: a collection may
    # name a resultMap defined below it, a statement may include a late fragment.
    for rmap in ns.result_maps.values():
        _link_result_map(ns, rmap, file)
    for node, where in statements:
        _register_statement(ns, node, file, where)


def _register_statement(ns: Namespace, node: Node, file: Path, where: str) -> None:
    id = node.attrs.get("id")
    if not id:
        raise LoadError(f"{where}: <{node.tag}> needs an id")
    node.text, node.children = _expand_includes(node.text, node.children, ns, file)
    _check_body(node, file)
    stmt = Statement(ns.name, id, node.tag, node, str(file), node.line)
    stmt.result_type = node.attrs.get("resultType")
    stmt.use_generated_keys = node.attrs.get("useGeneratedKeys", "").lower() == "true"
    stmt.key_property = node.attrs.get("keyProperty")
    ref = node.attrs.get("resultMap")
    if ref:
        stmt.result_map = _find_result_map(ns, ref, file, node.line)
    if id in ns.statements:
        raise LoadError(f"{where}: duplicate statement {ns.name}.{id}")
    ns.statements[id] = stmt


def _register_result_map(ns: Namespace, node: Node, file: Path, where: str) -> None:
    id = node.attrs.get("id")
    if not id or not node.attrs.get("type"):
        raise LoadError(f"{where}: <resultMap> needs id and type")
    if id in ns.result_maps:
        raise LoadError(f"{where}: duplicate resultMap `{id}`")
    rmap = ResultMap(id=id, type_name=node.attrs["type"])
    for child in node.children:
        child_where = _where(file, child.line)
        if child.tag in ("id", "result"):
            if not child.attrs.get("property") or not child.attrs.get("column"):
                raise LoadError(f"{child_where}: <{child.tag}> needs property and column")
            rmap.mappings.append((child.tag, child.attrs["property"], child.attrs["column"]))
            if child.attrs.get("typeHandler"):
                rmap.handlers[child.attrs["property"]] = child.attrs["typeHandler"]
        elif child.tag in ("association", "collection"):
            if not child.attrs.get("property") or not child.attrs.get("resultMap"):
                raise LoadError(f"{child_where}: <{child.tag}> needs property and resultMap")
            rmap.nested_refs.append(
                (child.attrs["property"], child.attrs["resultMap"], child.tag, child.line)
            )
        else:
            raise LoadError(f"{child_where}: tag <{child.tag}> is not supported inside a resultMap")
    ns.result_maps[id] = rmap


def _link_result_map(ns: Namespace, rmap: ResultMap, file: Path) -> None:
    """Resolve the deferred association/collection references depth first (a
    collection may nest a map that itself nests another), then finalize."""
    if rmap.linked:
        return
    rmap.linked = True
    for prop, ref, tag, line in rmap.nested_refs:
        nested = _find_result_map(ns, ref, file, line)
        _link_result_map(ns, nested, file)
        rmap.nested.append((prop, nested, tag))
    rmap.nested_refs = []
    rmap.finalize()


def _find_result_map(ns: Namespace, ref: str, file: Path, line: int) -> ResultMap:
    other_ns, _, local = ref.rpartition(".")
    holder = _namespaces.get(other_ns) if other_ns else ns
    rmap = holder.result_maps.get(local) if holder else None
    if rmap is None:
        raise LoadError(f"{_where(file, line)}: unknown resultMap reference `{ref}`")
    return rmap


# ---------------------------------------------------------------- include expansion


def _expand_includes(text: str, children: list[Node], ns: Namespace, file: Path) -> tuple[str, list[Node]]:
    """Replace <include refid> with a copy of the referenced <sql> content."""
    out: list[Node] = []
    for child in children:
        if child.tag != "include":
            child.text, child.children = _expand_includes(child.text, child.children, ns, file)
            out.append(child)
            continue
        refid = child.attrs.get("refid", "")
        other_ns, _, local = refid.rpartition(".")
        holder = _namespaces.get(other_ns) if other_ns else ns
        fragment = holder.fragments.get(local) if holder else None
        if fragment is None:
            raise LoadError(f"{_where(file, child.line)}: unknown <include refid=`{refid}`>")
        # Deep-copy the fragment content: one fragment can be included many times
        # and each expansion carries its own surrounding text and tails.  MyBatis splices the
        # fragment's nodes in as siblings without merging text nodes, so its text is a text node
        # of its own: DynamicContext joins it with a space on either side.
        frag_text, frag_children = _expand_includes(fragment.text, copy.deepcopy(fragment.children), ns, file)
        out.append(Node(TEXT, text=frag_text, tail="" if frag_children else child.tail, line=child.line))
        if frag_children:
            frag_children[-1].tail += child.tail
            out.extend(frag_children)
    return text, out


# ---------------------------------------------------------------- load-time checks


def _check_body(node: Node, file: Path) -> None:
    """Tags outside the supported set, un-compilable tests and non-property ${}
    all fail here, with the file and line."""
    for child in node.walk():
        if child is node:
            continue
        where = _where(file, child.line)
        if child.tag == TEXT:
            child.parts = _validate_splices(child.text, where)
            child.tail_parts = _validate_splices(child.tail, where)
            continue
        if child.tag not in DYNAMIC_TAGS:
            raise LoadError(f"{where}: tag <{child.tag}> is not supported inside a statement")
        if child.tag in ("if", "when", "bind"):
            attribute = "value" if child.tag == "bind" else "test"
            try:
                child.compiled = ognl.compile_expr(child.attrs.get(attribute, ""), where)
            except ognl.CompileError as error:
                raise LoadError(str(error)) from error
        child.parts = _validate_splices(child.text, where)
        child.tail_parts = _validate_splices(child.tail, where)
    node.parts = _validate_splices(node.text, _where(file, node.line))


def _validate_splices(text: str, where: str) -> list[tuple[str, str]]:
    parts: list[tuple[str, str]] = []
    pos = 0
    for match in SPLICE_TOKEN.finditer(text):
        if match.start() > pos:
            parts.append(("raw", text[pos : match.start()]))
        expression = match.group(1)
        if not PROPERTY_PATH.match(expression):
            raise LoadError(f"{where}: ${{{expression}}} must name a parameter property")
        parts.append(("splice", expression))
        pos = match.end()
    if pos < len(text):
        parts.append(("raw", text[pos:]))
    return parts


def _where(file: Path, line: int) -> str:
    return f"{file}:{line}"
