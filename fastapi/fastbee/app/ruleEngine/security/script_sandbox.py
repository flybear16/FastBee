"""com.fastbee.ruleEngine.security.ScriptSandbox (springboot/fastbee-plugs/fastbee-ruleEngine/src/main/java/com/fastbee/ruleEngine/security/ScriptSandbox.java):
the compatibility facade — the mandatory compiler and the per-invocation policy (the
interceptor module) enforce security, the facade just runs the action.  ``script.sandbox.enabled``
may not turn it off."""

from __future__ import annotations


class ScriptSandbox:
    def __init__(self) -> None:
        # @Value("${script.sandbox.enabled:true}") — 不允许关闭规则脚本安全校验
        self.enabled = True
        self.allowNetwork = True  # noqa: N815

    def call(self, action):
        return action()

    def run(self, action) -> None:
        action()
