"""com.fastbee.iot.ruleEngine.security.ScriptSecurityValidator (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/ruleEngine/security/ScriptSecurityValidator.java):
the script text reduced to an error word, or None where it compiles."""

from __future__ import annotations

from fastbee.app.iot.ruleEngine.security.secure_groovy_script_executor import compile_source
from fastbee.web.errors import JavaError


class ScriptSecurityValidator:
    def validateLanguage(self, language: str | None) -> str | None:  # noqa: N802
        return (
            None
            if language is not None and language.strip().lower() == "groovy"
            else "当前仅支持 groovy 脚本"
        )

    def validateScriptData(self, source: str | None) -> str | None:  # noqa: N802
        """validateScriptData: the compile failure's message, newlines turned to spaces, cut at
        300 characters.  The compile itself is the stand-in in secure_groovy_script_executor."""
        try:
            compile_source(source)
        except JavaError as error:
            message = str(error.message).replace(chr(10), " ")
            return "脚本校验失败: " + message[: min(300, len(message))]
        return None
