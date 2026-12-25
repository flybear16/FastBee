"""com.fastbee.quartz.task.RyTask (springboot/fastbee-plugs/fastbee-quartz/src/main/java/com/fastbee/quartz/task/RyTask.java):
定时任务调度测试 — the demo target of the invoke-target whitelist; its runs only print."""

from __future__ import annotations

from fastbee.app.common.utils import string_utils


class RyTask:
    __java_name__ = "com.fastbee.quartz.task.RyTask"

    def ryMultipleParams(self, s: str, b: bool, lng: int, d: float, i: int) -> None:  # noqa: N802, A002
        # the Java parameters are (String s, Boolean b, Long l, Double d, Integer i); the ambiguous
        # one is spelled out here
        print(
            string_utils.format(
                "执行多参方法： 字符串类型{}，布尔类型{}，长整型{}，浮点型{}，整形{}", s, b, lng, d, i
            )
        )

    def ryParams(self, params: str) -> None:  # noqa: N802, A003
        print("执行有参方法：" + params)

    def ryNoParams(self) -> None:  # noqa: N802
        print("执行无参方法")
