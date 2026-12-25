"""logback.xml (springboot/fastbee-admin/src/main/resources/logback.xml): the appenders and the
levels the Java backend logs with.  The console takes INFO and up; three files under ``log.path``
take one level each (sys-debug.log DEBUG, sys-info.log INFO, sys-error.log ERROR — WARN reaches
the console only); the ``sys-user`` logger writes sys-user.log, the ``script`` logger
rule/script.log; every file rolls daily and is created empty at boot, which is why the tail of a
rule script's log (ScriptServiceImpl.selectRuleScriptLog) finds the file.  A line is the pattern's:
time, thread, level, the logger abbreviated to 20 characters, the calling method and line, the
message.  ``log.path`` is D:/logs: on Linux a directory of the working directory, as on the Java
backend."""

from __future__ import annotations

import logging
import logging.handlers
import sys
import time
from pathlib import Path

LOG_PATH = "D:/logs"  # <property name="log.path">
LOGGER_LENGTH = 20  # %logger{20}
MAX_HISTORY = {"sys-debug": 10, "sys-info": 10, "sys-error": 30, "sys-user": 30, "rule/script": 3}


def log_path(settings) -> str:
    """The ``log.path`` property; application.yml may name another directory."""
    return str(settings.get("log.path") or LOG_PATH)


LEVELS = {5: "TRACE", 10: "DEBUG", 20: "INFO", 30: "WARN", 40: "ERROR", 50: "ERROR"}  # %-5level


def abbreviate(name: str, target: int = LOGGER_LENGTH) -> str:
    """logback's TargetLengthBasedClassNameAbbreviator: the rightmost segments whose joined
    length fits the target stay whole, every segment before them is cut to its first letter
    (com.fastbee.iot.mapper.SysJobLogMapper.selectJobLog -> c.f.i.m.S.selectJobLog)."""
    segments = name.split(".")
    kept, length = 0, 0
    for segment in reversed(segments):
        width = len(segment) + (1 if kept else 0)
        if kept and length + width > target:
            break
        length += width
        kept += 1
    return ".".join([segment[:1] for segment in segments[:-kept]] + segments[-kept:])


class Pattern(logging.Formatter):
    """${log.pattern} = %d{HH:mm:ss.SSS} [%thread] %-5level %logger{20} - [%method,%line] - %msg%n;
    the script appender's pattern has neither the thread nor the logger nor the level."""

    def __init__(self, script: bool = False) -> None:
        super().__init__()
        self.script = script

    def format(self, record: logging.LogRecord) -> str:
        stamp = time.strftime("%H:%M:%S", self.converter(record.created)) + f".{int(record.msecs):03d}"
        where = f"[{record.funcName},{record.lineno}]"
        level = LEVELS.get(record.levelno, record.levelname)
        line = f"{stamp} {where} - {record.getMessage()}" if self.script else (
            f"{stamp} [{record.threadName}] {level:<5} {abbreviate(record.name)} - {where}"
            f" - {record.getMessage()}"
        )
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


class _LevelFilter(logging.Filter):
    """ch.qos.logback.classic.filter.LevelFilter: the one level the appender accepts."""

    def __init__(self, level: int) -> None:
        super().__init__()
        self.level = level

    def filter(self, record: logging.LogRecord) -> bool:
        return record.levelno == self.level


def _rolling(file: Path, history: int, pattern: Pattern | None = None) -> logging.handlers.TimedRotatingFileHandler:
    """A RollingFileAppender with TimeBasedRollingPolicy: the active file is <name>.log, a day's
    log becomes <name>.<yyyy-MM-dd>.log and maxHistory days are kept."""
    handler = logging.handlers.TimedRotatingFileHandler(
        file, when="midnight", backupCount=history, encoding="utf-8", utc=False
    )
    handler.namer = lambda default: (  # noqa: E731 -- <name>.<date>.log, logback's fileNamePattern
        f"{file.with_suffix('').absolute()}.{default.rsplit('.', 1)[-1]}.log"
    )
    if pattern is not None:
        handler.setFormatter(pattern)
    return handler


def configure(settings=None, stream=None) -> None:
    """The configuration logback applies at boot.  The port's loggers stand in for the Java
    ones: ``fastbee`` is com.fastbee (debug), ``script`` and ``sys-user`` are the loggers logback
    names, everything else is the root logger's."""
    root_dir = Path(log_path(settings))
    (root_dir / "rule").mkdir(parents=True, exist_ok=True)
    full, script_pattern = Pattern(), Pattern(script=True)

    console = logging.StreamHandler(stream if stream is not None else sys.stdout)
    console.setLevel(logging.INFO)  # the root logger's level
    console.setFormatter(full)

    debug = _rolling(root_dir / "sys-debug.log", MAX_HISTORY["sys-debug"])
    debug.setLevel(logging.DEBUG)
    debug.addFilter(_LevelFilter(logging.DEBUG))
    debug.setFormatter(full)
    info = _rolling(root_dir / "sys-info.log", MAX_HISTORY["sys-info"])
    info.addFilter(_LevelFilter(logging.INFO))
    info.setFormatter(full)
    error = _rolling(root_dir / "sys-error.log", MAX_HISTORY["sys-error"])
    error.addFilter(_LevelFilter(logging.ERROR))
    error.setFormatter(full)

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    for handler in (console, debug, info, error):
        root.addHandler(handler)

    logging.getLogger("fastbee").setLevel(logging.DEBUG)  # <logger name="com.fastbee" level="debug" />

    user = _rolling(root_dir / "sys-user.log", MAX_HISTORY["sys-user"])
    user.setFormatter(full)
    for name in ("sys-user", "fastbee.sys-user"):
        logging.getLogger(name).addHandler(user)

    script = _rolling(root_dir / "rule" / "script.log", MAX_HISTORY["rule/script"], script_pattern)
    script.setLevel(logging.INFO)  # ThresholdFilter INFO
    logging.getLogger("script").addHandler(script)
