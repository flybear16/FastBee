"""com.fastbee.ruleEngine.security.ScriptConsole (springboot/fastbee-plugs/fastbee-ruleEngine/src/main/java/com/fastbee/ruleEngine/security/ScriptConsole.java):
the System.out / System.err a Groovy script reaches, backed by the script logger — the Java
interceptor hands System.out out as ScriptConsole.OUT, whose println logs at INFO.  The Python
scripts' ``print`` binding is this console's println."""

from __future__ import annotations

from fastbee.app.ruleEngine.security.script_log import INSTANCE as _script_log


class ScriptConsole:
    def __init__(self, error: bool) -> None:
        self.error = error

    def _write(self, message: str) -> None:
        if self.error:
            _script_log.error(message)
        else:
            _script_log.info(message)

    def print(self, value) -> None:
        self._write(_string_of(value))

    def println(self, *values, sep: str = " ") -> None:
        # Java's println takes one Object; the Python binding fans its arguments the way
        # print(*values, sep=...) does and writes one line
        if not values:
            self._write("")
            return
        self._write(sep.join(_string_of(value) for value in values))

    def printf(self, format: str, *args) -> "ScriptConsole":  # noqa: A002
        self._write(_java_format(format, args))
        return self

    def format(self, format: str, *args) -> "ScriptConsole":  # noqa: A002
        return self.printf(format, *args)


OUT = ScriptConsole(False)
ERR = ScriptConsole(True)


def _string_of(value) -> str:
    """String.valueOf."""
    return "null" if value is None else str(value)


def _java_format(format: str, args: tuple) -> str:
    """String.format: the common %s/%d conversions through Python's own formatting."""
    try:
        return format % args if args else format
    except (TypeError, ValueError):  # noqa: PIE799 -- a script's own format mistake is its failure
        return format
