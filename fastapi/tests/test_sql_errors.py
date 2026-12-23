"""The Spring translation of a failed statement, checked on messages the Java backend answered:
the last line of each recorded message is what SQLErrorCodeSQLExceptionTranslator and its two
fallbacks make of the driver's exception (fastbee/mybatis/sql_errors.py, spring())."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from fastbee.db.engine import SqlError
from fastbee.mybatis import sql_errors

BASELINE = json.loads(
    (Path(__file__).resolve().parents[1] / "docs" / "baseline" / "write.json").read_text("utf-8")
)

# the error code and the case that met it: 1364 a NOT NULL column without a default and 1062 a
# duplicate key (both in Spring's error-code list), 1048 a NOT NULL violation outside the list
# (the subclass translator takes it), 1406 a value too long (MysqlDataTruncation, the SQLSTATE
# translator takes it)
# {error code: (case, SQLSTATE the server reports, Spring's exception class)}
RECORDED = {
    1364: (
        "POST /system/menu [add-blank]",
        "HY000",
        "org.springframework.dao.DataIntegrityViolationException",
    ),
    1062: (
        "PUT /system/role/authUser/selectAll [dup]",
        "23000",
        "org.springframework.dao.DuplicateKeyException",
    ),
    1048: (
        "PUT /system/user/authRole [no-role]",
        "23000",
        "org.springframework.dao.DataIntegrityViolationException",
    ),
    1406: (
        "POST /system/notice [add-type-too-long]",
        "22001",
        "org.springframework.dao.DataIntegrityViolationException",
    ),
}


def recorded_message(case: str) -> str:
    message = BASELINE[case]["json"]["msg"]
    assert message and message.startswith("\n### Error updating database."), case
    return message


def parts(message: str) -> tuple[str, str, str, str]:
    """(task, reason, cause, exception): the PersistenceException's text, the driver's message, its
    toString() and its class, as the first seven lines of the message name them."""
    lines = message.split("\n")
    cause = next(line[len("### Cause: ") :] for line in lines if line.startswith("### Cause: "))
    exception, _, reason = cause.partition(": ")  # "Data truncation: ..." stays in the reason
    return "\n".join(lines[:-1]) + "\n", reason, cause, exception


@pytest.mark.parametrize("errno", sorted(RECORDED))
def test_spring_answers_the_recorded_message_for_this_error_code(errno: int) -> None:
    case, state, klass = RECORDED[errno]
    message = recorded_message(case)
    task, reason, cause, exception = parts(message)
    text, name = sql_errors.spring(task, SqlError(errno, reason, state), reason, cause, exception)
    assert name == klass
    assert text == message
