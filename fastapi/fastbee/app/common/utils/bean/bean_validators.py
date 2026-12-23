"""com.fastbee.common.utils.bean.BeanValidators (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/bean/BeanValidators.java)."""

from __future__ import annotations

from typing import Any

from fastbee.web import validation
from fastbee.web.errors import JavaError


class ConstraintViolationException(JavaError):
    """javax.validation.ConstraintViolationException: its message joins each violation as
    property path, a colon and the violation's message, with commas."""

    def __init__(self, violations: list[tuple[str, str]]):
        super().__init__(
            ",".join(f"{path}:{text}" for path, text in violations),
            "javax.validation.ConstraintViolationException",
        )
        self.violations = violations


def validateWithException(validator: Any, obj: Any, *groups: Any) -> None:  # noqa: N802
    """validate(obj, groups); a violation is a ConstraintViolationException."""
    from fastbee.app.common.utils.security_utils import getLanguage

    failed = validation.violations(obj, language=getLanguage())
    if failed:
        raise ConstraintViolationException(failed)
