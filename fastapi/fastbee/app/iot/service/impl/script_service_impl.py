"""com.fastbee.iot.service.impl.ScriptServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/ScriptServiceImpl.java):
规则引擎脚本: CRUD with the security checks and the script log tail.  validate, insert and
update compile the text with the compiler the runtime executes with (Python, by the owner's
decision); a script that does not compile is refused with the compiler's message."""

from __future__ import annotations

from pathlib import Path

from fastbee.app.common.utils import date_utils, security_utils, string_utils
from fastbee.app.iot.domain.script import Script
from fastbee.app.iot.ruleEngine.security.script_security_validator import ScriptSecurityValidator
from fastbee.app.iot.util.snowflake_id_worker import SnowflakeIdWorker
from fastbee.app.ruleEngine.security.business_script_interceptor import compile_source
from fastbee.mybatis.tx import transactional
from fastbee.web import container
from fastbee.web.errors import ServiceException
from fastbee.web.text import java_str

_SCRIPT_TYPES = {
    "script": True,
    "boolean_script": True,
    "if_script": True,
    "switch_script": True,
    "for_script": True,
}


class ScriptServiceImpl:
    def __init__(self) -> None:
        self.ruleScriptMapper = container.bean("com.fastbee.iot.mapper.ScriptMapper")
        self.scriptSecurityValidator = ScriptSecurityValidator()
        self.snowflake = SnowflakeIdWorker(1)  # IdUtil.createSnowflake(1, 1)

    @property
    def flowExecutor(self):  # noqa: N802  # @Resource FlowExecutor, resolved on first use: the executor builds this service
        return container.bean("com.yomahub.liteflow.core.FlowExecutor")

    def selectRuleScriptById(self, scriptId: str | None) -> Script | None:  # noqa: N802
        return self.ruleScriptMapper.selectRuleScriptById(scriptId)

    def selectRuleScriptLog(self, type: str, id: str) -> str:  # noqa: A002, N802
        """The last 500 lines of <log.path>/rule/<type>.log that carry the request id, oldest
        first.  The file exists on the backend (logback creates it empty at boot); the tail here
        reads the same file from the configured path."""
        lines: list[str] = []
        path = Path(_log_path()) / "rule" / (type + ".log")
        try:
            with path.open("rb") as handle:
                raw = handle.read().decode("utf-8", "replace")
            for line in reversed(raw.splitlines()):
                if len(lines) >= 500:
                    break
                if (type + "/" + id) in line:
                    lines.append(line)
        except OSError:  # java.io.IOException, the catch the Java method has
            return "暂无日志,详情如下：\n" + _io_error_text(path)
        lines.reverse()
        return "\n".join(lines)

    def selectRuleScriptList(self, ruleScript: Script) -> list:  # noqa: N802
        sys_user = security_utils.getLoginUser().user
        for role in sys_user.roles:
            if role.roleKey == "general" or role.roleKey == "tenant":
                ruleScript.userId = sys_user.userId
                break
        return self.ruleScriptMapper.selectRuleScriptList(ruleScript)

    def selectRuleScriptIdArray(self, scriptCondition) -> list:  # noqa: N802
        return self.ruleScriptMapper.selectRuleScriptIdArray(scriptCondition)

    @transactional
    def insertRuleScript(self, ruleScript: Script) -> int:  # noqa: N802
        ruleScript.scriptData = replace_allow_package(ruleScript.scriptData)
        self._assertScriptSafe(ruleScript)
        if ruleScript.enable is None:
            ruleScript.enable = 1
        compiled = compile_source(ruleScript.scriptData)
        ruleScript.scriptId = "D" + str(self.snowflake.nextId())
        sys_user = security_utils.getLoginUser().user
        ruleScript.userId = sys_user.userId
        ruleScript.userName = sys_user.userName
        ruleScript.createTime = date_utils.getNowDate()
        rows = self.ruleScriptMapper.insertRuleScript(ruleScript)
        if rows == 1:
            self._publishAfterCommit(ruleScript, compiled)
        return rows

    @transactional
    def updateRuleScript(self, ruleScript: Script) -> int:  # noqa: N802
        sys_user = security_utils.getLoginUser().user
        existing = self.ruleScriptMapper.selectRuleScriptById(ruleScript.scriptId)
        if existing is None:
            raise ServiceException("规则脚本不存在：" + java_str(ruleScript.scriptId))
        if not sys_user.admin and sys_user.userId != existing.userId:
            raise ServiceException("无权修改他人创建的规则脚本")
        if ruleScript.scriptData is None:
            ruleScript.scriptData = existing.scriptData
        if ruleScript.scriptLanguage is None:
            ruleScript.scriptLanguage = existing.scriptLanguage
        if ruleScript.enable is None:
            ruleScript.enable = existing.enable
        if ruleScript.scriptType is None:
            ruleScript.scriptType = existing.scriptType
        if ruleScript.scriptPurpose is None:
            ruleScript.scriptPurpose = existing.scriptPurpose
        if ruleScript.scriptName is None:
            ruleScript.scriptName = existing.scriptName
        ruleScript.scriptData = replace_allow_package(ruleScript.scriptData)
        self._assertScriptSafe(ruleScript)
        compiled = compile_source(ruleScript.scriptData)
        ruleScript.scriptId = existing.scriptId
        ruleScript.userId = None
        ruleScript.userName = None
        ruleScript.updateTime = date_utils.getNowDate()
        result = self.ruleScriptMapper.updateRuleScript(ruleScript)
        if result == 1:
            self._publishAfterCommit(ruleScript, compiled)
        return result

    def _publishAfterCommit(self, ruleScript: Script, compiled) -> None:  # noqa: N803
        """publishAfterCommit, once the row is written: an enabled script is installed in the
        script executor (LiteFlow's node and its compiled class), a disabled one unloaded.  The
        rule path reads the row fresh besides, so the registry is the SPI's shape only."""
        executor = container.bean("com.fastbee.ruleEngine.security.SecureGroovyScriptExecutor").init()
        if ruleScript.enable != 1:
            executor.unLoad(ruleScript.scriptId)
            return
        executor.install(ruleScript.scriptId, (ruleScript.scriptData, compiled))

    @transactional
    def deleteRuleScriptByIds(self, ids: list) -> int:  # noqa: N802
        user = security_utils.getLoginUser().user
        for id in ids:
            script = self.ruleScriptMapper.selectRuleScriptById(id)
            if script is None or (not user.admin and user.userId != script.userId):
                raise ServiceException("无权删除该规则脚本")
        result = self.ruleScriptMapper.deleteRuleScriptByIds(ids)
        if result > 0:
            executor = container.bean("com.fastbee.ruleEngine.security.SecureGroovyScriptExecutor").init()
            for id in ids:
                executor.unLoad(id)  # afterCommit: the chain can no longer resolve the node
        return result

    @transactional
    def deleteRuleScriptById(self, id: str) -> int:  # noqa: N802
        return self.deleteRuleScriptByIds([id])

    def validateScript(self, ruleScript: Script) -> object:  # noqa: N802
        from fastbee.web.jackson import AjaxResult

        script_data = replace_allow_package(ruleScript.scriptData)
        language = "groovy" if string_utils.isEmpty(ruleScript.scriptLanguage) else ruleScript.scriptLanguage
        error = self.scriptSecurityValidator.validateLanguage(language)
        if error is None:
            error = self.scriptSecurityValidator.validateScriptData(script_data)
        if error is not None:
            return AjaxResult.success("验证失败，错误信息：" + error, False)
        return AjaxResult.success("验证成功，脚本的实际执行情况可以查看后端日志文件", True)

    def _assertScriptSafe(self, ruleScript: Script) -> None:
        if ruleScript.scriptLanguage is not None:
            ruleScript.scriptLanguage = ruleScript.scriptLanguage.strip().lower()
        error = self.scriptSecurityValidator.validateLanguage(ruleScript.scriptLanguage)
        if error is not None:
            raise ServiceException(error)
        if string_utils.isEmpty(ruleScript.scriptType):
            ruleScript.scriptType = "boolean_script" if ruleScript.scriptPurpose == 2 else "script"
        if ruleScript.scriptType not in _SCRIPT_TYPES:
            raise ServiceException("不支持的规则脚本类型：" + str(ruleScript.scriptType))
        error = self.scriptSecurityValidator.validateScriptData(ruleScript.scriptData)
        if error is not None:
            raise ServiceException(error)


def replace_allow_package(scriptData: str | None) -> str | None:  # noqa: N802
    """replaceAllowPackage: the backend returns the source unchanged."""
    return scriptData


def _log_path() -> str:
    """loggerContext.getProperty("log.path"): the logback property, D:/logs on this deployment."""
    from fastbee.settings import settings

    return settings.get("log.path", "D:/logs")


def _io_error_text(path: Path) -> str:
    """e.toString() of the IOException a missing file raises: the Java class and its message."""
    return f"java.io.FileNotFoundException: {path} (No such file or directory)"
