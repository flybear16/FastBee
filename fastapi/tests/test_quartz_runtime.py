"""The runtime parts of unit R3a: the Scheduler that fires (with an injected clock), the misfire
instructions, the run-now trigger, the sys_job_log row of a run, the blocked disallow-concurrent
job, DeviceJobServiceImpl.init with rows that cannot be scheduled, and the device job's three
types of publishes.  (RuoYi's concurrent column: "0" allows concurrent execution — the
QuartzJobExecution class; anything else is the DisallowConcurrentExecution one.)"""

from __future__ import annotations

import datetime as dt
import threading
import time

import pytest

import fastbee.quartz as quartz_module
from fastbee.app.common.constant import schedule_constants as ScheduleConstants
from fastbee.app.common.exception.job.task_exception import TaskException
from fastbee.app.common.utils.gateway.mq.topics_utils import TopicsUtils
from fastbee.app.data.quartz.job_invoke_util import JobInvokeUtil as DeviceJobInvokeUtil
from fastbee.app.data.quartz.quartz_job_execution import QuartzJobExecution as DeviceQuartzExecution
from fastbee.app.data.service.impl.device_job import DeviceJob as DeviceJobComponent
from fastbee.app.data.service.impl.device_job_service_impl import DeviceJobServiceImpl
from fastbee.app.framework.mybatis.helper import data_base_helper
from fastbee.app.iot.domain.device import Device
from fastbee.app.iot.domain.device_job import DeviceJob
from fastbee.app.iot.model.device_status_vo import DeviceStatusVO
from fastbee.app.mqtt.manager.session_manger import SessionManger
from fastbee.app.mqtt.service.impl.mqtt_message_publish_impl import MqttMessagePublishImpl
from fastbee.app.quartz.domain.sys_job import SysJob
from fastbee.app.quartz.domain.sys_job_log import SysJobLog
from fastbee.app.quartz.util.quartz_job_execution import QuartzJobExecution as SystemQuartzExecution
from fastbee.app.quartz.util.schedule_utils import ScheduleUtils
from fastbee.quartz import (
    CronScheduleBuilder,
    JobBuilder,
    JobDetail,
    JobExecutionContext,
    JobKey,
    Scheduler,
    TriggerBuilder,
    TriggerKey,
)
from fastbee.web import container
from fastbee.web.errors import JavaError

TZ = dt.timezone(dt.timedelta(hours=8))


class Clock:
    """The injected clock: new Date() is whatever the test set it to."""

    def __init__(self, start: str) -> None:
        self.now = dt.datetime.fromisoformat(start).replace(tzinfo=TZ)

    def __call__(self) -> dt.datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += dt.timedelta(seconds=seconds)


@pytest.fixture
def clock() -> Clock:
    clock = Clock("2026-12-25T10:00:00")
    quartz_module.set_clock(clock)
    yield clock
    quartz_module.reset_clock()


class _Recording:
    """The bean the log service, the publish client and the device service stand in for."""

    def __init__(self) -> None:
        self.rows: list[SysJobLog] = []
        self.frames: list[tuple] = []
        self.updated: list = []
        self.pushed: list = []

    # ISysJobLogService
    def addJobLog(self, jobLog: SysJobLog) -> None:  # noqa: N802
        self.rows.append(jobLog)

    # PubMqttClient.publish(qos, retain, topic, payload)
    def publish(self, qos: int, retain: bool, topic: str, payload) -> None:
        self.frames.append((qos, retain, topic, payload))

    def updateDeviceStatus(self, device) -> int:  # noqa: N802
        self.updated.append((device.serialNumber, device.status))
        return 1

    def updateDeviceStatusAndLocation(self, device, ipAddress) -> int:  # noqa: N802
        self.updated.append((device.serialNumber, device.status, ipAddress))
        return 1

    def pushDeviceStatus(self, device, status) -> None:  # noqa: N802
        self.pushed.append((device.serialNumber, status.type))


@pytest.fixture
def recording() -> _Recording:
    return _Recording()


class _ScriptStub:
    """IScriptService: no scripts, so a rule pass is a pass-through (unit R3b's RuleProcess)."""

    def selectRuleScriptIdArray(self, condition):
        return []

    def selectRuleScriptById(self, scriptId):
        return None


class _ProductStub:
    def getProtocolBySerialNumber(self, serialNumber):
        return None


class _CacheStub:
    def containsKey(self, key):
        return False

    def getCacheObject(self, key):
        return None

    def setCacheObject(self, key, value, timeout=None, timeUnit=None):
        pass


class _Beans:
    """The container bean lookup of the test: the names the test registered, and an error naming
    the bean anything else asks for.  The rule-script chain (unit R3b) builds itself over stubs,
    since the platform publish beans now hold a RuleProcess."""

    def __init__(self, **beans) -> None:
        self.beans = beans

    def __call__(self, name: str):
        if name not in self.beans:
            self._rule_chain(name)
        if name not in self.beans:
            raise KeyError(f"the test did not register a stand-in for {name}")
        return self.beans[name]

    def _rule_chain(self, name: str) -> None:
        from fastbee.app.ruleEngine.core.flow_executor import FlowExecutor
        from fastbee.app.ruleEngine.core.flow_log_executor import FlowLogExecutor
        from fastbee.app.ruleEngine.security.script_sandbox import ScriptSandbox
        from fastbee.app.ruleEngine.security.secure_groovy_script_executor import (
            SecureGroovyScriptExecutor,
        )

        chain = {
            "com.fastbee.iot.service.IScriptService": _ScriptStub(),
            "com.fastbee.iot.service.IProductService": _ProductStub(),
            "com.fastbee.common.core.redis.RedisCache": _CacheStub(),
            "com.fastbee.ruleEngine.security.ScriptSandbox": ScriptSandbox(),
            "com.fastbee.ruleEngine.security.SecureGroovyScriptExecutor": SecureGroovyScriptExecutor(),
        }
        if name in chain or name == "com.fastbee.iot.ruleEngine.RuleProcess":
            self.beans.update(chain)
            self.beans.setdefault("com.yomahub.liteflow.core.FlowExecutor", FlowExecutor())
            self.beans.setdefault("com.fastbee.ruleEngine.core.FlowLogExecutor", FlowLogExecutor())
            if name == "com.fastbee.iot.ruleEngine.RuleProcess":
                from fastbee.app.iot.ruleEngine.rule_process import RuleProcess

                self.beans.setdefault(name, RuleProcess())


class _Echo:
    """The job class stand-in for a scheduled firing: it records the properties and the fire time."""

    calls: list[tuple] = []

    def execute(self, context) -> None:
        properties = context.getMergedJobDataMap().get(ScheduleConstants.TASK_PROPERTIES)
        name = properties.get("name") if isinstance(properties, dict) else properties.jobName
        _Echo.calls.append((name, context.getFireTime().strftime("%H:%M:%S")))


class _BlockingJob:
    """A job execution the test holds open, to see who else is allowed to fire."""

    entered: list[str] = []
    left: list[str] = []
    release = threading.Event()

    def execute(self, context) -> None:
        _BlockingJob.entered.append(context.getFireTime().strftime("%H:%M:%S"))
        _BlockingJob.release.wait(5)
        _BlockingJob.left.append(context.getFireTime().strftime("%H:%M:%S"))


@pytest.fixture
def clean_threads(clock: Clock):
    """The schedulers a test built are stopped, and the recorders emptied, when it ends."""
    schedulers: list[Scheduler] = []
    _Echo.calls.clear()
    _BlockingJob.entered.clear()
    _BlockingJob.left.clear()
    _BlockingJob.release.set()
    def make(job_factory=None) -> Scheduler:
        scheduler = Scheduler(clock=clock, job_factory=job_factory)
        schedulers.append(scheduler)
        return scheduler

    yield make
    for scheduler in schedulers:
        scheduler.stop()
    quartz_module.reset_clock()


def make_scheduler(clock: Clock, job_factory=None) -> Scheduler:
    return Scheduler(clock=clock, job_factory=job_factory)


def schedule(scheduler: Scheduler, job_id: int, cron: str, misfire: str = "0", concurrent: str = "1"):
    """A job and trigger built the way ScheduleUtils does, with the RuoYi misfire mapping."""
    job = SysJob()
    job.jobId = job_id
    job.jobName = f"job{job_id}"
    job.jobGroup = "DEFAULT"
    job.invokeTarget = "ryTask.ryNoParams"
    job.cronExpression = cron
    job.misfirePolicy = misfire
    job.concurrent = concurrent
    job.status = "0"
    job_class = (
        "com.fastbee.quartz.util.QuartzJobExecution"
        if concurrent == "0"
        else "com.fastbee.quartz.util.QuartzDisallowConcurrentExecution"
    )
    job_detail = JobBuilder.newJob(job_class).withIdentity(JobKey(f"TASK_CLASS_NAME{job_id}", "DEFAULT")).build()
    builder = CronScheduleBuilder.cronSchedule(cron)
    builder = ScheduleUtils.handleCronScheduleMisfirePolicy(job, builder)
    trigger = (
        TriggerBuilder.newTrigger()
        .withIdentity(TriggerKey(f"TASK_CLASS_NAME{job_id}", "DEFAULT"))
        .withSchedule(builder)
        .build()
    )
    job_detail.job_data_map[ScheduleConstants.TASK_PROPERTIES] = job
    scheduler.scheduleJob(job_detail, trigger)
    return job_detail, trigger


def settle(seconds: float = 2.0, until=None) -> None:
    """Let the scheduler thread and the workers run what is due."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if until is not None and until():
            return
        time.sleep(0.02)


# ---------------------------------------------------------------- firing


def test_scheduler_fires_the_cron_and_pauses_and_resumes(clean_threads, clock):
    scheduler = clean_threads(job_factory=lambda cls: _Echo())
    scheduler.start()
    _job, trigger = schedule(scheduler, 1, "*/5 * * * * ?")
    # the first fire time is the start time itself: getFireTimeAfter(start - 1s) lands on it
    assert trigger.next_fire_time == dt.datetime(2026, 12, 25, 10, 0, 0, tzinfo=TZ)

    clock.advance(seconds=11)  # 10:00:11: the 00, 05 and 10 slots
    settle(until=lambda: len(_Echo.calls) == 3)
    assert [call[1] for call in _Echo.calls] == ["10:00:00", "10:00:05", "10:00:10"]
    assert trigger.next_fire_time == dt.datetime(2026, 12, 25, 10, 0, 15, tzinfo=TZ)
    assert trigger.previous_fire_time == dt.datetime(2026, 12, 25, 10, 0, 10, tzinfo=TZ)

    scheduler.pauseJob(JobKey("TASK_CLASS_NAME1", "DEFAULT"))
    clock.advance(seconds=6)  # 10:00:17, the 15 slot passes
    settle(0.5)
    assert len(_Echo.calls) == 3  # a paused trigger is not acquired

    scheduler.resumeJob(JobKey("TASK_CLASS_NAME1", "DEFAULT"))
    settle(until=lambda: len(_Echo.calls) == 4)
    # the stale 10:00:15 slot, still inside the misfire threshold, fires at once
    assert _Echo.calls[3][1] == "10:00:15"
    assert len(_Echo.calls) == 4


def test_misfire_policy_ignore_runs_every_missed_slot(clean_threads, clock):
    scheduler = clean_threads(job_factory=lambda cls: _Echo())
    scheduler.start()
    _job, _trigger = schedule(scheduler, 2, "0 */1 * * * ?", misfire="1")  # every minute, ignore misfires
    clock.advance(seconds=4 * 60)  # the 10:00 slot and three more passed while the clock jumped
    settle(until=lambda: len(_Echo.calls) == 5, seconds=4)
    assert [call[1] for call in _Echo.calls] == [
        "10:00:00",
        "10:01:00",
        "10:02:00",
        "10:03:00",
        "10:04:00",
    ]  # every missed slot fires, one after another


def test_misfire_policy_fire_and_proceed_fires_once(clean_threads, clock):
    scheduler = clean_threads(job_factory=lambda cls: _Echo())
    scheduler.start()
    clock.advance(seconds=30)  # 10:00:30: the first fire, 10:01:00, is strictly in the future
    _job, _trigger = schedule(scheduler, 3, "0 */1 * * * ?", misfire="2")
    clock.advance(seconds=3 * 60 + 30)  # 10:04:00: the 10:01..10:03 slots passed while the clock jumped
    settle(until=lambda: len(_Echo.calls) == 1, seconds=4)
    assert len(_Echo.calls) == 1  # one fire now, then the schedule continues from it
    assert _Echo.calls[0][1] == "10:04:00"


def test_misfire_policy_do_nothing_skips_the_missed_slots(clean_threads, clock):
    scheduler = clean_threads(job_factory=lambda cls: _Echo())
    scheduler.start()
    clock.advance(seconds=30)  # 10:00:30: the first fire, 10:01:00, is strictly in the future
    _job, trigger = schedule(scheduler, 4, "0 */1 * * * ?", misfire="3")
    clock.advance(seconds=3 * 60 + 30)  # 10:04:00: the 10:01..10:03 slots passed while the clock jumped
    settle(until=lambda: trigger.next_fire_time == dt.datetime(2026, 12, 25, 10, 5, 0, tzinfo=TZ), seconds=4)
    assert _Echo.calls == []  # nothing fires for the past; the skipped slots land on 10:05
    assert trigger.next_fire_time == dt.datetime(2026, 12, 25, 10, 5, 0, tzinfo=TZ)


def test_misfire_policy_default_fires_once_now(clean_threads, clock):
    scheduler = clean_threads(job_factory=lambda cls: _Echo())
    scheduler.start()
    clock.advance(seconds=30)  # 10:00:30: the first fire, 10:01:00, is strictly in the future
    _job, _trigger = schedule(scheduler, 5, "0 */1 * * * ?", misfire="0")
    clock.advance(seconds=3 * 60 + 30)  # 10:04:00: the 10:01..10:03 slots passed while the clock jumped
    settle(until=lambda: len(_Echo.calls) == 1, seconds=4)
    assert len(_Echo.calls) == 1  # the smart policy of the CronTrigger resolves to fire-once-now
    assert _Echo.calls[0][1] == "10:04:00"


def test_misfire_policy_unknown_is_a_task_exception(clean_threads):
    job = SysJob()
    job.misfirePolicy = "9"
    builder = CronScheduleBuilder.cronSchedule("0 * * * * ?")
    with pytest.raises(TaskException):
        ScheduleUtils.handleCronScheduleMisfirePolicy(job, builder)


def test_run_now_fires_once_and_drops_its_trigger(clean_threads, clock):
    scheduler = clean_threads(job_factory=lambda cls: _Echo())
    scheduler.start()
    _job, _trigger = schedule(scheduler, 6, "0 30 10 * * ?")  # the cron itself fires only at 10:30
    scheduler.triggerJob(
        JobKey("TASK_CLASS_NAME6", "DEFAULT"),
        {ScheduleConstants.TASK_PROPERTIES: {"name": "run-now"}},
    )
    settle(until=lambda: len(_Echo.calls) == 1)
    assert len(_Echo.calls) == 1
    assert _Echo.calls[0][0] == "run-now"  # the one-shot's data map won the merge
    assert [str(key) for key in scheduler.triggers] == ["DEFAULT.TASK_CLASS_NAME6"]


def test_disallow_concurrent_holds_the_trigger_while_one_execution_runs(clean_threads, clock, blocking):
    _BlockingJob.release.clear()
    scheduler = clean_threads(job_factory=_blocking_factory)
    scheduler.start()
    _job, trigger = schedule(scheduler, 7, "*/1 * * * * ?", concurrent="1")  # 禁止并发
    # the 10:00:00 slot fires at once and its execution blocks on the release
    settle(until=lambda: len(_BlockingJob.entered) == 1)
    clock.advance(seconds=4)  # four slots pass while the one execution is still running
    settle(0.5)
    assert len(_BlockingJob.entered) == 1  # the job is blocked: no second firing
    assert trigger.next_fire_time < clock.now  # the trigger stays where it was
    _BlockingJob.release.set()
    settle(until=lambda: len(_BlockingJob.entered) == 5 and trigger.next_fire_time > clock.now, seconds=4)
    # the missed slots fire when the job completes, each computed from the one before it
    assert _BlockingJob.entered == ["10:00:00", "10:00:01", "10:00:02", "10:00:03", "10:00:04"]


def test_concurrent_job_overlaps_its_executions(clean_threads, clock, blocking):
    _BlockingJob.release.clear()
    scheduler = clean_threads(job_factory=_blocking_factory)
    scheduler.start()
    _job, _trigger = schedule(scheduler, 8, "*/1 * * * * ?", concurrent="0")  # 允许并发
    clock.advance(seconds=3)
    settle(until=lambda: len(_BlockingJob.entered) == 3)
    assert len(_BlockingJob.entered) == 3  # three workers run the same job at once
    _BlockingJob.release.set()


def _blocking_factory(job_class: str):
    return _BlockingJob()


@pytest.fixture
def blocking():
    yield _BlockingJob
    _BlockingJob.release.set()


# ---------------------------------------------------------------- the log row


def test_success_run_writes_the_log_row(recording, monkeypatch):
    monkeypatch.setattr(
        container,
        "bean",
        _Beans(
            **{
                "com.fastbee.quartz.service.ISysJobLogService": recording,
                "com.fastbee.quartz.task.RyTask": _RyTask(),
            }
        ),
    )
    job = SysJob()
    job.jobName = "系统默认（有参）"
    job.jobGroup = "DEFAULT"
    job.invokeTarget = "ryTask.ryParams('hi')"
    SystemQuartzExecution().execute(_context({ScheduleConstants.TASK_PROPERTIES: job}))
    assert len(recording.rows) == 1
    row = recording.rows[0]
    assert row.jobName == "系统默认（有参）"
    assert row.jobGroup == "DEFAULT"
    assert row.invokeTarget == "ryTask.ryParams('hi')"
    assert row.status == "0"
    assert row.exceptionInfo is None
    assert row.jobMessage.startswith("系统默认（有参） 总共耗时：")
    assert row.jobMessage.endswith("毫秒")
    assert row.startTime <= row.stopTime


def test_failed_run_writes_the_fail_row_cut_to_2000(recording, monkeypatch):
    monkeypatch.setattr(
        container,
        "bean",
        _Beans(
            **{
                "com.fastbee.quartz.service.ISysJobLogService": recording,
                "com.fastbee.quartz.task.RyTask": _RyTask(fail="x" * 3000),
            }
        ),
    )
    job = SysJob()
    job.jobName = "坏任务"
    job.jobGroup = "SYSTEM"
    job.invokeTarget = "ryTask.ryNoParams"
    SystemQuartzExecution().execute(_context({ScheduleConstants.TASK_PROPERTIES: job}))
    row = recording.rows[0]
    assert row.status == "1"
    assert len(row.exceptionInfo) == 2000
    assert row.exceptionInfo.startswith("java.lang.RuntimeException: ")
    assert row.jobMessage.startswith("坏任务 总共耗时：")


def test_device_flavor_log_row_names_the_device(recording, monkeypatch):
    monkeypatch.setattr(
        container, "bean", _Beans(**{"com.fastbee.quartz.service.ISysJobLogService": recording})
    )
    job = _device_job(40)
    DeviceQuartzExecution().execute(_context({ScheduleConstants.TASK_PROPERTIES: job}))
    row = recording.rows[0]
    assert row.invokeTarget == "设备40"  # the device name, not the invoke target string
    assert row.jobName == "设备任务40"


class _RyTask:
    """The ryTask bean, or one that fails with the given message."""

    __java_name__ = "com.fastbee.quartz.task.RyTask"

    def __init__(self, fail: str | None = None) -> None:
        self.fail = fail

    def ryParams(self, params: str) -> None:
        print("执行有参方法：" + params)

    def ryNoParams(self) -> None:
        if self.fail:
            raise JavaError(self.fail, "java.lang.RuntimeException")
        print("执行无参方法")


def _context(data_map: dict):
    detail = JobDetail("com.fastbee.quartz.util.QuartzJobExecution", JobKey("TASK_CLASS_NAME1", "DEFAULT"))
    detail.job_data_map.update(data_map)
    return JobExecutionContext(detail, dict(detail.job_data_map))


# ---------------------------------------------------------------- init()


class _Mapper:
    """The job mapper stand-in: the rows the test set, selected whole."""

    def __init__(self, rows: list) -> None:
        self.rows = rows

    def selectJobAll(self) -> list:
        return list(self.rows)

    def selectJobById(self, jobId):  # noqa: N802
        return next((row for row in self.rows if row.jobId == jobId), None)


def test_init_registers_the_rows_and_skips_an_illegal_target(clean_threads, monkeypatch):
    scheduler = clean_threads()
    device_job = _device_job(30, status="0", actions='[{"id":"gear","type":2,"value":"1"}]')
    paused_job = _device_job(31, status="1")
    legal = SysJob()
    legal.jobId = 50
    legal.jobName = "合法"
    legal.jobGroup = "DEFAULT"
    legal.invokeTarget = "ryTask.ryParams('ry')"
    legal.cronExpression = "0/10 * * * * ?"
    legal.misfirePolicy = "0"
    legal.concurrent = "1"
    legal.status = "0"
    illegal = SysJob()
    illegal.jobId = 51
    illegal.jobName = "非法"
    illegal.jobGroup = "DEFAULT"
    illegal.invokeTarget = "hacker.run()"
    illegal.cronExpression = "0/10 * * * * ?"
    illegal.misfirePolicy = "0"
    illegal.concurrent = "1"
    illegal.status = "0"
    monkeypatch.setattr(
        container,
        "bean",
        _Beans(
            **{
                "org.quartz.Scheduler": scheduler,
                "com.fastbee.iot.mapper.DeviceJobMapper": _Mapper([device_job, paused_job]),
                "com.fastbee.quartz.mapper.SysJobMapper": _Mapper([legal, illegal]),
            }
        ),
    )
    DeviceJobServiceImpl().init()
    keys = {str(key) for key in scheduler.jobs}
    assert keys == {"DEFAULT.TASK_CLASS_NAME30", "DEFAULT.TASK_CLASS_NAME31", "DEFAULT.TASK_CLASS_NAME50"}
    # the illegal target's row is logged and skipped
    assert "DEFAULT.TASK_CLASS_NAME51" not in keys
    # the PAUSE row is registered and its trigger paused
    assert "DEFAULT.TASK_CLASS_NAME31" in {str(key) for key in scheduler.paused}
    assert "DEFAULT.TASK_CLASS_NAME30" not in {str(key) for key in scheduler.paused}


def test_init_with_a_device_job_whose_cron_does_not_parse_propagates(clean_threads, monkeypatch):
    scheduler = clean_threads()
    broken = _device_job(32, status="0")
    broken.cronExpression = "not a cron"
    monkeypatch.setattr(
        container,
        "bean",
        _Beans(
            **{
                "org.quartz.Scheduler": scheduler,
                "com.fastbee.iot.mapper.DeviceJobMapper": _Mapper([broken]),
                "com.fastbee.quartz.mapper.SysJobMapper": _Mapper([]),
            }
        ),
    )
    # the RuntimeException CronScheduleBuilder raises: the startup fails, as Spring's would
    with pytest.raises(JavaError):
        DeviceJobServiceImpl().init()


def _device_job(job_id: int, status: str = "0", actions: str = "[]") -> DeviceJob:
    job = DeviceJob()
    job.jobId = job_id
    job.jobName = f"设备任务{job_id}"
    job.jobGroup = "DEFAULT"
    job.cronExpression = "*/10 * * * * ?"
    job.misfirePolicy = "0"
    job.concurrent = "1"
    job.status = status
    job.jobType = 1
    job.productId = 41
    job.serialNumber = f"SN{job_id}"
    job.deviceName = f"设备{job_id}"
    job.actions = actions
    return job


# ---------------------------------------------------------------- the device job types


class _PublishStub:
    """PubMqttClient stand-in: the frames the platform client sends."""

    def __init__(self, recording: _Recording) -> None:
        self.recording = recording

    def publish(self, qos: int, retain: bool, topic: str, payload) -> None:
        self.recording.frames.append((qos, retain, topic, payload))


def _publish_impl(recording: _Recording, monkeypatch) -> MqttMessagePublishImpl:
    """The real publish implementation over the stub client and the real topic builder; the beans
    its other paths would need are names the test never reaches."""
    stubs = _Beans(
        **{
            "com.fastbee.mqttclient.PubMqttClient": _PublishStub(recording),
            "com.fastbee.common.utils.gateway.mq.TopicsUtils": TopicsUtils(),
            "com.fastbee.iot.service.IDeviceService": _Unused(),
            "com.fastbee.iot.service.IProductService": _Unused(),
            "com.fastbee.common.core.redis.RedisCache": _Unused(),
            "com.fastbee.iot.service.IFunctionLogService": _Unused(),
            "com.fastbee.iot.service.IThingsModelService": _Unused(),
            "com.fastbee.json.JsonProtocolService": _Unused(),
        }
    )
    monkeypatch.setattr(container, "bean", stubs)
    return MqttMessagePublishImpl()


def _reset_message_publish() -> None:
    """The device JobInvokeUtil resolves its static publish bean on first use: drop it, so a test
    gets its own."""
    import fastbee.app.data.quartz.job_invoke_util as device_invoke

    device_invoke._message_publish = None


class _Unused:
    def __getattr__(self, name):  # noqa: N802
        return None


def test_device_job_type_1_publishes_property_and_function(recording, monkeypatch):
    publish = _publish_impl(recording, monkeypatch)
    _reset_message_publish()
    monkeypatch.setattr(container, "bean", _Beans(**{"com.fastbee.mq.service.IMqttMessagePublish": publish}))
    job = _device_job(33, actions='[{"id":"temp","type":1,"value":"5"},{"id":"gear","type":2,"value":"3"}]')
    DeviceJobInvokeUtil.invokeMethod(job)
    assert [frame[2] for frame in recording.frames] == ["/41/SN33/function/get", "/41/SN33/function/get"]
    # publishProperty publishes on the function topic, as the Java class does; qos 1, retained
    assert [(frame[0], frame[1]) for frame in recording.frames] == [(1, True), (1, True)]
    assert recording.frames[0][3] == '[{"bit":false,"id":"temp","remark":"设备定时","value":"5"}]'
    assert recording.frames[1][3] == '[{"bit":false,"id":"gear","remark":"设备定时","value":"3"}]'


def test_device_job_type_2_publishes_nothing(recording, monkeypatch):
    publish = _publish_impl(recording, monkeypatch)
    _reset_message_publish()
    monkeypatch.setattr(container, "bean", _Beans(**{"com.fastbee.mq.service.IMqttMessagePublish": publish}))
    job = _device_job(34, actions='[{"id":"gear","type":2,"value":"1"}]')
    job.jobType = 2
    DeviceJobInvokeUtil.invokeMethod(job)
    assert recording.frames == []


def test_device_job_type_3_publishes_each_action_to_its_device(recording, monkeypatch):
    publish = _publish_impl(recording, monkeypatch)
    _reset_message_publish()
    monkeypatch.setattr(container, "bean", _Beans(**{"com.fastbee.mq.service.IMqttMessagePublish": publish}))
    job = _device_job(
        35,
        actions='[{"id":"gear","type":2,"value":"1","productId":96,"serialNumber":"GWSN"},'
        '{"id":"light","type":1,"value":"on","productId":97,"serialNumber":"SUBSN"}]',
    )
    job.jobType = 3
    DeviceJobInvokeUtil.invokeMethod(job)
    assert [frame[2] for frame in recording.frames] == ["/96/GWSN/function/get", "/97/SUBSN/function/get"]
    assert recording.frames[0][3] == '[{"bit":false,"id":"gear","remark":"场景联动定时触发","value":"1"}]'
    assert recording.frames[1][3] == '[{"bit":false,"id":"light","remark":"场景联动定时触发","value":"on"}]'


def test_device_job_with_a_null_type_is_a_null_pointer(recording, monkeypatch):
    publish = _publish_impl(recording, monkeypatch)
    _reset_message_publish()
    monkeypatch.setattr(container, "bean", _Beans(**{"com.fastbee.mq.service.IMqttMessagePublish": publish}))
    job = _device_job(36)
    job.jobType = None
    with pytest.raises(JavaError):
        DeviceJobInvokeUtil.invokeMethod(job)


# ---------------------------------------------------------------- the two device methods


class _DeviceServiceStub:
    def __init__(self, recording: _Recording, active: list, by_serial: dict) -> None:
        self.recording = recording
        self.active = active
        self.by_serial = by_serial

    def selectDeviceActive(self) -> list:  # noqa: N802
        return self.active

    def selectDeviceBySerialNumber(self, serialNumber):  # noqa: N802
        return self.by_serial.get(serialNumber)

    def updateDeviceStatus(self, device) -> int:  # noqa: N802
        return self.recording.updateDeviceStatus(device)

    def updateDeviceStatusAndLocation(self, device, ipAddress) -> int:  # noqa: N802
        return self.recording.updateDeviceStatusAndLocation(device, ipAddress)


class _SessionStore:
    def __init__(self, sessions: set) -> None:
        self.sessions = sessions

    def getSession(self, clientId):  # noqa: N802
        return object() if clientId in self.sessions else None


class _SipMapperStub:
    def __init__(self, rows: list) -> None:
        self.rows = rows
        self.asked: list = []

    def selectOfflineSipDevice(self, checkTimeCondition):  # noqa: N802
        self.asked.append(checkTimeCondition)
        return list(self.rows)


class _ChannelMapperStub:
    def __init__(self, rows: list, recording: _Recording) -> None:
        self.rows = rows
        self.recording = recording

    def selectSipDeviceChannelByDeviceSipId(self, deviceSipId):  # noqa: N802
        return [row for row in self.rows if row.deviceSipId == deviceSipId]

    def updateSipDeviceChannel(self, citem) -> None:
        self.recording.updated.append(("channel", citem.channelSipId, citem.status))


def _vo(serial: str, status: int) -> DeviceStatusVO:
    vo = DeviceStatusVO()
    vo.serialNumber = serial
    vo.status = status
    vo.productId = 41
    vo.rssi = -60
    vo.isShadow = 0
    return vo


def _component(service, publish) -> DeviceJobComponent:
    """The DeviceJob component without the container: the tests hand it its beans."""
    component = DeviceJobComponent.__new__(DeviceJobComponent)
    component.deviceService = service
    component.sipDeviceMapper = None
    component.sipDeviceChannelMapper = None
    component.mqttMessagePublish = publish
    component.enabled = True
    return component


def test_sync_device_status_reconciles_from_the_session_map(monkeypatch, recording):
    active = [_vo("SN1", 4), _vo("SN2", 3), _vo("SN3", 3)]
    service = _DeviceServiceStub(recording, active, {})
    publish = _Recording()
    component = _component(service, publish)
    monkeypatch.setattr(SessionManger, "getSession", _SessionStore({"SN2"}).getSession)
    component.syncDeviceStatus()
    # SN1 offline without a session: nothing; SN2 online with a session: nothing;
    # SN3 online without a session: offline and pushed
    assert recording.updated == [("SN3", 4)]
    assert publish.pushed == [("SN3", 4)]


def test_sync_device_status_turns_a_session_offline_device_online(monkeypatch, recording):
    active = [_vo("SN4", 4)]
    service = _DeviceServiceStub(recording, active, {})
    publish = _Recording()
    component = _component(service, publish)
    monkeypatch.setattr(SessionManger, "getSession", _SessionStore({"SN4"}).getSession)
    component.syncDeviceStatus()
    assert recording.updated == [("SN4", 3)]
    assert publish.pushed == [("SN4", 3)]


def test_update_sip_device_online_status_expires_the_old_ones(monkeypatch, recording):
    device = Device()
    device.serialNumber = "SIP1"
    device.status = 3
    sip = type("Sip", (), {"deviceSipId": "SIP1"})()
    channel = type("Channel", (), {"deviceSipId": "SIP1", "channelSipId": "CH1", "status": 2})()
    monkeypatch.setattr(
        data_base_helper, "_datasources", lambda: {"master": {"url": "jdbc:mysql://127.0.0.1:3308/fastbee"}}
    )
    sip_mapper = _SipMapperStub([sip])
    channel_mapper = _ChannelMapperStub([channel], recording)
    service = _DeviceServiceStub(recording, [], {"SIP1": device})
    component = DeviceJobComponent.__new__(DeviceJobComponent)
    component.deviceService = service
    component.sipDeviceMapper = sip_mapper
    component.sipDeviceChannelMapper = channel_mapper
    component.updateSipDeviceOnlineStatus(90)
    assert sip_mapper.asked == ["CURRENT_TIMESTAMP > DATE_ADD(last_connect_time, INTERVAL 90 SECOND)"]
    assert recording.updated == [("SIP1", 4, ""), ("channel", "CH1", 3)]
    assert device.status == 4


def test_update_sip_device_online_status_with_a_zero_timeout_asks_nothing(monkeypatch, recording):
    monkeypatch.setattr(
        data_base_helper, "_datasources", lambda: {"master": {"url": "jdbc:mysql://127.0.0.1:3308/fastbee"}}
    )
    sip_mapper = _SipMapperStub([])
    component = DeviceJobComponent.__new__(DeviceJobComponent)
    component.deviceService = _DeviceServiceStub(recording, [], {})
    component.sipDeviceMapper = sip_mapper
    component.sipDeviceChannelMapper = _ChannelMapperStub([], recording)
    component.updateSipDeviceOnlineStatus(0)
    assert sip_mapper.asked == [""]  # the invalid condition selects nothing
    assert recording.updated == []
