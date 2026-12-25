"""com.fastbee.iot.service.impl.SceneServiceImpl (springboot/fastbee-service/fastbee-iot-service/src/main/java/com/fastbee/iot/service/impl/SceneServiceImpl.java):
场景联动: the scene row with its derived rule scripts, the LiteFlow chain name and EL built from
the triggers and actions.  dynamicBuildRule's LiteFlow registration has no HTTP or database
effect and comes with the runtime (P4); the scheduler's side of a timing trigger is real."""

from __future__ import annotations

import logging
import threading

from fastbee.app.common.utils import date_utils, security_utils, string_utils
from fastbee.app.data.quartz.cron_utils import CronUtils
from fastbee.app.iot.domain.scene import Scene
from fastbee.app.iot.domain.script import Script
from fastbee.app.iot.model.script_template import ScriptTemplate
from fastbee.mybatis.tx import transactional
from fastbee.web import container
from fastbee.web.errors import NullPointerException

log = logging.getLogger("fastbee")


class _HutoolSnowflake:
    """IdUtil.getSnowflake(1, 1): hutool's layout, one instance per (worker, datacenter) pair."""

    _instance = None

    def __init__(self) -> None:
        self.sequence = 0
        self.last_timestamp = -1
        self._lock = threading.Lock()

    @classmethod
    def instance(cls) -> "_HutoolSnowflake":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def nextId(self) -> int:  # noqa: N802
        import time

        with self._lock:
            timestamp = int(time.time() * 1000)
            if timestamp < self.last_timestamp:
                timestamp = self.last_timestamp  # hutool throws; the drift never happens here
            if timestamp == self.last_timestamp:
                self.sequence = (self.sequence + 1) & 0xFFF
                if self.sequence == 0:
                    timestamp += 1
            else:
                self.sequence = 0
            self.last_timestamp = timestamp
            return (timestamp - 1288834974657) << 22 | 1 << 17 | 1 << 12 | self.sequence


class SceneServiceImpl:
    def __init__(self) -> None:
        self.scheduler = container.bean("org.quartz.Scheduler")
        self.redisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.sceneMapper = container.bean("com.fastbee.iot.mapper.SceneMapper")
        self.jobService = container.bean("com.fastbee.data.service.IDeviceJobService")
        self.ruleScriptMapper = container.bean("com.fastbee.iot.mapper.ScriptMapper")
        self.sceneScriptMapper = container.bean("com.fastbee.iot.mapper.SceneScriptMapper")
        self.sceneDeviceMapper = container.bean("com.fastbee.iot.mapper.SceneDeviceMapper")

    def selectSceneBySceneId(self, sceneId: int | None) -> Scene | None:  # noqa: N802
        scene = self.sceneMapper.selectSceneBySceneId(sceneId)
        _npe(scene)  # getSceneId() on the null scene
        script_param = self._new_scene_script(scene)
        scene_scripts = self.sceneScriptMapper.selectSceneScriptList(script_param)
        device_param = self._new_scene_device(scene)
        scene_devices = self.sceneDeviceMapper.selectSceneDeviceList(device_param)
        triggers, actions = [], []
        for scene_script in scene_scripts:
            device_list = []
            for scene_device in scene_devices:
                if scene_device.scriptId == scene_script.scriptId:
                    device_list.append(scene_device.serialNumber)
            scene_script.deviceNums = device_list
            if _int(scene_script.scriptPurpose) == 2:
                triggers.append(scene_script)
            elif _int(scene_script.scriptPurpose) == 3:
                actions.append(scene_script)
        scene.triggers = triggers
        scene.actions = actions
        return scene

    def selectSceneList(self, scene: Scene) -> list:  # noqa: N802
        user = security_utils.getLoginUser().user
        for role in user.roles:
            if role.roleKey == "tenant" or role.roleKey == "general":
                scene.userId = user.userId
                break
        scene_list = self.sceneMapper.selectSceneList(scene)
        if scene_list:
            scene_id_list = [item.sceneId for item in scene_list]
            scene_script_list = self.sceneScriptMapper.listSceneScriptByPurpose(scene_id_list, 3)
            grouped: dict[int, list] = {}
            for script in scene_script_list:
                grouped.setdefault(script.sceneId, []).append(script)
            for update_scene in scene_list:
                scene_scripts = grouped.get(update_scene.sceneId)
                if scene_scripts:
                    update_scene.actionCount = len(scene_scripts)
        return scene_list

    @transactional
    def insertScene(self, scene: Scene) -> int:  # noqa: N802
        if len(scene.triggers) == 0 or len(scene.actions) == 0:
            return 0  # 场景中至少包含一个触发器或者执行动作，否则规则启动报错！
        user = security_utils.getLoginUser().user
        scene.createBy = user.userName
        scene.createTime = date_utils.getNowDate()
        scene.userId = user.userId
        scene.userName = user.userName
        if _gt90(scene.executeDelay):
            scene.executeDelay = 90
        scene.chainName = "C" + str(_HutoolSnowflake.instance().nextId())
        self.sceneMapper.insertScene(scene)
        rule_scripts: list[Script] = []
        scene_scripts: list = []
        scene_devices: list = []
        scene.elData = self._build_el_data(scene, rule_scripts, scene_scripts, scene_devices)
        self.sceneMapper.updateScene(scene)
        self.ruleScriptMapper.insertRuleScriptList(rule_scripts)
        self.sceneScriptMapper.insertSceneScriptList(scene_scripts)
        if scene_devices:
            self.sceneDeviceMapper.insertSceneDeviceList(scene_devices)
        return 1  # dynamicBuildRule registers the LiteFlow chain: the runtime (P4)

    @transactional
    def updateScene(self, scene: Scene) -> int:  # noqa: N802
        if len(scene.triggers) == 0 or len(scene.actions) == 0:
            return 0
        self.ruleScriptMapper.deleteRuleScriptBySceneIds([scene.sceneId])
        self.sceneScriptMapper.deleteSceneScriptBySceneIds([scene.sceneId])
        self.sceneDeviceMapper.deleteSceneDeviceBySceneIds([scene.sceneId])
        self.jobService.deleteJobBySceneIds([scene.sceneId])
        rule_scripts: list[Script] = []
        scene_scripts: list = []
        scene_devices: list = []
        scene.elData = self._build_el_data(scene, rule_scripts, scene_scripts, scene_devices)
        scene.updateTime = date_utils.getNowDate()
        self.sceneMapper.updateScene(scene)
        self.ruleScriptMapper.insertRuleScriptList(rule_scripts)
        self.sceneScriptMapper.insertSceneScriptList(scene_scripts)
        if scene_devices:
            self.sceneDeviceMapper.insertSceneDeviceList(scene_devices)
        return 1

    def updateStatus(self, scene: Scene) -> int:  # noqa: N802
        enable = scene.enable
        device_job_list = self.jobService.listShortJobBySceneId([scene.sceneId])
        for job in device_job_list:
            device_job = self._new_device_job()
            device_job.jobId = job.jobId
            device_job.jobGroup = job.jobGroup
            device_job.actions = "0" if enable == 1 else "1"
            try:
                self.jobService.changeStatus(device_job)
            except Exception:  # noqa: BLE001  e.printStackTrace()
                log.exception("changeStatus of the scene's job failed")
        update_scene = Scene()
        update_scene.sceneId = scene.sceneId
        update_scene.enable = enable
        return self.sceneMapper.updateScene(update_scene)

    @transactional
    def deleteSceneBySceneIds(self, sceneIds: list) -> int:  # noqa: N802
        self.ruleScriptMapper.deleteRuleScriptBySceneIds(sceneIds)
        self.sceneScriptMapper.deleteSceneScriptBySceneIds(sceneIds)
        self.sceneDeviceMapper.deleteSceneDeviceBySceneIds(sceneIds)
        self.jobService.deleteJobBySceneIds(sceneIds)
        for scene_id in sceneIds:
            self.redisCache.deleteObject("silent:" + "scene_" + str(scene_id))
        return self.sceneMapper.deleteSceneBySceneIds(sceneIds)

    # ---------------------------------------------------------------- the EL chain

    def _build_el_data(
        self, scene: Scene, rule_scripts: list[Script], scene_scripts: list, scene_devices: list
    ) -> str:
        trigger_node_count = sum(1 for x in scene.triggers if _int(x.source) != 2)
        trigger_timing_count = sum(1 for x in scene.triggers if _int(x.source) == 2)
        trigger_builder: list[str] = []
        action_builder: list[str] = []
        if trigger_node_count == 0 and trigger_timing_count != 0:
            action_builder.append({1: "THEN(", 2: "WHEN("}.get(scene.executeMode, ""))
        else:
            trigger_builder.append({1: "IF(OR(", 2: "IF(AND(", 3: "IF(NOT("}.get(scene.cond, ""))
            action_builder.append({1: ",THEN(", 2: ",WHEN("}.get(scene.executeMode, ""))
        for trigger in scene.triggers:
            script_id = self._build_trigger_action(
                trigger, 2, scene, rule_scripts, scene_scripts, scene_devices
            )
            if _int(trigger.source) != 2:
                trigger_builder.append(script_id + ",")
        if trigger_node_count > 0:
            text = "".join(trigger_builder)
            trigger_builder = [text[: text.rindex(",")] + ")"]
        for action in scene.actions:
            script_id = self._build_trigger_action(
                action, 3, scene, rule_scripts, scene_scripts, scene_devices
            )
            action_builder.append(script_id + ",")
        if scene.actions:
            text = "".join(action_builder)
            action_builder = [text[: text.rindex(",")]]
        if string_utils.isEmpty("".join(trigger_builder)):
            action_builder.append(")")
            return "".join(action_builder)
        action_builder.append("))")
        el_data = "".join(trigger_builder) + "".join(action_builder)
        if trigger_node_count == 1:
            if "AND(" in el_data:
                el_data = el_data.replace("AND(", "").replace("),", ",")
            elif "OR(" in el_data:
                el_data = el_data.replace("OR(", "").replace("),", ",")
        return el_data

    def _build_trigger_action(
        self,
        scene_script,
        script_purpose: int,
        scene: Scene,
        rule_scripts: list[Script],
        scene_scripts: list,
        scene_devices: list,
    ) -> str:
        rule_script = Script()
        script_id = str(_HutoolSnowflake.instance().nextId())
        if script_purpose == 2:
            script_id = "T" + script_id
            rule_script.scriptType = "if_script"
        elif script_purpose == 3:
            script_id = "A" + script_id
            rule_script.scriptType = "script"
        rule_script.scriptId = script_id
        rule_script.scriptName = script_id
        rule_script.applicationName = "fastbee"
        rule_script.scriptLanguage = "groovy"
        user = security_utils.getLoginUser().user
        rule_script.userId = user.userId
        rule_script.userName = user.userName
        rule_script.scriptPurpose = script_purpose
        rule_script.enable = 1
        rule_script.scriptOrder = 0
        rule_script.scriptEvent = 0
        rule_script.scriptAction = 0
        rule_script.sceneId = scene.sceneId
        rule_script.createBy = user.userName
        rule_script.createTime = date_utils.getNowDate()
        if scene_script.deviceNums is None:  # String.join(",", null) is a NullPointerException
            raise NullPointerException(None)
        device_num_join = ",".join(scene_script.deviceNums)
        template = ScriptTemplate(
            sceneId=scene.sceneId,
            scriptId=script_id,
            type=_int(scene_script.type),
            source=_int(scene_script.source),
            silent=_zero(scene.silentPeriod),
            delay=_zero(scene.executeDelay),
            cond=_zero(scene.cond),
            purpose=_zero(scene_script.scriptPurpose),
            id=scene_script.id,
            value=scene_script.value,
            operator="=" if string_utils.isEmpty(scene_script.operator) else scene_script.operator,
            deviceNums=device_num_join,
            productId=scene_script.productId,
        )
        import fastbee.fastjson as fastjson

        data = 'String json ="%s";\nsceneContext.process(json);' % _escape_java(
            fastjson.dumps(template, class_names=False)
        )
        rule_script.scriptData = data
        if _int(scene_script.source) != 2:
            rule_scripts.append(rule_script)
        if script_purpose == 2:
            if _int(scene_script.source) == 1:
                for serial in scene_script.deviceNums:
                    scene_device = self._new_scene_device(None)
                    scene_device.sceneId = scene.sceneId
                    scene_device.scriptId = script_id
                    scene_device.source = scene_script.source
                    scene_device.serialNumber = serial
                    scene_device.productId = 0
                    scene_device.productName = ""
                    scene_device.type = script_purpose
                    scene_devices.append(scene_device)
            elif _int(scene_script.source) == 2:
                self._create_scene_task(scene, scene_script)
            elif _int(scene_script.source) == 3:
                scene_device = self._new_scene_device(None)
                scene_device.sceneId = scene.sceneId
                scene_device.scriptId = script_id
                scene_device.source = scene_script.source
                scene_device.serialNumber = ""
                scene_device.productId = scene_script.productId
                scene_device.productName = scene_script.productName
                scene_device.type = script_purpose
                scene_devices.append(scene_device)
        elif script_purpose == 3:
            if _int(scene_script.source) == 1:
                for serial in scene_script.deviceNums:
                    scene_device = self._new_scene_device(None)
                    scene_device.sceneId = scene.sceneId
                    scene_device.scriptId = script_id
                    scene_device.source = scene_script.source
                    scene_device.serialNumber = serial
                    scene_device.productId = 0
                    scene_device.productName = ""
                    scene_device.type = script_purpose
                    scene_devices.append(scene_device)
            elif _int(scene_script.source) == 2:
                self._create_scene_task(scene, scene_script)
            elif _int(scene_script.source) == 3:
                scene_device = self._new_scene_device(None)
                scene_device.sceneId = scene.sceneId
                scene_device.scriptId = script_id
                scene_device.source = scene_script.source
                scene_device.serialNumber = ""
                scene_device.productId = scene_script.productId
                scene_device.productName = scene_script.productName
                scene_device.type = script_purpose
                scene_devices.append(scene_device)
        # 构建场景脚本集合
        scene_script.sceneId = scene.sceneId
        scene_script.scriptId = script_id
        scene_script.createTime = date_utils.getNowDate()
        scene_script.createBy = user.userName
        scene_script.operator = "=" if string_utils.isEmpty(scene_script.operator) else scene_script.operator
        scene_scripts.append(scene_script)
        return script_id

    def _create_scene_task(self, scene: Scene, scene_script) -> None:
        try:
            if not CronUtils.isValid(scene_script.cronExpression):
                raise Exception("新增场景联动定时任务失败，Cron表达式不正确")
            device_job = self._new_device_job()
            device_job.jobName = "场景联动定时触发"
            device_job.jobType = 3
            device_job.jobGroup = "DEFAULT"
            device_job.concurrent = "1"
            device_job.misfirePolicy = "2"
            device_job.status = "0" if scene.enable == 1 else "1"
            device_job.cronExpression = scene_script.cronExpression
            device_job.isAdvance = scene_script.isAdvance
            device_job.sceneId = scene.sceneId
            device_job.deviceName = "场景联动定时触发"
            self.jobService.insertJob(device_job)
        except Exception:  # noqa: BLE001  e.printStackTrace()
            log.exception("insertJob of the scene's timer job failed")

    @staticmethod
    def _new_scene_script(scene: Scene | None):
        from fastbee.app.iot.domain.scene_script import SceneScript

        param = SceneScript()
        if scene is not None:
            param.sceneId = scene.sceneId
        return param

    @staticmethod
    def _new_scene_device(scene: Scene | None):
        from fastbee.app.iot.domain.scene_device import SceneDevice

        param = SceneDevice()
        if scene is not None:
            param.sceneId = scene.sceneId
        return param

    @staticmethod
    def _new_device_job():
        from fastbee.app.iot.domain.device_job import DeviceJob

        return DeviceJob()


def _npe(scene: Scene | None) -> None:
    if scene is None:
        raise NullPointerException(None)


def _int(value: int | None) -> int:
    if value is None:  # unboxed
        raise NullPointerException(None)
    return value


def _zero(value: int | None) -> int:
    return 0 if value is None else value


def _gt90(value: int | None) -> bool:
    if value is None:  # unboxed by >
        raise NullPointerException(None)
    return value > 90


def _escape_java(text: str | None) -> str:
    """StringEscapeUtils.escapeJava: ASCII output, the java escapes for control characters and
    quotes, \\uXXXX for everything above 0x7e."""
    if text is None:
        return ""
    out: list[str] = []
    for char in text:
        code = ord(char)
        if char == '"':
            out.append('\\"')
        elif char == "\\":
            out.append("\\\\")
        elif code == 8:
            out.append("\\b")
        elif code == 9:
            out.append("\\t")
        elif code == 10:
            out.append("\\n")
        elif code == 12:
            out.append("\\f")
        elif code == 13:
            out.append("\\r")
        elif 0x20 <= code <= 0x7E:
            out.append(char)
        else:
            out.append("\\u%04x" % code)
    return "".join(out)
