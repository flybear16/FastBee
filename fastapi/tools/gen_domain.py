#!/usr/bin/env python3
"""Generate the Python replica of every Java bean under fastbee/app/.

Reads the Java sources of springboot/, parses them with tree-sitter-java and
writes one module per top-level class into the ``fastbee/app`` package,
mirroring the Java package path (``fastbee.app.aliases.module_for``).  Every
class becomes a ``fastbee.web.jackson.JavaBean`` whose ``__fields__``
reproduce Jackson's property order and inclusion rules, so
``fastbee.web.jackson.dumps`` writes the bytes the Spring Boot backend writes.

Scope:
  1. classes (and their nested classes/enums) whose package has a ``domain``,
     ``entity``, ``vo``, ``dto``, ``model`` or ``bo`` segment,
  2. every class named as ``resultType``/``parameterType``/``javaType`` in
     ``fastbee/mapper_xml/**/*.xml``,
  3. every non-JDK type named as a controller parameter type in
     ``docs/inventory/endpoints.json``,
  plus the ancestor classes those need.  Interfaces are skipped, abstract
  classes are generated as base classes, and the hand-written
  ``com.fastbee.common.core.domain.BaseEntity`` is left alone.

Getter-only properties are translated by a small expression engine; a getter
the engine cannot translate aborts generation with file and line instead of
emitting wrong code.  The JVM monitor getters have no mechanical translation,
so they are emitted from explicit templates recorded below.

Usage (from the fastapi/ project dir):
    uv run tools/gen_domain.py
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from dataclasses import field as dc_field
from pathlib import Path

import tree_sitter_java
from tree_sitter import Language, Parser

from fastbee.app.aliases import module_for

ROOT = Path(__file__).resolve().parents[1]
SPRING = Path("/home/east/ws2026/FastBee/springboot")
BASE_ENTITY = "com.fastbee.common.core.domain.BaseEntity"
SEGMENTS = {"domain", "entity", "vo", "dto", "model", "bo"}
MAX_INT = 2147483647

PARSER = Parser(Language(tree_sitter_java.language()))

# getDeclaredMethods() order is not source order.  The monitor getters serialize in
# the order recorded in docs/baseline/authed.json (GET /monitor/server) and a generator
# column's in the order of GET /tool/gen/list with a table imported; all other getter-only
# properties follow source declaration order.
GETTER_ORDER_OVERRIDES: dict[str, list[str]] = {
    "com.fastbee.framework.web.domain.server.Jvm": [
        "startTime",
        "usage",
        "inputArgs",
        "runTime",
        "used",
        "name",
    ],
    "com.fastbee.generator.domain.GenTableColumn": [
        "list",
        "pk",
        "insert",
        "edit",
        "usableColumn",
        "superColumn",
        "required",
        "increment",
        "query",
        "capJavaField",
    ],
}


class TranslateError(Exception):
    """A getter or default that cannot be translated faithfully."""


# ---------------------------------------------------------------- tree-sitter helpers


def text(node) -> str:
    return node.text.decode("utf-8")


def simple_name(fqcn: str) -> str:
    """The Java simple name of a possibly nested class: ...Device$DataType -> DataType."""
    return fqcn.rsplit(".", 1)[-1].rsplit("$", 1)[-1]


def imports_of(java_path: str) -> tuple[dict[str, str], frozenset[str]]:
    """A source file's imports: the single-type ones as simple name -> dotted type name, and
    the packages of the star imports."""
    source = Path(java_path).read_text(encoding="utf-8")
    singles = {
        name: f"{prefix}.{name}"
        for prefix, name in re.findall(r"^import\s+([\w.]+)\.(\w+);\s*$", source, re.M)
    }
    return singles, frozenset(re.findall(r"^import\s+([\w.]+)\.\*;\s*$", source, re.M))


def qualify(java_type: str, info: ClassInfo, repo: Repo) -> str:
    """The type with every simple class name that names more than one class in the source tree
    replaced by the class javac picks here, in its order: a type nested in this class or in an
    enclosing one, a single-type import, a top-level type of this package, a star import."""
    enclosing = ["$".join(info.fqcn.split("$")[:n]) for n in range(1, len(info.fqcn.split("$")) + 1)]

    def replace(match: re.Match) -> str:
        name = match.group(0)
        targets = repo.by_simple.get(name, [])
        if len(targets) < 2:
            return name
        nested = [t for t in targets if "$" in t and t.rsplit("$", 1)[0] in enclosing]
        imported = [t for t in targets if t.replace("$", ".") == info.imports.get(name)]
        package = [t for t in targets if "$" not in t and t.rsplit(".", 1)[0] == info.package]
        starred = [t for t in targets if "$" not in t and t.rsplit(".", 1)[0] in info.star_imports]
        found = nested or imported or package or starred
        if len(found) != 1:
            raise TranslateError(
                f"{info.java_path}: cannot resolve type {name!r} in {java_type!r}: {targets}"
            )
        return found[0]

    return re.sub(r"\b[A-Za-z_]\w*\b", replace, java_type)


def modifiers_of(node):
    """The modifiers child of a declaration (a grammar field on types/methods, a plain child on fields)."""
    mods = node.child_by_field_name("modifiers")
    if mods is None:
        mods = next((c for c in node.children if c.type == "modifiers"), None)
    return mods


def modifiers_text(node) -> str:
    mods = modifiers_of(node)
    return text(mods) if mods is not None else ""


def annotations_of(node) -> dict:
    """Annotations of a declaration as {simple-name: text-of-argument-list-or-None}."""
    out: dict[str, str | None] = {}
    mods = modifiers_of(node)
    if mods is None:
        return out
    for child in mods.children:
        if child.type not in ("annotation", "marker_annotation"):
            continue
        name = text(child.child_by_field_name("name")).split(".")[-1]
        args = next((c for c in child.children if c.type == "annotation_argument_list"), None)
        out[name] = text(args) if args is not None else None
    return out


def annotation_arg(args: str | None, key: str) -> str | None:
    """The raw text of one annotation element: pattern="yyyy" -> '"yyyy"'."""
    if not args:
        return None
    args = args.strip()
    if args.startswith("(") and args.endswith(")"):
        args = args[1:-1]
    match = re.search(rf"\b{key}\s*=\s*", args)
    if match is None:
        return None
    depth, start = 0, match.end()
    for i, ch in enumerate(args[start:], start):
        if ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            return args[start:i].strip()
    return args[start:].strip()


PRIMITIVE_TYPES = {"boolean", "int", "long", "short", "byte", "char", "double", "float"}
SCALAR_WRAPPER_TYPES = {"Boolean", "Integer", "Long", "Short", "Byte", "Double", "Float"}


def include_of(args: str | None) -> str:
    """The include= value text of @JsonInclude, as the Jackson name."""
    if not args:
        return "always"
    return {"NON_NULL": "non_null", "NON_EMPTY": "non_empty"}.get(
        args.strip().strip("()").split(".")[-1].strip(), "always"
    )


def unquote(value: str | None) -> str | None:
    return value.strip('"') if value else None


def property_name(method: str) -> str | None:
    """Jackson's property name of a get*/is* method: every leading capital comes out lower case
    (BeanUtil.legacyManglePropertyName), so getProductName is productName and getPTZType ptztype."""
    for prefix in ("get", "is"):
        if method.startswith(prefix) and len(method) > len(prefix) and method[len(prefix)].isupper():
            rest = method[len(prefix) :]
            lowered = ""
            for char in rest:
                if char == char.lower():
                    break
                lowered += char.lower()
            return lowered + rest[len(lowered) :]
    return None


CONSTRAINTS = {
    "Xss",
    "NotBlank",
    "NotNull",
    "NotEmpty",
    "Size",
    "Min",
    "Max",
    "Email",
    "Pattern",
    "Length",
    "Positive",
    "PositiveOrZero",
    "Negative",
    "NegativeOrZero",
    "Digits",
}


def constraint_of(name: str, args: str | None) -> dict:
    """The arguments of a Bean Validation constraint: its message (a string literal) and each
    bound it names, as Python values."""
    out = {}
    for key in ("message", "min", "max", "value", "regexp"):
        raw = annotation_arg(args, key)
        if raw is None:
            continue
        source = literal(raw.strip().rstrip("Ll")) if key != "regexp" else repr(raw.strip()[1:-1])
        if source is not None:
            out[key] = ast.literal_eval(source)
    return out


def constraints_of(info: "ClassInfo") -> list[tuple[str, list[tuple[str, dict]]]]:
    """Bean Validation on one class: for each constrained field and each constrained getter (a
    get*/is* method without parameters), the property name and its constraints in annotation
    order."""
    out = []
    body = info.node.child_by_field_name("body")
    for member in body.children if body else []:
        if member.type == "field_declaration":
            if "static" in modifiers_text(member).split():
                continue
            names = [
                text(d.child_by_field_name("name"))
                for d in member.children
                if d.type == "variable_declarator"
            ]
            prop = None
        elif member.type == "method_declaration":
            params_node = member.child_by_field_name("parameters")
            if params_node is not None and any(c.type == "formal_parameter" for c in params_node.children):
                continue
            names = None
            prop = property_name(text(member.child_by_field_name("name")))
        else:
            continue
        anns = [(n, constraint_of(n, a)) for n, a in annotations_of(member).items() if n in CONSTRAINTS]
        if anns:
            out += [(name, anns) for name in (names if names is not None else [prop])]
    return out


def first_javadoc_sentence(field_node) -> str | None:
    """The first sentence of the Javadoc block above a declaration."""
    prev = field_node.prev_named_sibling
    while prev is not None and prev.type == "line_comment":
        prev = prev.prev_named_sibling
    if prev is None or prev.type != "block_comment" or not text(prev).startswith("/**"):
        return None
    body = text(prev)[3:-2]
    lines = [line.strip().lstrip("*").strip().rstrip("*").strip() for line in body.splitlines()]
    doc = " ".join(line for line in lines if line)
    doc = re.split(r"\s+@\w", doc)[0]  # stop at the first @tag
    sentence = re.split(r"(?<=\.)\s|。", doc, maxsplit=1)[0].strip()
    return sentence or None


def literal(value: str) -> str | None:
    """A Java literal as Python source, or None when it is not a plain literal."""
    if value in ("true", "false"):
        return "True" if value == "true" else "False"
    if value == "null":
        return "None"
    if value.startswith(('"', "'")):
        return repr(value[1:-1])
    if re.fullmatch(r"-?\d+[Ll]?", value):
        return str(int(value.rstrip("Ll")))
    if re.fullmatch(r"-?(\d+\.\d*|\.\d+)([eE][-+]?\d+)?[fFdD]?|-?\d+[eE][-+]?\d+[fFdD]?", value):
        return value.rstrip("fFdD")
    if re.fullmatch(r"0[xX][0-9a-fA-F]+[Ll]?", value):
        return str(int(value.rstrip("Ll"), 16))
    return None


# ---------------------------------------------------------------- helpers emitted into modules


HELPER_SOURCES: dict[str, str] = {
    "_jtext": (
        "def _jtext(value):\n"
        '    """Java string concatenation: null becomes "null"."""\n'
        '    return "null" if value is None else str(value)'
    ),
    "_matches_any": (
        "def _matches_any(value, *options):\n"
        '    """StringUtils.equalsAnyIgnoreCase."""\n'
        "    return value is not None and value.lower() in tuple(option.lower() for option in options)"
    ),
    "_arith_mul": (
        "def _arith_mul(v1, v2):\n"
        '    """Arith.mul through BigDecimal."""\n'
        "    from fastbee.app.common.utils.arith import mul\n"
        "    return mul(v1, v2)"
    ),
    "_jdiv": (
        "def _jdiv(left, right):\n"
        '    """Java\'s /: whole numbers divide with truncation and ArithmeticException on zero,\n'
        '    anything else divides as IEEE doubles (NaN and infinity, never an exception)."""\n'
        "    import math\n"
        "    if isinstance(left, int) and isinstance(right, int) and not isinstance(left, bool) and not isinstance(right, bool):\n"
        "        from fastbee.web.errors import JavaError\n"
        "        if right == 0:\n"
        "            raise JavaError('/ by zero')\n"
        "        quotient = abs(left) // abs(right)\n"
        "        return quotient if (left < 0) == (right < 0) else -quotient\n"
        "    left, right = float(left), float(right)\n"
        "    if left != left:\n"
        "        return left\n"
        "    if right == 0:\n"
        "        return math.nan if left == 0 else math.copysign(math.inf, left * right)\n"
        "    return left / right\n"
    ),
    "_arith_div": (
        "def _arith_div(v1, v2, scale=10):\n"
        '    """Arith.div: BigDecimal division, HALF_UP at the given scale."""\n'
        "    from fastbee.app.common.utils.arith import div\n"
        "    return div(v1, v2, scale)"
    ),
    "_arith_round": (
        "def _arith_round(value, scale):\n"
        '    """Arith.round: BigDecimal HALF_UP to the given scale."""\n'
        "    from fastbee.app.common.utils.arith import round\n"
        "    return round(value, scale)"
    ),
    "_proc_start": (
        "def _proc_start():\n"
        '    """The server start time: the JVM start in Java, the process start here."""\n'
        "    import datetime as dt\n"
        "    try:\n"
        "        fields = open('/proc/self/stat', 'rb').read().rsplit(b')', 1)[1].split()\n"
        "        ticks = float(fields[19])\n"
        "        boot = float(open('/proc/stat', 'rb').read().split(b'btime')[1].split()[0])\n"
        "        return dt.datetime.fromtimestamp(boot + ticks / 100)\n"
        "    except (OSError, IndexError, ValueError):\n"
        "        return None"
    ),
    "_time_distance": (
        "def _time_distance(later, earlier):\n"
        '    """DateUtils.timeDistance: "X天X小时X分钟" between two moments."""\n'
        "    minutes = int((later - earlier).total_seconds() // 60)\n"
        '    return f"{minutes // 1440}天{minutes % 1440 // 60}小时{minutes % 60}分钟"'
    ),
}


JVM_NAME = """    # public String getName() { return ManagementFactory.getRuntimeMXBean().getVmName(); }
    # The Java value is the JVM's own name; this replica reports the runtime serving requests.
    @property
    def name(self):
        import platform

        return f"{platform.python_implementation()} {platform.machine()} VM"
"""

JVM_START = """    # public String getStartTime() { return DateUtils.parseDateToStr(YYYY_MM_DD_HH_MM_SS, getServerStartDate()); }
    @property
    def startTime(self):
        from fastbee.web.jackson import format_date

        start = _proc_start()
        return None if start is None else format_date(start, "yyyy-MM-dd HH:mm:ss")
"""

JVM_RUN = """    # public String getRunTime() { return DateUtils.timeDistance(DateUtils.getNowDate(), DateUtils.getServerStartDate()); }
    @property
    def runTime(self):
        import datetime as dt

        start = _proc_start()
        return None if start is None else _time_distance(dt.datetime.now(), start)
"""

JVM_ARGS = """    # public String getInputArgs() { return ManagementFactory.getRuntimeMXBean().getInputArguments().toString(); }
    # The Java value lists the options the JVM was started with; this replica lists the options the
    # interpreter was started with, and never the program's own arguments (they may carry secrets).
    @property
    def inputArgs(self):
        import re
        import sys

        options, pending = [], None  # pending: an option whose operand comes as the next argument
        for argument in getattr(sys, "orig_argv", sys.argv)[1:]:  # without the interpreter itself
            if pending is not None or re.fullmatch(r"-[XBISsEOPdvhqRu]|-[XWQ].+", argument):
                options.append(argument)
                pending = argument if argument in ("-X", "-W", "-Q") else None
                continue
            break  # the script or the program's arguments begin
        return str(options)
"""

NEXT_VALID_TIME = """    # public Date getNextValidTime() { if (StringUtils.isNotEmpty(cronExpression)) { return CronUtils.getNextExecution(cronExpression); } return null; }
    @property
    def nextValidTime(self):
        if not self.cronExpression:
            return None
        return CronUtils.getNextExecution(self.cronExpression)
"""

CHECKED_DATA = """    # checkError() raises ServiceException(msg, code) when the code is not 0.
    @property
    def checkedData(self):
        if not (self.code == 0):
            raise ServiceException(self.msg, self.code)  # ServiceException(code, msg): (msg, code) here
        return self.data
"""

# com.fastbee.framework.web.domain.Server: the two methods that are not accessors.  They read the
# host through OSHI and the runtime; the code is hand-written in server/server_info.py, which the
# generated class delegates to.
SERVER_METHODS = """
    def copyTo(self):
        # public void copyTo() throws Exception
        from fastbee.app.framework.web.domain.server.server_info import copy_to

        copy_to(self)

    def convertFileSize(self, size):
        # public String convertFileSize(long size)
        from fastbee.app.framework.web.domain.server.server_info import convert_file_size

        return convert_file_size(size)
"""
# com.fastbee.common.core.domain.R: the factories that build an answer.  Java picks the overload by
# the arguments; ok(data, msg) and fail(msg, data, code) cover them all.
R_METHODS = """
    SUCCESS = 200  # HttpStatus.SUCCESS
    FAIL = 500  # HttpStatus.ERROR

    @staticmethod
    def ok(data=None, msg="操作成功"):
        # R.ok(), R.ok(data), R.ok(data, msg)
        return R._restResult(data, R.SUCCESS, msg)

    @staticmethod
    def fail(msg=None, data=None, code=None):
        # R.fail(), R.fail(msg), R.fail(data), R.fail(data, msg), R.fail(code, msg)
        if code is not None:
            return R._restResult(None, code, msg)
        return R._restResult(data, R.FAIL, "操作失败" if msg is None else msg)

    @staticmethod
    def _restResult(data, code, msg):
        apiResult = R()
        apiResult.code = code
        apiResult.data = data
        apiResult.msg = msg
        return apiResult
"""
# class -> methods appended to its generated body (a class whose logic is not a getter)
CLASS_METHODS: dict[str, str] = {
    "com.fastbee.framework.web.domain.Server": SERVER_METHODS,
    "com.fastbee.common.core.domain.R": R_METHODS,
}

METHOD_OVERRIDES: dict[str, str] = {
    "com.fastbee.framework.web.domain.server.Jvm#name": JVM_NAME,
    "com.fastbee.framework.web.domain.server.Jvm#startTime": JVM_START,
    "com.fastbee.framework.web.domain.server.Jvm#runTime": JVM_RUN,
    "com.fastbee.framework.web.domain.server.Jvm#inputArgs": JVM_ARGS,
    "com.fastbee.quartz.domain.SysJob#nextValidTime": NEXT_VALID_TIME,
    "com.fastbee.iot.domain.DeviceJob#nextValidTime": NEXT_VALID_TIME,
    "com.fastbee.common.core.domain.CommonResult#checkedData": CHECKED_DATA,
}

CHECKED_DATA_IMPORTS = ("fastbee.web.errors", "ServiceException")
# (module, name) pairs that stand for one of the source's own imports: the ported ServiceException
# lives elsewhere than com.fastbee.common.exception
REPLACED_IMPORTS = {("fastbee.app.common.exception.service_exception", "ServiceException")}
EXTRA_IMPORTS: dict[str, tuple[tuple[str, str], ...]] = {
    "com.fastbee.common.core.domain.CommonResult#checkedData": (CHECKED_DATA_IMPORTS,),
}

OVERRIDE_HELPERS: dict[str, set[str]] = {
    "com.fastbee.framework.web.domain.server.Jvm#startTime": {"_proc_start"},
    "com.fastbee.framework.web.domain.server.Jvm#runTime": {"_proc_start", "_time_distance"},
}


# ---------------------------------------------------------------- model


@dataclass
class FieldInfo:
    name: str
    java_type: str
    default: str | None = None  # Python source; None means the Python default None
    annotations: dict = dc_field(default_factory=dict)
    json_name: str | None = None
    format: str | None = None
    include: str = "always"
    public: bool = False
    readable: bool = False
    property: bool = False  # a transformed getter exists: storage moves to _name
    excel: list = dc_field(default_factory=list)
    doc: str | None = None


class ModuleInfo:
    """Per-module feature flags (one module = one Java source file)."""

    def __init__(self, fqcn: str, java_path: str):
        self.fqcn = fqcn
        self.java_path = java_path
        self.helpers: set[str] = set()
        self.imports: set[tuple[str, str]] = set()  # (module, name)
        self.decimal_default = False
        self.needs_dt = False

    @property
    def module(self) -> str:
        return module_for(self.fqcn.split("$")[0])


class ClassInfo:
    def __init__(self, fqcn: str, kind: str, node, java_path: Path):
        self.fqcn = fqcn
        self.kind = kind  # class | enum
        self.node = node
        self.java_path = str(java_path)
        self.imports, self.star_imports = imports_of(self.java_path)
        self.simple = fqcn.split(".")[-1].split("$")[-1]
        self.package = fqcn.split("$")[0].rsplit(".", 1)[0]
        self.module = ModuleInfo(fqcn, self.java_path)
        self.superclass: str | None = None  # plain Java name
        self.modifiers = ""
        self.fields: list[FieldInfo] = []
        self.methods: list = []
        self.class_annotations: dict = {}
        self.helper_bodies: dict[str, object] = {}  # method name -> return-expression node
        self.helper_params: dict[str, str] = {}
        self.derived: list[dict] = []
        self.constants: dict[str, str] = {}
        self.constraints: list[tuple[str, list[tuple[str, dict]]]] = []

    def field_names(self, name: str) -> bool:
        return any(f.name.lower() == name.lower() for f in self.fields)

    @property
    def derived_names(self) -> set[str]:
        return {d["prop"] for d in self.derived}


class Repo:
    def __init__(self):
        self.classes: dict[str, ClassInfo] = {}
        self.by_simple: dict[str, list[str]] = {}
        self.enums: dict[str, list[str]] = {}  # fqcn -> constant names
        self.interfaces: set[str] = set()
        self.interface_nodes: dict[str, object] = {}
        self.interface_constants: dict[str, dict] = {}
        self.skipped: list[tuple[str, str]] = []

    def walk_types(self, node, path=()):
        for child in node.children:
            if child.type in ("class_declaration", "interface_declaration", "enum_declaration"):
                name = text(child.child_by_field_name("name"))
                yield child, path + (name,)
                body = child.child_by_field_name("body")
                if body is not None:
                    yield from self.walk_types(body, path + (name,))


def parse_repo() -> Repo:
    repo = Repo()
    for path in sorted(SPRING.rglob("*.java")):
        if "/target/" in path.as_posix():
            continue
        tree = PARSER.parse(path.read_bytes())
        package = ""
        for child in tree.root_node.children:
            if child.type == "package_declaration":
                package = next(
                    text(c) for c in child.children if c.type in ("scoped_identifier", "identifier")
                )
        for node, path_names in repo.walk_types(tree.root_node):
            kind = node.type.split("_")[0]
            top, nested = path_names[0], path_names[1:]
            fqcn = package + "." + top + ("$" + ".".join(nested) if nested else "")
            if kind == "interface":
                repo.interfaces.add(fqcn)
                repo.interface_nodes[fqcn] = node
                repo.by_simple.setdefault(fqcn.split(".")[-1].split("$")[-1], []).append(fqcn)
                continue
            if fqcn in repo.classes:
                continue
            info = ClassInfo(fqcn, kind, node, path)
            info.modifiers = modifiers_text(node)
            sup = node.child_by_field_name("superclass")
            if sup is not None:
                info.superclass = text(sup).removeprefix("extends ").split("<")[0].strip()
            repo.classes[fqcn] = info
            repo.by_simple.setdefault(info.simple, []).append(fqcn)
            if kind == "enum":
                body = node.child_by_field_name("body")
                repo.enums[fqcn] = [
                    text(c.child_by_field_name("name"))
                    for c in (body.children if body else [])
                    if c.type == "enum_constant"
                ]
    # static constants (for defaults and cross-class lookups; interface fields are implicitly
    # public static final, so every interface field counts)
    sources: dict[str, tuple[object, dict, bool]] = {
        fqcn: (info.node, info.constants, True) for fqcn, info in repo.classes.items()
    }
    sources.update(
        {
            fqcn: (node, repo.interface_constants.setdefault(fqcn, {}), False)
            for fqcn, node in repo.interface_nodes.items()
        }
    )
    for fqcn, (node, into, requires_static) in sources.items():
        body = node.child_by_field_name("body")
        for member in body.children if body else []:
            if member.type not in ("field_declaration", "constant_declaration"):
                continue
            mod_text = modifiers_text(member)
            if requires_static and ("static" not in mod_text.split() or "final" not in mod_text.split()):
                continue
            ftype = text(member.child_by_field_name("type"))
            for declarator in member.children:
                if declarator.type != "variable_declarator":
                    continue
                value = declarator.child_by_field_name("value")
                if value is None:
                    continue
                py = constant_value(text(value), ftype, into)
                if py is not None:
                    into[text(declarator.child_by_field_name("name"))] = py

    return repo


def constant_value(value: str, java_type: str, seen: dict) -> str | None:
    py = literal(value)
    if py is not None:
        return py
    if value == "Integer.MAX_VALUE":
        return str(MAX_INT)
    if value == "Integer.MIN_VALUE":
        return str(-MAX_INT - 1)
    if value == "Boolean.FALSE":
        return "False"
    if value == "Boolean.TRUE":
        return "True"
    match = re.fullmatch(r"BigDecimal\.valueOf\(\s*(-?\d+(?:\.\d+)?)\s*\)", value)
    if match:
        return f"Decimal({match.group(1)!r})"
    match = re.fullmatch(r"new\s+\w+\s*\(\s*(-?\d+)\s*,.*\)", value, re.DOTALL)
    if match:  # constants built from a record-like constructor, e.g. new ErrorCode(200, "...")
        return match.group(1)
    if re.fullmatch(r"[A-Z_0-9]+", value):
        return seen.get(value)
    return None


def default_source(value_node, info: ClassInfo, repo: Repo) -> str:
    """Python source for a field initializer default."""
    value = text(value_node)
    py = literal(value)
    if py is not None:
        return py
    if re.fullmatch(r"new\s+(ArrayList|LinkedList|CopyOnWriteArrayList)\s*(<[^>]*>)?\s*\(.*\)", value):
        return "list"
    if re.fullmatch(r"new\s+(HashMap|LinkedHashMap|TreeMap)\s*(<[^>]*>)?\s*\(.*\)", value):
        return "dict"
    for container in ("HashSet", "LinkedHashSet", "TreeSet"):
        if re.fullmatch(rf"new\s+{container}\s*(<[^>]*>)?\s*\(.*\)", value):
            info.module.imports.add(("fastbee.web.jackson", container))
            return f"{container}()"
    if value == "Integer.MAX_VALUE":
        return str(MAX_INT)
    if value == "Boolean.FALSE":
        return "False"
    if value == "Boolean.TRUE":
        return "True"
    match = re.fullmatch(r"BigDecimal\.valueOf\(\s*(-?\d+(?:\.\d+)?)\s*\)", value)
    if match:
        info.module.decimal_default = True
        return f"Decimal({match.group(1)!r})"
    match = re.fullmatch(r"new\s+([A-Z]\w*)\s*(<[^>]*>)?\s*\(\s*\)", value)
    if match:
        targets = repo.by_simple.get(match.group(1), [])
        if len(targets) == 1:
            target = targets[0]
            short = simple_name(target)
            if module_for(target.split("$")[0]) != info.module.module:
                info.module.imports.add((module_for(target.split("$")[0]), short))
            return short
        raise TranslateError(f"{info.java_path}: cannot resolve default type in {value!r}")
    if re.fullmatch(r"[A-Z_0-9]+", value) and value in info.constants:
        return info.constants[value]
    if value == "DateUtils.getNowDate()":  # evaluated per construction, like the Java initializer
        info.module.needs_dt = True
        return "dt.datetime.now"
    qualified = re.fullmatch(r"(\w+)\.([A-Z_0-9]+)", value)
    if qualified:
        targets = repo.by_simple.get(qualified.group(1), [])
        if len(targets) == 1:
            target = targets[0]
            constants = (
                repo.classes[target].constants
                if target in repo.classes
                else repo.interface_constants.get(target, {})
            )
            if qualified.group(2) in constants:
                return constants[qualified.group(2)]
    raise TranslateError(f"{info.java_path}: unsupported initializer {value!r}")


def constructor_defaults(info: ClassInfo, repo: Repo) -> dict[str, str]:
    """Assignments of the no-argument constructor, when it exists."""
    constructors = []
    body = info.node.child_by_field_name("body")
    for member in body.children if body else []:
        if member.type == "constructor_declaration":
            params = member.child_by_field_name("parameters")
            count = len([c for c in params.children if c.type == "formal_parameter"]) if params else 0
            constructors.append((count, member))
    if not constructors or min(count for count, _ in constructors) != 0:
        return {}
    noarg = next(member for count, member in constructors if count == 0)
    defaults: dict[str, str] = {}
    for statement in noarg.child_by_field_name("body").children:
        if statement.type != "expression_statement" or statement.children[0].type != "assignment_expression":
            continue
        assignment = statement.children[0]
        left, right = assignment.child_by_field_name("left"), assignment.child_by_field_name("right")
        if left is None or right is None:
            continue
        if left.type == "field_access":  # this.field = ...
            owner = left.child_by_field_name("object")
            field = left.child_by_field_name("field")
            if owner is None or text(owner) != "this" or field is None:
                continue
            left = field
        if left.type != "identifier":
            continue
        try:
            defaults[text(left)] = default_source(right, info, repo)
        except TranslateError:
            return {}  # keep pure field defaults rather than a half-translated constructor
    return defaults


# ---------------------------------------------------------------- expression translation


class Translator:
    """Java expression -> Python expression, for the getter bodies in scope."""

    def __init__(self, info: ClassInfo, repo: Repo, subs: dict[str, str]):
        self.info = info
        self.repo = repo
        self.subs = subs

    def expr(self, node, depth: int = 0) -> str:
        if depth > 12:
            raise TranslateError(f"{self.info.java_path}: expression nesting too deep")
        kind = node.type
        if kind in (
            "true",
            "false",
            "null_literal",
            "decimal_integer_literal",
            "hex_integer_literal",
            "decimal_floating_point_literal",
            "string_literal",
            "character_literal",
        ):
            py = literal(text(node))
            if py is None:
                raise TranslateError(f"{self.info.java_path}: literal {text(node)!r}")
            return py
        if kind == "parenthesized_expression":
            return self.expr(node.children[1], depth + 1)
        if kind == "identifier":
            return self.identifier(text(node))
        if kind == "field_access":
            owner = node.child_by_field_name("object")
            name = text(node.child_by_field_name("field"))
            if text(owner) == "this":
                if self.info.field_names(name):
                    return self.field_ref(name)
                raise TranslateError(f"{self.info.java_path}: unknown field this.{name}")
            return self.constant_ref(text(owner), name)
        if kind == "unary_expression":
            operand = node.child_by_field_name("argument") or node.children[-1]
            op = text(node.children[0])
            inner = self.expr(operand, depth + 1)
            if op == "!":
                return f"(not ({inner}))"
            if op == "-":
                return f"(-({inner}))"
            raise TranslateError(f"{self.info.java_path}: unary operator {op!r}")
        if kind == "binary_expression":
            return self.binary(node, depth)
        if kind == "ternary_expression":
            cond = self.expr(node.child_by_field_name("condition"), depth + 1)
            then = self.expr(node.child_by_field_name("consequence"), depth + 1)
            other = self.expr(node.child_by_field_name("alternative"), depth + 1)
            return f"(({then}) if ({cond}) else ({other}))"
        if kind == "method_invocation":
            return self.invocation(node, depth)
        raise TranslateError(f"{self.info.java_path}: unsupported expression {text(node)[:80]!r}")

    def field_ref(self, name: str) -> str:
        transformed = any(f.name == name and f.property for f in self.info.fields)
        return f"self._{name}" if transformed else f"self.{name}"

    def identifier(self, name: str) -> str:
        if name in self.subs:
            return self.subs[name]
        if self.info.field_names(name):
            return self.field_ref(name)
        if name in self.info.constants:
            return self.info.constants[name]
        targets = self.repo.by_simple.get(name, [])
        if len(targets) == 1 and self.repo.enums.get(targets[0]) is not None:
            return self.class_ref(targets[0])
        raise TranslateError(f"{self.info.java_path}: unknown identifier {name!r}")

    def constant_ref(self, owner: str, name: str) -> str:
        targets = self.repo.by_simple.get(owner.split(".")[-1], [])
        if len(targets) == 1:
            target = targets[0]
            constants = (
                self.repo.classes[target].constants
                if target in self.repo.classes
                else self.repo.interface_constants.get(target, {})
            )
            if name in constants:
                return constants[name]
            if self.repo.enums.get(target) is not None:
                return f"{self.class_ref(target)}.{name}"
        raise TranslateError(f"{self.info.java_path}: unknown constant {owner}.{name}")

    def class_ref(self, fqcn: str) -> str:
        short = simple_name(fqcn)
        if module_for(fqcn.split("$")[0]) != self.info.module.module:
            self.info.module.imports.add((module_for(fqcn.split("$")[0]), short))
        return short

    def binary(self, node, depth: int) -> str:
        op = text(node.child_by_field_name("operator"))
        left_node, right_node = node.children[0], node.children[2]
        left, right = self.expr(left_node, depth + 1), self.expr(right_node, depth + 1)
        if op == "&&":
            return f"(({left}) and ({right}))"
        if op == "||":
            return f"(({left}) or ({right}))"
        if op in ("==", "!="):
            if text(right_node) == "null":
                return f"(({left}) is {'not ' if op == '!=' else ''}None)"
            if text(left_node) == "null":
                return f"(({right}) is {'not ' if op == '!=' else ''}None)"
            return f"(({left}) {op} ({right}))"
        if op == "+":
            if literal(text(left_node)) is not None and literal(text(right_node)) is not None:
                return f"({left} + {right})"
            self.info.module.helpers.add("_jtext")
            return f"(_jtext({left}) + _jtext({right}))"
        if op == "/":
            if (
                re.fullmatch(r"-?\d+", text(left_node))
                and re.fullmatch(r"-?\d+", text(right_node))
                and int(text(right_node)) != 0
            ):
                first, second = int(text(left_node)), int(text(right_node))
                quotient = abs(first) // abs(second)  # Java truncates toward zero
                return str(quotient if (first < 0) == (second < 0) else -quotient)
            self.info.module.helpers.add("_jdiv")
            return f"_jdiv({left}, {right})"
        if op in ("-", "*", "%", "<", ">", "<=", ">="):
            return f"(({left}) {op} ({right}))"
        raise TranslateError(f"{self.info.java_path}: operator {op!r}")

    def invocation(self, node, depth: int) -> str:
        name = text(node.child_by_field_name("name"))
        args_node = node.child_by_field_name("arguments")
        args = (
            [
                self.expr(a, depth + 1)
                for a in args_node.children
                if a.type not in ("(", ")", ",") and "comment" not in a.type
            ]
            if args_node
            else []
        )
        owner_node = node.child_by_field_name("object")
        owner = text(owner_node) if owner_node is not None else None

        if owner in (None, "this"):
            if not args:
                prop = property_name(name)
                if prop is not None and (self.info.field_names(prop) or prop in self.info.derived_names):
                    return f"self.{prop}"
            if len(args) == 1 and name in self.info.helper_bodies:
                inner = Translator(
                    self.info, self.repo, {**self.subs, self.info.helper_params[name]: args[0]}
                )
                return inner.expr(self.info.helper_bodies[name], depth + 1)
            raise TranslateError(f"{self.info.java_path}: unsupported call {name}()")

        if owner == "Objects" and name == "equals" and len(args) == 2:
            return f"(({args[0]}) == ({args[1]}))"
        if owner == "StringUtils":
            if name == "equals" and len(args) == 2:
                return f"(({args[0]}) == ({args[1]}))"
            if name == "isEmpty" and len(args) == 1:
                return f"(not ({args[0]}))"
            if name == "isNotEmpty" and len(args) == 1:
                return f"bool({args[0]})"
            if name == "capitalize" and len(args) == 1:
                return f"(({args[0]})[:1].upper() + ({args[0]})[1:] if ({args[0]}) else ({args[0]}))"
            if name == "equalsAnyIgnoreCase" and args:
                self.info.module.helpers.add("_matches_any")
                return f"_matches_any({args[0]}, {', '.join(args[1:])})"
        if owner == "ObjectUtil" and name == "defaultIfNull" and len(args) == 2:
            return f"(({args[0]}) if ({args[0]}) is not None else ({args[1]}))"
        if owner == "Arith":
            simple = {
                "add": "_arith_add",
                "sub": "_arith_sub",
                "mul": "_arith_mul",
                "div": "_arith_div",
                "round": "_arith_round",
            }
            if name in simple:
                self.info.module.helpers.add(simple[name])
                return f"{simple[name]}({', '.join(args)})"
        if owner == "CronUtils" and name == "getNextExecution" and len(args) == 1:
            # the ported CronUtils the class imports, com.fastbee.data.quartz's or com.fastbee.quartz.util's
            target = self.info.imports.get(owner)
            if target is None:
                return None
            self.info.module.imports.add((module_for(target.split("$")[0]), "CronUtils"))
            return f"CronUtils.getNextExecution({args[0]})"
        if name == "getCode" and "." in owner:
            const_owner, const_name = owner.rsplit(".", 1)
            return self.constant_ref(const_owner, const_name)
        if owner_node.type == "identifier" and self.info.field_names(owner):
            prop = property_name(name)
            if prop is not None and not args:
                return f"self.{owner}.{prop}"
        if owner_node.type == "method_invocation":
            inner = self.invocation(owner_node, depth + 1)
            prop = property_name(name)
            if prop is not None and not args:
                return f"({inner}.{prop} if ({inner}) is not None else None)"
        raise TranslateError(f"{self.info.java_path}: unsupported call {owner}.{name}({len(args)} args)")


# ---------------------------------------------------------------- class modeling


def build_class(info: ClassInfo, repo: Repo) -> None:
    """Extract fields and methods of one class."""
    info.class_annotations = annotations_of(info.node)
    info.constraints = constraints_of(info)
    body = info.node.child_by_field_name("body")

    for member in body.children if body else []:
        if member.type != "method_declaration":
            continue
        mod_text = modifiers_text(member)
        name = text(member.child_by_field_name("name"))
        params_node = member.child_by_field_name("parameters")
        params = (
            [
                text(c.child_by_field_name("name"))
                for c in params_node.children
                if c.type == "formal_parameter"
            ]
            if params_node
            else []
        )
        returns = text(member.child_by_field_name("type"))
        info.methods.append((name, params, returns, mod_text, member))
        body_node = member.child_by_field_name("body")
        if len(params) == 1 and name not in info.helper_bodies and body_node is not None:
            stmts = [c for c in body_node.named_children if "comment" not in c.type]
            returns_stmt = [c for c in stmts if c.type == "return_statement"]
            if len(returns_stmt) == 1 and len(stmts) == len(returns_stmt):
                info.helper_bodies[name] = returns_stmt[0].named_children[-1]
                info.helper_params[name] = params[0]

    ctor_defaults = constructor_defaults(info, repo)
    for member in body.children if body else []:
        if member.type != "field_declaration":
            continue
        mod_text = modifiers_text(member)
        if "static" in mod_text.split():
            continue
        java_type = qualify(text(member.child_by_field_name("type")), info, repo)
        anns = annotations_of(member)
        doc = first_javadoc_sentence(member)
        for declarator in member.children:
            if declarator.type != "variable_declarator":
                continue
            name = text(declarator.child_by_field_name("name"))
            value_node = declarator.child_by_field_name("value")
            default = default_source(value_node, info, repo) if value_node is not None else None
            if default is None and name in ctor_defaults:
                default = ctor_defaults[name]
            if default is None:
                default = default_of_type(java_type)  # primitives start at 0 / 0.0 / False
            info.fields.append(
                FieldInfo(
                    name=name,
                    java_type=java_type,
                    default=default,
                    annotations=anns,
                    public="public" in mod_text.split(),
                    doc=doc,
                )
            )


def property_shape(info: ClassInfo, repo: Repo) -> None:
    """json_name/format/include per field; transformed getters and derived properties."""
    class_include = include_of(info.class_annotations.get("JsonInclude"))
    lombok = {"Data", "Getter", "Setter"} & set(info.class_annotations)

    for method in info.methods:
        name, params, returns, mod_text, member = method
        if params or "static" in mod_text.split() or "public" not in mod_text.split():
            continue
        prop = property_name(name)
        if prop is None or (name.startswith("is") and returns not in ("boolean", "Boolean")):
            continue
        matching = [f for f in info.fields if f.name.lower() == prop.lower()]
        if not matching:
            continue
        body = member.child_by_field_name("body")
        if re.fullmatch(r"\{\s*return\s+(this\.)?\w+\s*;\s*\}", text(body).strip()):
            continue  # plain getter: the attribute itself is the storage
        returns_stmt = [c for c in body.named_children if c.type == "return_statement"]
        if len(returns_stmt) != 1 or len(body.named_children) != len(returns_stmt):
            continue  # e.g. getParams() lazy init: invisible under include="non_empty"
        matching[0].property = True

    for f in info.fields:
        accessor = next(
            (
                m[0]
                for m in info.methods
                if not m[1]
                and "static" not in m[3].split()
                and "public" in m[3].split()
                and (prop := property_name(m[0])) is not None
                and prop.lower() == f.name.lower()
            ),
            None,
        )
        f.readable = f.public or bool(lombok) or accessor is not None
        access = annotation_arg(f.annotations.get("JsonProperty"), "access")
        write_only = access is not None and access.endswith("WRITE_ONLY")
        f.json_name = None if ("JsonIgnore" in f.annotations or write_only or not f.readable) else f.name
        if f.json_name is not None and (accessor or lombok):
            # Jackson names a property after its accessor: a field spelled with a leading capital
            # (ProductName, SlaveId) is written in lower camel
            f.json_name = property_name(accessor or "get" + f.name[0].upper() + f.name[1:])
        f.format = unquote(annotation_arg(f.annotations.get("JsonFormat"), "pattern"))
        f.include = (
            include_of(f.annotations.get("JsonInclude"))
            if f.annotations.get("JsonInclude")
            else class_include
        )
        # Jackson never omits primitives, and its NON_EMPTY excludes only null for scalar wrappers
        # (Boolean.FALSE and 0 are written), unlike the falsy test in fastbee.web.jackson.
        if f.java_type in PRIMITIVE_TYPES:
            f.include = "always"
        elif f.include == "non_empty" and f.java_type in SCALAR_WRAPPER_TYPES:
            f.include = "non_null"
        if f.annotations.get("Excel") is not None:
            f.excel.append(parse_excel(f.annotations["Excel"], f.name, info, repo))
        if f.annotations.get("Excels") is not None:
            for inner in nested_annotations(f.annotations["Excels"]):
                f.excel.append(parse_excel(inner, f.name, info, repo))

    for method in info.methods:
        name, params, returns, mod_text, member = method
        if params or "static" in mod_text.split() or "public" not in mod_text.split():
            continue
        prop = property_name(name)
        if prop is None or (name.startswith("is") and returns not in ("boolean", "Boolean")):
            continue
        if info.field_names(prop):
            continue
        info.derived.append(
            {
                "prop": prop,
                "method": name,
                "returns": qualify(returns, info, repo),
                "node": member,
                "annotations": annotations_of(member),
            }
        )
    if info.superclass == "HashMap":
        info.derived.clear()  # Jackson serializes a Map subclass as a map: no bean properties


def nested_annotations(args: str | None) -> list[str]:
    """The argument texts of each @Excel(...) inside an @Excels({...}) block."""
    if not args:
        return []
    out = []
    for match in re.finditer(r"@Excel\s*\(", args):
        start = match.end()
        depth, i = 1, start  # the parenthesis of @Excel( is still open
        quote, escaped = "", False
        for i, ch in enumerate(args[start:], start):
            if quote:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == quote:
                    quote = ""
            elif ch in "\"'":
                quote = ch
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    break
        out.append(args[start:i])
    return out


EXCEL_STRINGS = {
    "name",
    "dateFormat",
    "dictType",
    "readConverterExp",
    "separator",
    "suffix",
    "defaultValue",
    "prompt",
    "targetAttr",
}
EXCEL_INTS = {"sort", "scale"}
EXCEL_DOUBLES = {"height", "width"}
EXCEL_BOOLS = {"wrapText", "comboReadDict", "needMerge", "isExport", "isStatistics"}


def split_arguments(args: str) -> list[str]:
    """The elements of an annotation's argument list: split at the commas outside strings,
    braces and parentheses, so ``readConverterExp = "0=男,1=女"`` stays one element."""
    out, depth, start, quote, i = [], 0, 0, "", 0
    while i < len(args):
        ch = args[i]
        if quote:
            if ch == "\\":
                i += 1
            elif ch == quote:
                quote = ""
        elif ch in "\"'":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch == "," and depth == 0:
            out.append(args[start:i])
            start = i + 1
        i += 1
    out.append(args[start:])
    return [piece.strip() for piece in out if piece.strip()]


def parse_excel(args: str | None, attribute: str, info: ClassInfo, repo: Repo) -> dict:
    """@Excel(...) as {member: value} for the members the source sets, under the annotation's
    own names; an enum as its constant, ``combo`` and ``args`` as tuples, ``attribute`` the
    field the annotation is on.  The members left out take the defaults of
    ``fastbee.app.common.annotation.excel.Excel``."""
    if not args:
        return {"attribute": attribute}
    args = args.strip()
    if args.startswith("(") and args.endswith(")"):
        args = args[1:-1]
    members = {"attribute": attribute}
    for piece in split_arguments(args):
        key, _, value = (part.strip() for part in piece.partition("="))
        if key in EXCEL_STRINGS:
            members[key] = unquote(value)
        elif key in EXCEL_INTS:
            members[key] = int(value)
        elif key in EXCEL_DOUBLES:
            members[key] = float(value.rstrip("fFdD"))
        elif key in EXCEL_BOOLS:
            members[key] = value == "true"
        elif key in ("combo", "args"):
            members[key] = tuple(unquote(v) for v in value.strip("{}").split(",") if v.strip())
        elif key == "handler":
            simple = value[:-6].strip() if value.endswith(".class") else value
            members[key] = simple if "." in simple else qualify(simple, info, repo)
        elif key == "roundingMode":
            members[key] = value  # a BigDecimal.ROUND_* constant, read by name
        else:
            members[key] = value.rsplit(".", 1)[-1]
    return members


def default_of_type(java_type: str) -> str:
    """The Java default of a primitive type; wrapper types and objects default to None."""
    base = java_type.split("<")[0].strip()
    if base in ("int", "long", "short", "byte", "char"):
        return "0"
    if base in ("double", "float"):
        return "0.0"
    if base == "boolean":
        return "False"
    return "None"


def translate_derived(info: ClassInfo, repo: Repo) -> list[dict]:
    """Translate the getter-only properties, source order unless overridden."""
    entries = list(info.derived)
    order = GETTER_ORDER_OVERRIDES.get(info.fqcn)
    if order is not None:
        by_name = {d["prop"]: d for d in entries}
        entries = [by_name[name] for name in order if name in by_name] + [
            d for d in entries if d["prop"] not in order
        ]
    out = []
    for d in entries:
        prop, node, returns = d["prop"], d["node"], d["returns"]
        java_src = " ".join(text(node).split())
        entry = {"prop": prop, "returns": returns, "java": java_src, "annotations": d["annotations"]}
        override = METHOD_OVERRIDES.get(f"{info.fqcn}#{prop}")
        if override is not None:
            entry["override"] = override
            info.module.helpers |= OVERRIDE_HELPERS.get(f"{info.fqcn}#{prop}", set())
            for simple in re.findall(r"\b([A-Z]\w*)\b", override):  # a class the source imports
                target = info.imports.get(simple)
                if target is None or not target.startswith("com.fastbee."):
                    continue
                module = _import_module(module_for(target.split("$")[0]))
                if module is not None and not hasattr(module, simple):
                    continue  # a class whose port is a module of functions, like DateUtils
                info.module.imports.add((module_for(target.split("$")[0]), simple))
            for module, simple in EXTRA_IMPORTS.get(f"{info.fqcn}#{prop}", ()):
                info.module.imports.add((module, simple))
            out.append(entry)
            continue
        body = node.child_by_field_name("body")
        stmts = [c for c in body.named_children if "comment" not in c.type]
        returns_stmt = [c for c in stmts if c.type == "return_statement"]
        if len(returns_stmt) != 1 or len(stmts) != len(returns_stmt):
            raise TranslateError(
                f"{info.java_path}:{node.start_point[0] + 1}: cannot translate getter "
                f"{d['method']}: {java_src[:160]}"
            )
        entry["python"] = Translator(info, repo, {}).expr(returns_stmt[0].children[1])
        out.append(entry)
    return out


# ---------------------------------------------------------------- scope


def resolve_scope(repo: Repo) -> list[str]:
    selected = {
        fqcn
        for fqcn, info in repo.classes.items()
        if any(segment in info.package.split(".") for segment in SEGMENTS)
    }
    for fqcn in sorted(repo.interfaces):
        if any(segment in fqcn.split("$")[0].rsplit(".", 1)[0].split(".") for segment in SEGMENTS):
            repo.skipped.append((fqcn, "interface"))
    xml_types: set[str] = set()
    for path in sorted((ROOT / "fastbee" / "mapper_xml").rglob("*.xml")):
        xml_text = path.read_text(encoding="utf-8", errors="replace")
        xml_types.update(re.findall(r'(?:resultType|parameterType|javaType)\s*=\s*"([^"]+)"', xml_text))
    endpoints = json.loads((ROOT / "docs" / "inventory" / "endpoints.json").read_text(encoding="utf-8"))
    jdkish = {
        "HttpServletRequest",
        "HttpServletResponse",
        "ServletRequest",
        "ServletResponse",
        "HttpSession",
        "MultipartFile",
        "String",
        "Long",
        "Integer",
        "Boolean",
        "boolean",
        "int",
        "long",
        "double",
        "BigDecimal",
        "Date",
        "Map",
        "List",
        "ArrayList",
        "Object",
        "JSONObject",
        "void",
        "Set",
        "HashMap",
    }
    endpoint_types: set[str] = set()
    for record in endpoints:
        for param in record["params"]:
            base = re.sub(r"<.*>", "", param["java_type"]).replace("[]", "").strip()
            if base and base[0].isupper() and "." not in base and base not in jdkish:
                endpoint_types.add(base)
    for name in sorted(xml_types | endpoint_types):
        if name.startswith("com.fastbee."):
            if name in repo.classes:
                selected.add(name)
            else:
                repo.skipped.append((name, "FQCN not found in springboot sources"))
            continue
        if name.startswith(("java.", "javax.")) or name in jdkish:
            continue
        targets = [f for f in repo.by_simple.get(name, []) if f in repo.classes]
        if not targets:
            repo.skipped.append((name, "no source in springboot/ (external library type)"))
            continue
        in_scope = [f for f in targets if any(s in repo.classes[f].package.split(".") for s in SEGMENTS)]
        pool = in_scope or targets
        if len(pool) > 1:
            repo.skipped.append((name, f"ambiguous simple name; generated all: {', '.join(pool)}"))
        selected.update(pool)

    def add_ancestors(fqcn: str) -> None:
        info = repo.classes.get(fqcn)
        while info is not None and info.superclass:
            sup = info.superclass
            if sup in (
                "Object",
                "HashMap",
                "LinkedHashMap",
                "ArrayList",
                "Throwable",
                "Exception",
                "RuntimeException",
                "Serializable",
            ):
                break
            targets = repo.by_simple.get(sup, [])
            if not targets or targets[0] == BASE_ENTITY:
                break
            selected.add(targets[0])
            info = repo.classes.get(targets[0])

    for fqcn in list(selected):
        add_ancestors(fqcn)
    # an enum of constants only (BusinessType, OperatorType) is a value type wherever it lives
    selected.update(
        fqcn
        for fqcn in repo.enums
        if "$" not in fqcn and fqcn in repo.classes and _constants_only(repo.classes[fqcn].node)
    )
    return sorted(selected)


def _constants_only(node) -> bool:
    """An enum declaration whose body holds nothing but its constants."""
    body = node.child_by_field_name("body")
    return body is not None and all(
        child.type in ("enum_constant", "{", "}", ",", ";", "block_comment", "line_comment")
        for child in body.children
    )


# ---------------------------------------------------------------- emission


def field_line(f: FieldInfo) -> str:
    parts = [repr(f.name), repr(f.java_type), f.default if f.default is not None else "None"]
    if f.json_name is not None:
        parts.append(repr(f.json_name))
    if f.format:
        parts.append(repr(f.format))
    if f.include != "always":
        parts.append(f'include="{f.include}"')
    line = f"        Field({', '.join(parts)}),"
    if f.json_name is None:
        why = []
        if "JsonIgnore" in f.annotations:
            why.append("@JsonIgnore")
        access = annotation_arg(f.annotations.get("JsonProperty"), "access")
        if access is not None and access.endswith("WRITE_ONLY"):
            why.append("WRITE_ONLY")
        if not f.readable:
            why.append("no getter")
        line += "  # " + ", ".join(why)
    return line


def derived_field_line(d: dict) -> str:
    parts = [repr(d["prop"]), repr(d["returns"]), "None"]
    annotations = d["annotations"]
    if "JsonIgnore" not in annotations:
        parts.append(repr(d["prop"]))
    fmt = unquote(annotation_arg(annotations.get("JsonFormat"), "pattern"))
    if fmt:
        parts.append(repr(fmt))
    tail = "derived=True"
    why = "  # @JsonIgnore" if "JsonIgnore" in annotations else ""
    return f"        Field({', '.join(parts)}, {tail}),{why}"


def render_class(info: ClassInfo, repo: Repo, derived: list[dict], with_header: bool = True) -> str:
    """One class body; with_header adds the module docstring and imports (top-level classes only)."""
    lines: list[str] = []
    map_note = (
        "\n\nJava serializes this class through its Map nature (it extends HashMap), so it "
        "declares no bean fields or getter-only properties. The live AjaxResult lives in "
        "fastbee.web.jackson."
        if info.superclass == "HashMap"
        else ""
    )
    doc = f'"""{info.fqcn} ({info.java_path.replace(str(SPRING) + "/", "springboot/")}).'
    if map_note:
        doc += map_note
    doc += '\n\nGenerated by tools/gen_domain.py; do not edit."""'
    imports = ["from fastbee.web.jackson import Field, JavaBean"]
    if repo.enums.get(info.fqcn) or any(f.startswith(info.fqcn + "$") for f in repo.enums):
        imports.append("from fastbee.web.jackson import JavaEnum")
    if info.superclass == "BaseEntity":
        imports.append("from fastbee.app.common.core.domain.base_entity import BaseEntity")
        sup_base = "BaseEntity"
    elif info.superclass and info.superclass not in ("Object", "HashMap"):
        targets = repo.by_simple.get(info.superclass, [])
        if targets:
            target = targets[0]
            sup_base = simple_name(target)
            if module_for(target.split("$")[0]) != info.module.module:
                imports.append(f"from {module_for(target.split('$')[0])} import {sup_base}")
        else:
            sup_base = "JavaBean"
    else:
        sup_base = "JavaBean"
    by_module: dict[str, set[str]] = {}
    for target_module, name in sorted(info.module.imports):
        if (target_module, name) in REPLACED_IMPORTS:
            continue  # a ported class that stands for one the source imports
        by_module.setdefault(target_module, set()).add(name)
    for target_module, names in sorted(by_module.items()):
        imports.append(f"from {target_module} import {', '.join(sorted(names))}")
    if info.module.decimal_default:
        imports.append("from decimal import Decimal")
    if info.module.needs_dt:
        imports.append("import datetime as dt")
    if any(f.excel for f in info.fields):
        imports.append("from fastbee.app.common.annotation.excel import Excel")
    if with_header:
        lines.append(doc)
        lines.append("")
        lines.append("from __future__ import annotations")
        lines.append("")
        lines.extend(sorted(set(imports)))
        lines.append("")
        lines.append("")

    # nested enums precede the class so properties can reference their constants
    for nested_fqcn in sorted(f for f in repo.enums if with_header and f.startswith(info.fqcn + "$")):
        nested = repo.classes[nested_fqcn]
        lines.append(f"class {nested.simple}(JavaEnum):")
        lines.append(f'    __java_name__ = "{nested_fqcn}"')
        lines.append(f"    __constants__ = {tuple(repo.enums[nested_fqcn])!r}")
        lines.append("")
        for constant in repo.enums[nested_fqcn]:
            lines.append(f"    {constant} = {constant!r}")
        lines.append("")
        for constant in repo.enums[nested_fqcn]:
            lines.append(f"{nested.simple}.{constant} = {nested.simple}({constant!r})")
        lines.append("")

    lines.append(f"class {info.simple}({sup_base}):")
    lines.append(f'    __java_name__ = "{info.fqcn}"')
    hidden = [
        d["prop"]
        for d in derived
        if d.get("annotations", {}).get("JSONField")
        and re.search(r"serialize\s*=\s*false", d["annotations"]["JSONField"])
    ]
    if hidden:
        # fastjson2 (the Redis serializer) skips these getters; Jackson still writes them
        lines.append(f"    __fastjson_hidden__ = {tuple(hidden)!r}")
    blind = [f.name for f in info.fields if not f.readable]
    if blind:
        # no getter to read the field through: neither Jackson nor fastjson2 can write it
        lines.append(f"    __fastjson_blind__ = {tuple(blind)!r}")
    if info.class_annotations.get("JsonInclude"):
        # fastjson2 keeps the class's own @JsonInclude apart from the fields': it leaves out the
        # empty Strings and empty collections of the whole bean, a subclass's included
        lines.append(f'    __json_include__ = "{include_of(info.class_annotations["JsonInclude"])}"')
    if info.constraints:
        # Bean Validation reads these before a @Validated handler argument reaches the handler
        lines.append(
            f"    __constraints__ = {tuple((prop, tuple(anns)) for prop, anns in info.constraints)!r}"
        )
    lines.append("")
    if not with_header:
        lines.append(f"    {doc}")
        lines.append("")
    elif not info.fields and not derived:
        lines.append(f'    """{info.fqcn}: no Jackson properties."""')
        lines.append("")
    if info.fields or derived:
        lines.append("    __fields__ = (")
        for f in info.fields:
            if f.doc:
                lines.append(f"        # {f.doc}")
            lines.append(field_line(f))
        for d in derived:
            lines.append(derived_field_line(d))
        lines.append("    )")
        lines.append("")
    excel = [members for f in info.fields for members in f.excel]
    if excel:
        lines.append("    __excel__ = (")
        for members in excel:
            lines.append(f"        Excel({', '.join(f'{k}={v!r}' for k, v in members.items())}),")
        lines.append("    )")
        lines.append("")
    for d in derived:
        if "override" in d:
            # the template carries its own Java source comment
            lines.append(d["override"].rstrip())
            lines.append("")
            continue
        lines.append(f"    # {d['java']}")
        ret = {
            "boolean": "bool",
            "String": "str",
            "java.lang.String": "str",
            "Long": "int",
            "Integer": "int",
        }.get(d["returns"])
        annotation = f" -> {ret}" if ret else ""
        lines.append("    @property")
        lines.append(f"    def {d['prop']}(self){annotation}:")
        lines.append(f"        return {d['python']}")
        lines.append("")
    # transformed getters of declared fields
    for method in info.methods:
        name, params, returns, mod_text, member = method
        if params or "static" in mod_text.split() or "public" not in mod_text.split():
            continue
        prop = property_name(name)
        matching = [f for f in info.fields if prop and f.name.lower() == prop.lower()]
        if not matching or not matching[0].property:
            continue
        if name.startswith("is") and returns not in ("boolean", "Boolean"):
            continue
        body = member.child_by_field_name("body")
        returns_stmt = [c for c in body.children if c.type == "return_statement"]
        java_src = " ".join(text(member).split())
        field = matching[0]
        lines.append(f"    # {java_src}")
        lines.append("    @property")
        lines.append(f"    def {field.name}(self):")
        lines.append(f"        return {Translator(info, repo, {}).expr(returns_stmt[0].children[1])}")
        lines.append("")
        lines.append(f"    @{field.name}.setter")
        lines.append(f"    def {field.name}(self, value):")
        # a whole number stored in a floating-point field is widened in Java
        stored = "float(value)" if field.java_type in ("double", "Double", "float", "Float") else "value"
        lines.append(f"        self._{field.name} = {stored}")
        lines.append("")
    if info.fqcn in CLASS_METHODS:
        lines.append(CLASS_METHODS[info.fqcn].strip("\n"))
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def render_module(info: ClassInfo, repo: Repo) -> str:
    """One module: the main class (or enum), its nested classes, and the helpers it uses."""
    if info.kind == "enum":
        lines = [
            f'"""{info.fqcn} ({info.java_path.replace(str(SPRING) + "/", "springboot/")})."""',
            "",
            "from __future__ import annotations",
            "",
            "from fastbee.web.jackson import JavaEnum",
            "",
            "",
            f"class {info.simple}(JavaEnum):",
            f'    __java_name__ = "{info.fqcn}"',
            f"    __constants__ = {tuple(repo.enums[info.fqcn])!r}",
            "",
        ]
        for constant in repo.enums[info.fqcn]:
            lines.append(f"    {constant} = {constant!r}")
        lines.append("")
        for constant in repo.enums[info.fqcn]:
            lines.append(f"{info.simple}.{constant} = {info.simple}({constant!r})")
        parts = ["\n".join(lines) + "\n"]
    else:
        build_class(info, repo)
        property_shape(info, repo)
        derived = translate_derived(info, repo)
        parts = [render_class(info, repo, derived)]
    nested_parts = []
    for nested_fqcn in sorted(
        f
        for f in repo.classes
        if f.startswith(info.fqcn + "$") and "$" not in f[len(info.fqcn) + 1 :] and f not in repo.enums
    ):
        nested = repo.classes[nested_fqcn]
        nested.module = info.module  # share helper and import tracking with the parent module
        build_class(nested, repo)
        property_shape(nested, repo)
        nested_parts.append(
            render_class(nested, repo, translate_derived(nested, repo), with_header=False).rstrip("\n") + "\n"
        )
    parts.extend(nested_parts)
    source = "\n".join(parts)
    helpers = []
    for name in sorted(info.module.helpers):
        if re.search(rf"^def {name}\(", source, re.MULTILINE):
            continue
        helpers.append(HELPER_SOURCES[name])
    if helpers:
        source = source.rstrip("\n") + "\n\n" + "\n\n".join(helpers) + "\n"
    body = "\n".join(line for line in source.split("\n") if not line.startswith(("from ", "import ")))
    if not re.search(r"\bJavaBean\b", body):  # another base class, and the name is not used in the code
        source = source.replace(
            "from fastbee.web.jackson import Field, JavaBean\n", "from fastbee.web.jackson import Field\n", 1
        )
    return source


def _import_module(dotted: str):
    try:
        import importlib

        return importlib.import_module(dotted)
    except ModuleNotFoundError:
        return None


def module_path_of(fqcn: str) -> Path:
    dotted = module_for(fqcn.split("$")[0])
    package, name = dotted.rsplit(".", 1)
    return ROOT / Path(*package.split(".")) / f"{name}.py"


def main() -> None:
    repo = parse_repo()
    selected = resolve_scope(repo)
    top_level = [fqcn for fqcn in selected if "$" not in fqcn.split(".")[-1] and fqcn != BASE_ENTITY]
    # nested classes render inside their parent's module; BaseEntity is hand-written
    paths = {fqcn: module_path_of(fqcn) for fqcn in top_level}
    package_dirs = {path.parent for path in paths.values()}
    generated, written = 0, 0
    module_owners: dict[str, str] = {}
    for fqcn in top_level:
        info = repo.classes[fqcn]
        try:
            source = render_module(info, repo)
        except TranslateError as error:
            repo.skipped.append((fqcn, str(error)))
            continue
        path = paths[fqcn]
        if path.with_suffix("") in package_dirs:
            # a module named like a sibling package cannot be imported (package wins): the class
            # goes into that package's __init__, as com.fastbee.framework.web.domain.Server
            path, stale = path.with_suffix("") / "__init__.py", path
            if stale.exists():
                stale.unlink()
        if str(path) in module_owners:
            raise SystemExit(f"module collision: {fqcn} and {module_owners[str(path)]} both map to {path}")
        module_owners[str(path)] = fqcn
        path.parent.mkdir(parents=True, exist_ok=True)
        if (not path.exists()) or path.read_bytes() != source.encode("utf-8"):
            path.write_bytes(source.encode("utf-8"))
            written += 1
        generated += 1
    for directory in sorted(package_dirs):
        parts = directory.parents
        for ancestor in [directory, *parts]:
            if not ancestor.is_relative_to(ROOT / "fastbee" / "app") or ancestor == ROOT / "fastbee" / "app":
                continue
            marker = ancestor / "__init__.py"
            if not marker.exists():
                marker.write_bytes(b"")
                written += 1
    print(f"classes generated: {generated} top-level modules, files written: {written}")
    for name, reason in repo.skipped:
        print(f"skipped: {name}: {reason}")


if __name__ == "__main__":
    main()
