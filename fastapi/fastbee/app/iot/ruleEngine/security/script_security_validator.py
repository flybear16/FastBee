"""com.fastbee.iot.ruleEngine.security.ScriptSecurityValidator (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/ruleEngine/security/ScriptSecurityValidator.java):
the script text reduced to an error word, or None where it compiles.  The compiler is the one
the runtime executes with (SecureGroovyScriptExecutor of the ruleEngine plug): the owner's
decision makes a script Python, so the text is compiled as Python."""

from __future__ import annotations

from fastbee.app.ruleEngine.security.business_script_interceptor import compile_source
from fastbee.web.errors import JavaError


class ScriptSecurityValidator:
    def validateLanguage(self, language: str | None) -> str | None:  # noqa: N802
        return (
            None
            if language is not None and language.strip().lower() == "groovy"
            else "当前仅支持 groovy 脚本"
        )

    def validateScriptData(self, source: str | None) -> str | None:  # noqa: N802
        """validateScriptData: String.valueOf(e.getMessage()) with the newlines turned to
        spaces, cut at 300 characters, behind 脚本校验失败: ; a RuntimeException the compiler
        raises is caught, a message that is null reads ``null``."""
        try:
            compile_source(source)
        except JavaError as error:
            message = ("null" if error.message is None else str(error.message)).replace(chr(10), " ")
            return "脚本校验失败: " + message[: min(300, len(message))]
        return None
