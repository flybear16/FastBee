"""The ruleEngine plug's bean assembly: LiteFlow's FlowExecutor bean, which FlowLogExecutor
injects.  The script SPI executor itself is built with it."""

from __future__ import annotations

from fastbee.web import container


def wire() -> None:
    """Build the LiteFlow slice once, the way the starter's beans register."""
    container.register("com.yomahub.liteflow.core.FlowExecutor", _flow_executor())


def _flow_executor():
    from fastbee.app.ruleEngine.core.flow_executor import FlowExecutor

    return FlowExecutor()
