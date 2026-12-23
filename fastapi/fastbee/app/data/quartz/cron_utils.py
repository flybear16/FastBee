"""com.fastbee.data.quartz.CronUtils (springboot/fastbee-open-api/src/main/java/com/fastbee/data/quartz/CronUtils.java):
the Quartz cron expression read, refused by its message, and its next fire time."""

from __future__ import annotations

import datetime as dt

from fastbee.quartz import CronExpression, ParseException
from fastbee.web.errors import JavaError
from fastbee.web.jackson import APP_TZ


class CronUtils:
    @staticmethod
    def isValid(cronExpression: str | None) -> bool:  # noqa: N802
        """Whether the expression parses; a null one is a NullPointerException, as in Java."""
        return CronExpression.is_valid_expression(cronExpression)

    @staticmethod
    def getInvalidMessage(cronExpression: str | None) -> str | None:  # noqa: N802
        """Why the expression does not parse, or None when it does."""
        try:
            CronExpression(cronExpression)
        except ParseException as error:
            return error.message
        return None

    @staticmethod
    def getNextExecution(cronExpression: str | None) -> dt.datetime | None:  # noqa: N802
        """The next fire time after now; an expression that does not parse is an IllegalArgumentException."""
        try:
            cron = CronExpression(cronExpression)
        except ParseException as error:
            raise JavaError(error.message, "java.lang.IllegalArgumentException") from None
        return cron.get_next_valid_time_after(dt.datetime.now(APP_TZ))
