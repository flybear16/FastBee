"""com.fastbee.ruleEngine.security.SecureGroovyScriptExecutor (springboot/fastbee-plugs/fastbee-ruleEngine/src/main/java/com/fastbee/ruleEngine/security/SecureGroovyScriptExecutor.java):
the only LiteFlow script SPI of the backend — validation, the SQL startup load and the execution
share one compiler.  LiteFlow's executor is Groovy's; the owner's decision stands in a Python
engine: the script text is Python, compiled through the sandbox's mandatory compiler (the
interceptor module) at each execution, and the compiled cache keyed by node id is the same shape
Java keeps — a source that changed recompiles, the way publishAfterCommit reinstalls.

The registry's load/unLoad exist for the SPI's shape; the rule path reads the script row fresh
(the sql rule source's boot registry and the PUT path's post-commit registration have no replica
counterpart: every execution sees the current row, which is what Java's registration achieves for
enabled scripts)."""

from __future__ import annotations


class ScriptNotLoadedException(Exception):
    """The IllegalStateException executeScript raises for an id whose script is not loaded."""


class SecureGroovyScriptExecutor:
    _SHARED: "SecureGroovyScriptExecutor | None" = None

    def __init__(self) -> None:
        self.scripts: dict = {}

    # LiteFlow keeps separate language/default-language SPI keys; they must share reload/unload state.
    def init(self) -> "SecureGroovyScriptExecutor":
        if SecureGroovyScriptExecutor._SHARED is None:
            SecureGroovyScriptExecutor._SHARED = self
        return SecureGroovyScriptExecutor._SHARED

    def load(self, nodeId: str, source: str) -> None:  # noqa: N802, A002
        from fastbee.app.ruleEngine.security.business_script_interceptor import compile_source

        self.scripts[nodeId] = (source, compile_source(source))

    def install(self, nodeId: str, compiled) -> None:  # noqa: A002
        """install(nodeId, type): a script saved through the API hands over what it compiled —
        here the (source, code) pair executeScript keeps."""
        self.scripts[nodeId] = compiled

    def unLoad(self, nodeId: str) -> None:  # noqa: N802, A002
        self.scripts.pop(nodeId, None)

    def getNodeIds(self) -> list:  # noqa: N802
        return list(self.scripts.keys())

    def cleanCache(self) -> None:
        self.scripts.clear()

    def compile(self, source: str):
        from fastbee.app.ruleEngine.security.business_script_interceptor import compile_source

        return compile_source(source)

    def executeScript(self, wrap):
        """executeScript(wrap): the wrap carries the node's current text (the executor would have
        the compiled class of it from the load); a source that cannot compile fails the script the
        same way any script failure does — the chain reports the error, the context stands."""
        from fastbee.app.ruleEngine.security.business_script_interceptor import (
            compile_source,
            evaluate,
            script_variables,
        )

        source = getattr(wrap, "script", None)
        cached = self.scripts.get(wrap.nodeId)
        if not isinstance(cached, tuple) or cached[0] != source:
            compiled = compile_source(source)
            self.scripts[wrap.nodeId] = (source, compiled)
        else:
            compiled = cached[1]
        variables = script_variables(wrap.msgContext)
        return evaluate(compiled, variables)


def evaluate(type_, variables: dict):
    """SecureGroovyScriptExecutor.evaluate: run the compiled script over the variables (the
    interceptor's registration/unregistration is the namespace construction itself)."""
    from fastbee.app.ruleEngine.security.business_script_interceptor import evaluate as _run

    return _run(type_, variables)
