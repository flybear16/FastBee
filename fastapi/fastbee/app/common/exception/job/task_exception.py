"""com.fastbee.common.exception.job.TaskException (springboot/fastbee-common/src/main/java/com/fastbee/common/exception/job/TaskException.java):
a checked exception with a Code.  The handler reports it as it reports any Exception, by its message."""

from fastbee.web.errors import JavaError


class TaskException(JavaError):
    class Code:
        TASK_EXISTS = "TASK_EXISTS"
        NO_TASK_EXISTS = "NO_TASK_EXISTS"
        TASK_ALREADY_STARTED = "TASK_ALREADY_STARTED"
        UNKNOWN = "UNKNOWN"
        CONFIG_ERROR = "CONFIG_ERROR"
        TASK_NODE_NOT_AVAILABLE = "TASK_NODE_NOT_AVAILABLE"

    def __init__(self, message: str, code: str):
        super().__init__(message, "com.fastbee.common.exception.job.TaskException")
        self.code = code
