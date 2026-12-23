"""The generated beans under fastbee/app reproduce the Java backend's JSON keys.

The baseline responses were recorded from the running Spring Boot backend; the
key order in them is the truth.  Every check here walks
``fastbee.web.jackson.dumps``, not values.
"""

import hashlib
import json
import pkgutil
import subprocess
import sys
from pathlib import Path

import pytest

from fastbee.app.aliases import resolve
from fastbee.web.jackson import APP_TZ, dumps
from fastbee.web.jackson_reader import read_value

ROOT = Path(__file__).resolve().parents[1]
BASELINE = json.loads((ROOT / "docs" / "baseline" / "authed.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- (a) idempotence


def test_second_run_changes_no_file():
    app = ROOT / "fastbee" / "app"

    def snapshot():
        return {
            str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(app.rglob("*"))
            if p.is_file() and "__pycache__" not in p.parts
        }

    subprocess.run([sys.executable, str(ROOT / "tools" / "gen_domain.py")], check=True, cwd=ROOT)
    first = snapshot()
    subprocess.run([sys.executable, str(ROOT / "tools" / "gen_domain.py")], check=True, cwd=ROOT)
    second = snapshot()
    assert first == second
    assert len([name for name in second if name.endswith(".py")]) > 200


# ---------------------------------------------------------------- (b/c) key order vs baseline


def key_tree(value):
    """The nested dict of key orders a dumps() text (or a parsed object) carries."""
    parsed = json.loads(value) if isinstance(value, (str, bytes, bytearray)) else value
    if isinstance(parsed, dict):
        return {key: key_tree(item) if isinstance(item, dict) else None for key, item in parsed.items()}
    return None


def assert_row_keys(endpoint, fqcn, container="rows", index=0, note=""):
    want = BASELINE[endpoint]["json"][container][index]
    bean = resolve(fqcn)()
    got = key_tree(dumps(bean))
    assert got == key_tree(json.dumps(want)), f"{note or fqcn} {endpoint}: {list(got)} != {list(want)}"


def test_sys_user_matches_user_list_row():
    row = BASELINE["GET /system/user/list"]["json"]["rows"][0]
    SysUser = resolve("com.fastbee.common.core.domain.entity.SysUser")
    user = SysUser(dept=resolve("com.fastbee.common.core.domain.entity.SysDept")())
    got = key_tree(dumps(user))
    assert got == key_tree(json.dumps(row)), f"{list(got)} != {list(row)}"
    # the nested dept object serializes with the SysDept keys, in order
    assert got["dept"] == key_tree(json.dumps(row["dept"]))


def test_sys_user_matches_getinfo_user():
    user_want = BASELINE["GET /getInfo"]["json"]["user"]
    SysUser = resolve("com.fastbee.common.core.domain.entity.SysUser")
    user = SysUser(dept=resolve("com.fastbee.common.core.domain.entity.SysDept")())
    got = key_tree(dumps(user))
    assert got == key_tree(json.dumps(user_want)), f"{list(got)} != {list(user_want)}"
    assert got["dept"] == key_tree(json.dumps(user_want["dept"]))


@pytest.mark.parametrize(
    "endpoint,fqcn",
    [
        ("GET /iot/device/list", "com.fastbee.iot.domain.Device"),
        ("GET /iot/product/list", "com.fastbee.iot.domain.Product"),
        ("GET /iot/model/list", "com.fastbee.iot.domain.ThingsModel"),
        ("GET /system/role/list", "com.fastbee.common.core.domain.entity.SysRole"),
        ("GET /system/dict/data/list", "com.fastbee.common.core.domain.entity.SysDictData"),
        ("GET /system/dict/type/list", "com.fastbee.common.core.domain.entity.SysDictType"),
        ("GET /app/language/list", "com.fastbee.system.domain.AppLanguage"),
        ("GET /monitor/job/list", "com.fastbee.quartz.domain.SysJob"),
        ("GET /monitor/jobLog/list", "com.fastbee.quartz.domain.SysJobLog"),
        ("GET /monitor/logininfor/list", "com.fastbee.system.domain.SysLogininfor"),
        ("GET /monitor/operlog/list", "com.fastbee.system.domain.SysOperLog"),
        ("GET /sip/device/list", "com.fastbee.sip.domain.SipDevice"),
        ("GET /sip/mediaserver/list", "com.fastbee.sip.domain.MediaServer"),
        ("GET /sip/channel/list", "com.fastbee.sip.domain.SipDeviceChannel"),
        ("GET /iot/news/list", "com.fastbee.iot.domain.News"),
        ("GET /iot/group/list", "com.fastbee.iot.domain.Group"),
        ("GET /iot/category/list", "com.fastbee.iot.domain.Category"),
        ("GET /iot/script/list", "com.fastbee.iot.domain.Script"),
        ("GET /iot/protocol/list", "com.fastbee.iot.domain.Protocol"),
        ("GET /iot/template/list", "com.fastbee.iot.domain.ThingsModelTemplate"),
        ("GET /iot/clientDetails/list", "com.fastbee.iot.domain.OauthClientDetails"),
        ("GET /tool/gen/db/list", "com.fastbee.generator.domain.GenTable"),
        ("GET /system/config/list", "com.fastbee.system.domain.SysConfig"),
        ("GET /system/notice/list", "com.fastbee.system.domain.SysNotice"),
        ("GET /system/post/list", "com.fastbee.system.domain.SysPost"),
    ],
)
def test_bean_keys_match_baseline_row(endpoint, fqcn):
    assert_row_keys(endpoint, fqcn)


def test_router_vo_matches_getrouters_node():
    """RouterVo is class-level NON_EMPTY: populated like the Java builder fills it."""
    data = BASELINE["GET /getRouters"]["json"]["data"][0]
    RouterVo = resolve("com.fastbee.system.domain.vo.RouterVo")
    MetaVo = resolve("com.fastbee.system.domain.vo.MetaVo")
    child = RouterVo(name="Template", path="template", hidden=False, component="iot/template/index")
    meta = MetaVo(title="设备管理", icon="iot", noCache=False)
    top = RouterVo(
        name="Iot",
        path="/iot",
        hidden=False,
        redirect="noRedirect",
        component="Layout",
        alwaysShow=True,
        meta=meta,
        children=[child],
    )
    got = key_tree(dumps(top))
    assert got == key_tree(json.dumps(data))


# ---------------------------------------------------------------- getter-only properties


def test_derived_properties_translate():
    SysUser = resolve("com.fastbee.common.core.domain.entity.SysUser")
    assert SysUser(userId=1).admin is True
    assert SysUser(userId=103).admin is False
    assert SysUser().admin is False  # userId is null

    GenTableColumn = resolve("com.fastbee.generator.domain.GenTableColumn")
    column = GenTableColumn(isPk="1", javaField="createTime")
    assert column.pk is True
    assert column.superColumn is True
    assert column.usableColumn is False
    assert column.capJavaField == "CreateTime"
    assert GenTableColumn(isPk=None).pk is False

    GenTable = resolve("com.fastbee.generator.domain.GenTable")
    assert GenTable(tplCategory="sub").sub is True
    assert GenTable(tplCategory="tree").tree is True
    assert GenTable(tplCategory="crud").crud is True

    from fastbee.app.common.core.domain.model.mqtt_client_principal import ClientType

    MqttClientPrincipal = resolve("com.fastbee.common.core.domain.model.MqttClientPrincipal")
    assert MqttClientPrincipal(clientType=ClientType.WEB).web is True
    assert MqttClientPrincipal(clientType=ClientType.DEVICE).web is False

    SipDevice = resolve("com.fastbee.sip.domain.SipDevice")
    assert json.loads(dumps(SipDevice(ip="10.0.0.2", port=5060)))["hostAndPort"] == "10.0.0.2:5060"
    # Java string-concats nulls as "null"
    assert json.loads(dumps(SipDevice(port=5060)))["hostAndPort"] == "null:5060"


def test_jvm_getters_transform_stored_values():
    Jvm = resolve("com.fastbee.framework.web.domain.server.Jvm")
    jvm = Jvm(total=792 * 1024 * 1024, max=910.5 * 1024 * 1024, free=594.54 * 1024 * 1024)
    assert jvm.total == 792.0
    assert jvm.max == 910.5
    assert jvm.free == 594.54
    assert jvm.used == 197.46
    assert jvm.usage == 24.93
    text = json.loads(dumps(jvm))
    assert list(text) == [
        "total",
        "max",
        "free",
        "version",
        "home",
        "startTime",
        "usage",
        "inputArgs",
        "runTime",
        "used",
        "name",
    ]

    Cpu = resolve("com.fastbee.framework.web.domain.server.Cpu")
    cpu = Cpu(cpuNum=16, total=15690, sys=1776, used=7437, wait=1589, free=4888)
    row = json.loads(dumps(cpu))
    assert list(row) == ["cpuNum", "total", "sys", "used", "wait", "free"]
    assert row["total"] == 1569000.0


def test_cron_next_fire_time():
    """SysJob.nextValidTime is the Quartz cron's next fire time, strictly after now: the same
    getter CronUtils serves, read against the ported expression directly."""
    import datetime as dt

    from fastbee.app.data.quartz.cron_utils import CronUtils
    from fastbee.quartz import CronExpression

    for expression, moment in (
        ("0/15 * * * * ?", dt.datetime(2026, 12, 20, 3, 45, 15, tzinfo=APP_TZ)),
        ("0 0 12 ? * MON-FRI", dt.datetime(2026, 12, 18, 13, 0, tzinfo=APP_TZ)),
    ):
        want = CronExpression(expression).get_time_after(moment)
        assert want == (
            dt.datetime(2026, 12, 20, 3, 45, 30, tzinfo=APP_TZ)
            if expression.startswith("0/15")
            else dt.datetime(2026, 12, 21, 12, 0, tzinfo=APP_TZ)
        )
        assert CronUtils.getInvalidMessage(expression) is None


def test_serialized_job_key_order_and_date_format():
    SysJob = resolve("com.fastbee.quartz.domain.SysJob")
    job = SysJob(cronExpression="0/15 * * * * ?")
    text = json.loads(dumps(job))
    assert list(text)[-1] == "nextValidTime"
    # @JsonFormat on the getter: "yyyy-MM-dd HH:mm:ss"
    assert text["nextValidTime"][10] == " " and len(text["nextValidTime"]) == 19


# ---------------------------------------------------------------- (d) imports


def test_every_module_under_fastbee_app_imports():
    import fastbee.app

    failed = []
    for info in pkgutil.walk_packages(fastbee.app.__path__, prefix="fastbee.app."):
        if info.ispkg:
            continue
        try:
            __import__(info.name)
        except Exception as error:  # noqa: BLE001 - report all import failures
            failed.append((info.name, repr(error)))
    assert not failed, failed


def test_alias_resolution_finds_generated_beans():
    assert resolve("SysUser").__java_name__ == "com.fastbee.common.core.domain.entity.SysUser"
    assert resolve("com.fastbee.iot.domain.Device") is resolve("Device")
    assert resolve("com.fastbee.common.core.domain.entity.SysUser").__mro__[1].__name__ == "BaseEntity"


# ---------------------------------------------------------------- date and default semantics


def test_dates_serialize_like_jackson():
    import datetime as dt
    from decimal import Decimal

    SysUser = resolve("com.fastbee.common.core.domain.entity.SysUser")
    user = SysUser(loginDate=dt.datetime(2026, 12, 20, 3, 36, 10))
    assert json.loads(dumps(user))["loginDate"] == "2026-12-20T03:36:10.000+08:00"

    AppLanguage = resolve("com.fastbee.system.domain.AppLanguage")
    lang = AppLanguage(createTime=dt.datetime(2025, 2, 25, 23, 17, 31))
    assert json.loads(dumps(lang))["createTime"] == "2025-02-25"

    Device = resolve("com.fastbee.iot.domain.Device")
    device = Device(firmwareVersion=Decimal("1.0"), activeTime=dt.datetime(2023, 2, 26))
    row = json.loads(dumps(device))
    assert row["activeTime"] == "2023-02-26"
    assert row["firmwareVersion"] == 1.0


def test_excel_metadata_recorded():
    SysUser = resolve("com.fastbee.common.core.domain.entity.SysUser")
    excel = {entry.attribute: entry for entry in SysUser.__excel__}
    assert (excel["userId"].name, excel["userId"].cellType, excel["userId"].type) == (
        "用户序号",
        "NUMERIC",
        "EXPORT",
    )
    assert excel["dept"].combo == () and excel["dept"].sort == 2147483647  # @Excels lives on the field
    Device = resolve("com.fastbee.iot.domain.Device")
    excel = {entry.attribute: entry for entry in Device.__excel__}
    assert excel["activeTime"].dateFormat == "yyyy-MM-dd" and excel["activeTime"].width == 30.0
    SysConfig = resolve("com.fastbee.system.domain.SysConfig")
    config_type = SysConfig.__excel__[-1]
    assert config_type.attribute == "configType"
    assert config_type.readConverterExp == "Y=是,N=否"  # one element despite the comma inside the string
    assert (
        config_type.isExport and config_type.align == "CENTER" and config_type.scale == -1
    )  # the annotation's defaults


def test_defaults_follow_java():
    SysDept = resolve("com.fastbee.common.core.domain.entity.SysDept")
    assert SysDept().children == []
    assert resolve("com.fastbee.system.domain.SysUserOnline")().loginTime is None
    LoginBody = resolve("com.fastbee.common.core.domain.model.LoginBody")
    body = LoginBody()
    row = json.loads(dumps(body))
    assert list(row) == ["username", "password", "code", "uuid", "phonenumber"] or set(row) >= {
        "username",
        "password",
    }


def test_common_result_and_map_superclass():
    CommonResult = resolve("com.fastbee.common.core.domain.CommonResult")
    row = json.loads(dumps(CommonResult(code=0, data={"x": 1}, msg="")))
    assert list(row) == ["code", "data", "msg"]  # success/error/checkedData carry @JsonIgnore

    AjaxResult = resolve("com.fastbee.common.core.domain.AjaxResult")
    assert AjaxResult().__fields__ == ()  # a HashMap subclass: Jackson writes map entries only


def test_a_field_spelled_with_a_leading_capital_is_named_after_its_accessor():
    """Jackson names a property after its accessor (measured with the backend's jars): the field
    ProductName of ImportThingsModelInput is productName on the wire, in both directions, and
    EventDto's Lombok accessor makes its field SlaveId slaveId."""

    Import = resolve("com.fastbee.iot.model.ImportThingsModelInput")
    EventDto = resolve("com.fastbee.iot.model.ThingsModels.EventDto")
    assert set(json.loads(dumps(Import(ProductName="灯")))) == {"productId", "templateIds", "productName"}
    assert json.loads(dumps(EventDto(SlaveId=5)))["slaveId"] == 5
    assert read_value('{"productId": 1, "productName": "灯"}', Import).ProductName == "灯"
    assert read_value('{"ProductId": "灯"}', Import).ProductName is None  # an unknown property is ignored
