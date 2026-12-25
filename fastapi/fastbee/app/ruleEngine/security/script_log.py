"""com.fastbee.ruleEngine.security.ScriptLog (springboot/fastbee-plugs/fastbee-ruleEngine/src/main/java/com/fastbee/ruleEngine/security/ScriptLog.java):
the logger object a script reaches as ``msgContext.logger`` and the one the console and the
engine write through: the ``script`` logger of logback.xml, ``D:/logs/rule/script.log``."""

from __future__ import annotations

import logging

LOG = logging.getLogger("script")
TRACE = 5  # slf4j's TRACE level, below DEBUG


def _format(message: str, args: tuple) -> str:
    for arg in args:
        message = message.replace("{}", str(arg), 1)
    return message


class ScriptLog:
    def debug(self, message: str, *args) -> None:
        LOG.debug(_format(message, args))

    def info(self, message: str, *args) -> None:
        LOG.info(_format(message, args))

    def warn(self, message: str, *args) -> None:
        LOG.warn(_format(message, args))

    def error(self, message: str, *args) -> None:
        LOG.error(_format(message, args))

    def trace(self, message: str, *args) -> None:
        LOG.log(TRACE, _format(message, args))

    def isDebugEnabled(self) -> bool:  # noqa: N802
        return LOG.isEnabledFor(logging.DEBUG)

    def isInfoEnabled(self) -> bool:  # noqa: N802
        return LOG.isEnabledFor(logging.INFO)

    def isWarnEnabled(self) -> bool:  # noqa: N802
        return LOG.isEnabledFor(logging.WARNING)

    def isErrorEnabled(self) -> bool:  # noqa: N802
        return LOG.isEnabledFor(logging.ERROR)

    def isTraceEnabled(self) -> bool:  # noqa: N802
        return LOG.isEnabledFor(TRACE)


INSTANCE = ScriptLog()
