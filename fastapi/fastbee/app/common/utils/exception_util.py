"""com.fastbee.common.utils.ExceptionUtil (springboot/fastbee-common/src/main/java/com/fastbee/common/utils/ExceptionUtil.java):
错误信息处理类."""

from __future__ import annotations

from fastbee.web.errors import stack_trace


class ExceptionUtil:
    @staticmethod
    def getExceptionMessage(e: BaseException) -> str:
        """获取exception的详细错误信息: what printStackTrace writes for it."""
        return stack_trace(e)
