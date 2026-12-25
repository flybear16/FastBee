"""com.fastbee.ruleEngine.security.BusinessScriptInterceptor (springboot/fastbee-plugs/fastbee-ruleEngine/src/main/java/com/fastbee/ruleEngine/security/BusinessScriptInterceptor.java):
the default-deny capability policy of the rule scripts.  Groovy enforced it on every method call
through a GroovyInterceptor; the Python engine enforces the same intent where a Python script
executes — the compiler (a source that declares what the sandbox must refuse never runs) and the
namespace it executes in (the safe builtins and the three bindings msgContext / print / json).
The refusals mirror the Java ones: no class or package declarations, no annotations, no imports
(Groovy compiles them but the interceptor denies the calls; Python would execute them, so the
compiler refuses), no dunder reach-around, no file or system access, and data only through the
json stand-in of the hutool classes."""

from __future__ import annotations

import ast
import builtins
import json as _stdlib_json

from fastbee.web.errors import JavaError


class SecurityException(JavaError):
    """java.lang.SecurityException: the sandbox's denial — SourceBoundary's at the compile
    (validate, insert and update answer its text), the policy's at a call."""

    def __init__(self, message: str) -> None:
        super().__init__(message, "java.lang.SecurityException")


class JSONObject(dict):
    """cn.hutool.json.JSONObject as the script's map: the getters the Java sandbox lets a script
    call on its VALUES.  getStr converts to String the way hutool does, null stays null."""

    def getStr(self, key, defaultValue=None):  # noqa: N802
        value = self.get(key)
        if value is None:
            return defaultValue
        return value if isinstance(value, str) else str(value)

    def getJSONObject(self, key):  # noqa: N802
        return self.get(key)

    def getJSONArray(self, key):  # noqa: N802
        return self.get(key)

    def keySet(self):  # noqa: N802
        return self.keys()


class JSONArray(list):
    """cn.hutool.json.JSONArray as the script's list."""


def _wrap(value):
    """The hutool classes the parse returns: maps and lists come back as JSONObject/JSONArray."""
    if isinstance(value, dict):
        return JSONObject({key: _wrap(item) for key, item in value.items()})
    if isinstance(value, list):
        return JSONArray(_wrap(item) for item in value)
    return value


class JsonNamespace:
    """The ``json`` binding: hutool's JSONUtil parse/toString through the std library, the
    compact shape hutool's toString writes."""

    def loads(self, text: str):
        return _wrap(_stdlib_json.loads(text))

    def dumps(self, value) -> str:
        return _stdlib_json.dumps(value, ensure_ascii=False, separators=(",", ":"))


# The builtins a script may call, the Python counterpart of the Java sandbox's VALUES: the data
# types and the data helpers, nothing that reaches files, processes, the interpreter or a class's
# innards.  Java grants no exception classes either, so none are here.
SAFE_BUILTINS: dict = {
    name: getattr(builtins, name)
    for name in (
        "abs", "all", "any", "bool", "dict", "divmod", "enumerate", "filter", "float", "format",
        "frozenset", "hash", "int", "isinstance", "iter", "len", "list", "map", "max", "min",
        "next", "pow", "range", "repr", "reversed", "round", "set", "sorted", "str", "sum",
        "tuple", "zip",
    )
}

# The names the compiler refuses outright: Groovy's interceptor denied these uses at the call;
# a Python script would only hit a NameError for most, but getattr and friends are the dunder
# reach-around itself, and open/exec/eval the file and system access.
FORBIDDEN_NAMES = (
    "open", "exec", "eval", "compile", "__import__", "input", "breakpoint", "globals", "locals",
    "vars", "dir", "getattr", "setattr", "delattr", "type", "super", "object", "help", "exit",
    "quit",
)


def compile_source(source: str | None):
    """The mandatory compiler: the refusals, then the code object.  A blank source and one past
    256 KiB fail the same IllegalArgumentException texts SecureGroovyScriptExecutor raises; a
    text that is not Python is the compile failure (Java's is Groovy's CompilationFailedException)."""
    if source is None or source.strip() == "":
        raise JavaError("脚本内容不能为空", "java.lang.IllegalArgumentException")
    if len(source) > 262144:
        raise JavaError("脚本不能超过 256 KiB", "java.lang.IllegalArgumentException")
    try:  # the compiler judges a top-level return, the parser does not
        tree = ast.parse(source, "<script>", "exec")
        _visit(tree)
        return compile(tree, "<script>", "exec")
    except SyntaxError as error:
        raise JavaError(str(error), "org.codehaus.groovy.control.CompilationException") from error


def _visit(tree: ast.AST) -> None:
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) or isinstance(node, ast.ImportFrom):
            raise SecurityException("规则脚本无此能力: import")
        if isinstance(node, ast.ClassDef):
            # 规则脚本不允许声明类或包
            raise SecurityException("规则脚本不允许声明类或包")
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.decorator_list:
            # 规则脚本不允许注解或编译期转换
            raise SecurityException("规则脚本不允许注解或编译期转换")
        if isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                raise SecurityException(f"规则脚本无此能力: .{node.attr}")
        elif isinstance(node, ast.Name):
            if node.id.startswith("__"):
                raise SecurityException(f"规则脚本无此能力: {node.id}")
            if node.id in FORBIDDEN_NAMES:
                raise SecurityException(f"规则脚本无此能力: {node.id}")


def evaluate(code, variables: dict) -> object:
    """SecureGroovyScriptExecutor.evaluate: the script body runs with the bindings and the safe
    builtins, msgContext among them, exactly the map BusinessScriptInterceptor would have gated."""
    namespace: dict = {"__builtins__": SAFE_BUILTINS}
    namespace.update(variables)
    return exec(code, namespace)


def script_variables(msgContext, extra: dict | None = None) -> dict:  # noqa: N803
    """The binding of one execution: the context under its LiteFlow key, the print routed to the
    script logger at INFO (System.out's route in Java) and the json stand-in."""
    from fastbee.app.ruleEngine.security.script_console import OUT

    variables = {
        "msgContext": msgContext,
        "print": OUT.println,
        "json": JsonNamespace(),
    }
    if extra:
        variables.update(extra)
    return variables
