"""com.fastbee.ruleEngine.security.SecureGroovyScriptExecutor (springboot/fastbee-plugs/fastbee-ruleEngine/src/main/java/com/fastbee/ruleEngine/security/SecureGroovyScriptExecutor.java):
the pre-compile checks the executor makes before Groovy sees the source.  The compile itself, its
sandbox and its rejection texts for syntax errors and class declarations need the Groovy runtime:
they come with the JVM sidecar (P5, the pending decision).  Here a source that passes the checks
counts as compiled, which is what the backend answers for every source the sandbox accepts."""

from fastbee.web.errors import JavaError


def compile_source(source: str | None) -> str:
    """compileSource: the checks Groovy's compiler sees first, then a stand-in for the compiled
    class.  A null or blank source is an IllegalArgumentException, a source past 256 KiB too."""
    if source is None or source.strip() == "":
        raise JavaError("脚本内容不能为空", "java.lang.IllegalArgumentException")
    if len(source) > 262144:
        raise JavaError("脚本不能超过 256 KiB", "java.lang.IllegalArgumentException")
    return "compiled:" + str(hash(source))
