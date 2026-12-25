"""fastbee/logback.py against logback.xml: the pattern, the level filters, the files."""

from __future__ import annotations

import logging
import re

import pytest

from fastbee import logback

TIME = r"\d{2}:\d{2}:\d{2}\.\d{3}"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("com.fastbee.iot.mapper.SysJobLogMapper.selectJobLog", "c.f.i.m.S.selectJobLog"),
        ("com.fastbee.iot.task.init.ApplicationStarted", "c.f.i.t.i.ApplicationStarted"),
        ("org.quartz.core.SchedulerSignalerImpl", "o.q.c.SchedulerSignalerImpl"),
        ("script", "script"),
        ("fastbee.iot.ruleEngine.RuleProcess", "f.i.r.RuleProcess"),
    ],
)
def test_the_logger_name_is_abbreviated_as_logback_does(name: str, expected: str) -> None:
    assert logback.abbreviate(name) == expected


def _record(name: str, level: int, message: str = "hello") -> logging.LogRecord:
    return logging.LogRecord(name, level, "x.py", 61, message, None, None, func="printContextBeanWithRid")


def test_the_line_is_the_pattern() -> None:
    line = logback.Pattern().format(_record("fastbee.iot.ruleEngine.RuleProcess", logging.ERROR, "a b"))
    assert re.fullmatch(
        rf"{TIME} \[MainThread\] ERROR f\.i\.r\.RuleProcess - \[printContextBeanWithRid,61\] - a b", line
    )
    padded = logback.Pattern().format(_record("script", logging.INFO))
    assert re.search(r" INFO  script - \[", padded)  # %-5level
    assert logback.Pattern().format(_record("script", logging.WARNING)).count("WARN  ") == 1


def test_the_script_appender_has_neither_thread_nor_logger_nor_level() -> None:
    line = logback.Pattern(script=True).format(_record("script", logging.INFO, "[script/D1]=====+>步骤：x"))
    assert re.fullmatch(rf"{TIME} \[printContextBeanWithRid,61\] - \[script/D1\]=====\+>步骤：x", line)


def test_an_exception_follows_the_message():
    try:
        raise ValueError("boom")
    except ValueError:
        import sys

        record = _record("fastbee", logging.ERROR, "failed")
        record.exc_info = sys.exc_info()
    assert "\nTraceback (most recent call last):" in logback.Pattern().format(record)
    assert "ValueError: boom" in logback.Pattern().format(record)


@pytest.fixture
def configured(tmp_path):
    """logback.configure on a temporary log.path, undone afterwards: the handlers it added are
    removed and the levels restored."""
    root = logging.getLogger()
    before = (list(root.handlers), root.level)
    named = {}
    for name in ("fastbee", "script", "sys-user", "fastbee.sys-user"):
        logger = logging.getLogger(name)
        named[name] = (list(logger.handlers), logger.level)
    stream = tmp_path / "console.log"
    with stream.open("w") as handle:
        logback.configure({"log.path": str(tmp_path / "D:/logs")}, stream=handle)
        yield tmp_path / "D:/logs", stream
    for handler in root.handlers:
        if handler not in before[0]:
            handler.close()
            root.removeHandler(handler)
    root.setLevel(before[1])
    for name, (handlers, level) in named.items():
        logger = logging.getLogger(name)
        for handler in list(logger.handlers):
            if handler not in handlers:
                handler.close()
                logger.removeHandler(handler)
        logger.setLevel(level)


def _read(path) -> str:
    return path.read_text(encoding="utf-8")


def test_the_files_are_created_empty_at_boot(configured) -> None:
    directory, _console = configured
    for name in ("sys-debug.log", "sys-info.log", "sys-error.log", "sys-user.log", "rule/script.log"):
        assert (directory / name).stat().st_size == 0


def test_each_file_takes_its_own_level(configured) -> None:
    directory, console = configured
    logging.getLogger("fastbee.a.B").debug("the debug")
    logging.getLogger("fastbee.a.B").info("the info")
    logging.getLogger("fastbee.a.B").warning("the warn")
    logging.getLogger("fastbee.a.B").error("the error")
    assert "the debug" in _read(directory / "sys-debug.log") and "the info" not in _read(directory / "sys-debug.log")
    assert "the info" in _read(directory / "sys-info.log") and "the error" not in _read(directory / "sys-info.log")
    assert "the error" in _read(directory / "sys-error.log") and "the warn" not in _read(directory / "sys-error.log")
    for name in ("sys-debug.log", "sys-info.log", "sys-error.log", "sys-user.log", "rule/script.log"):
        assert "the warn" not in _read(directory / name)  # WARN reaches the console only
    out = console.read_text()
    assert " INFO  fastbee.a.B - " in out and "WARN  fastbee.a.B - " in out and "the warn" in out
    assert "the debug" not in out  # the root logger's level


def test_the_script_logger_writes_its_own_file_and_the_root_appenders(configured) -> None:
    directory, _console = configured
    logging.getLogger("script").info("[script/D1]=====+>规则引擎执行前，上下文变量值")
    script_log = _read(directory / "rule/script.log")
    assert re.search(rf"^{TIME} \[\w+,\d+\] - \[script/D1\]=====", script_log, re.MULTILINE)
    assert " INFO  script - " not in script_log
    assert "[script/D1]=====+>规则引擎执行前" in _read(directory / "sys-info.log")
    logging.getLogger("fastbee.sys-user").info("the user operation")
    assert "the user operation" in _read(directory / "sys-user.log")


def test_a_rolled_file_is_named_as_logback_names_it(configured) -> None:
    directory, _console = configured
    for handler in logging.getLogger("script").handlers:
        rolled = handler.namer(str(directory / "rule" / "script.log.2026-12-25"))
        assert rolled == str(directory / "rule" / "script.2026-12-25.log")
