"""Unit R3b: the rule scripts.  The sandbox's refusals and safe builtins, the print routed to the
``script`` logger, the MsgContext surface a script reads and writes, the script run's semantics
(partial mutations of a failing script survive, the next script still runs, the selection order,
the empty context for an unknown product and for no script, the seed's Groovy text failing at
compile as a script failure) and getDeviceDetail's device:msg cache (the read, the pre-ACL
userId re-query, the write)."""

from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest

import fastbee.fastjson as fastjson
from fastbee.app.iot.model.product_code import ProductCode
from fastbee.app.iot.ruleEngine.rule_process import RuleProcess
from fastbee.app.ruleEngine.context.msg_context import MsgContext, NullParamException
from fastbee.app.ruleEngine.core.flow_executor import FlowExecutor
from fastbee.app.ruleEngine.core.flow_log_executor import FlowLogExecutor
from fastbee.app.ruleEngine.security.business_script_interceptor import (
    SAFE_BUILTINS,
    SecurityException,
    compile_source,
    evaluate,
    script_variables,
)
from fastbee.app.ruleEngine.security.script_sandbox import ScriptSandbox
from fastbee.app.ruleEngine.security.secure_groovy_script_executor import SecureGroovyScriptExecutor
from fastbee.web import container

SEED_ID = "D1782337038486474752"

# the seed's Groovy text, what the replica must pass through unchanged (it is not Python)
SEED_GROOVY = (
    "import cn.hutool.json.JSONArray;\nString sysTopic = '';\n"
    "msgContext.setTopic('/x');\nString name = msgContext.getTopic();\n"
)


def _script(
    scriptId: str,
    order: int,
    data: str,
    *,
    productId: int = 41,
    event: int = 1,
    enable: int = 1,
    name: str = "脚本",
):
    return SimpleNamespace(
        scriptId=scriptId,
        scriptName=name,
        scriptData=data,
        scriptType="script",
        scriptEvent=event,
        scriptPurpose=1,
        scriptOrder=order,
        enable=enable,
        productId=productId,
        scriptLanguage="groovy",
        applicationName="fastbee",
    )


class _ScriptServiceFake:
    """IScriptService: the rows of iot_script and the selection's SQL semantics, ordered by
    script_order."""

    def __init__(self) -> None:
        self.rows: dict = {}
        self.conditions: list = []

    def add(self, row) -> None:
        self.rows[row.scriptId] = row

    def selectRuleScriptIdArray(self, condition) -> list:  # noqa: N802
        self.conditions.append(condition)
        chosen = [
            row.scriptId
            for row in sorted(self.rows.values(), key=lambda row: row.scriptOrder)
            if row.productId == condition.productId
            and row.scriptEvent == condition.scriptEvent
            and row.scriptPurpose == condition.scriptPurpose
            and condition.enable is not None
            and row.enable == condition.enable
        ]
        return chosen

    def selectRuleScriptById(self, scriptId: str):  # noqa: N802
        return self.rows.get(scriptId)


class _ProductServiceFake:
    def __init__(self) -> None:
        self.by_serial: dict = {}
        self.calls: list = []

    def getProtocolBySerialNumber(self, serialNumber):  # noqa: N802
        self.calls.append(serialNumber)
        return self.by_serial.get(serialNumber)


class _RedisCacheFake:
    def __init__(self) -> None:
        self.store: dict = {}

    def containsKey(self, key: str) -> bool:  # noqa: N802
        return key in self.store

    def getCacheObject(self, key: str):  # noqa: N802
        return self.store.get(key)

    def setCacheObject(self, key: str, value, timeout=None, timeUnit=None) -> None:  # noqa: N802, A002
        self.store[key] = value


class _Beans:
    """The container.bean of the test; the LiteFlow executor is built through the patched lookup
    itself, so its own bean calls see the same fakes."""

    def __init__(self) -> None:
        self.beans: dict = {
            "com.fastbee.iot.service.IScriptService": _ScriptServiceFake(),
            "com.fastbee.iot.service.IProductService": _ProductServiceFake(),
            "com.fastbee.common.core.redis.RedisCache": _RedisCacheFake(),
            "com.fastbee.ruleEngine.security.ScriptSandbox": ScriptSandbox(),
            "com.fastbee.ruleEngine.security.SecureGroovyScriptExecutor": SecureGroovyScriptExecutor(),
        }

    def __call__(self, name: str):
        if name == "com.yomahub.liteflow.core.FlowExecutor":
            self.beans.setdefault(name, FlowExecutor())
        if name == "com.fastbee.ruleEngine.core.FlowLogExecutor":
            self.beans.setdefault(name, FlowLogExecutor())
        if name == "com.fastbee.iot.ruleEngine.RuleProcess":
            self.beans.setdefault(name, RuleProcess())
        if name not in self.beans:
            raise KeyError(f"the test did not register a stand-in for {name}")
        return self.beans[name]


@pytest.fixture
def beans(monkeypatch) -> _Beans:
    lookup = _Beans()
    monkeypatch.setattr(container, "bean", lookup)
    return lookup


def _rule(beans: _Beans) -> RuleProcess:
    return beans("com.fastbee.iot.ruleEngine.RuleProcess")


def _script_service(beans: _Beans) -> _ScriptServiceFake:
    return beans("com.fastbee.iot.service.IScriptService")


def _products(beans: _Beans) -> _ProductServiceFake:
    return beans("com.fastbee.iot.service.IProductService")


def _cache(beans: _Beans) -> _RedisCacheFake:
    return beans("com.fastbee.common.core.redis.RedisCache")


def _seed_product(beans: _Beans) -> None:
    _products(beans).by_serial["D1ELV3A5TOJS"] = ProductCode(
        productId=41, protocolCode="JSON", userId=1, tenantId=1
    )


# ---------------------------------------------------------------- the sandbox


@pytest.mark.parametrize(
    "source",
    [
        "import os",
        "from os import path",
        "x = ().__class__",
        "x = msgContext.__dict__",
        "y = ().__class__.__base__.__subclasses__()",
        "x = __builtins__",
        'open("/etc/passwd")',
        'eval("1+1")',
        'exec("x=1")',
        'getattr(msgContext, "dataMap")',
        "vars(msgContext)",
        "globals()",
        "class Sneaky:\n    pass\n",
        "@deco\ndef helper():\n    return 1\n",
    ],
)
def test_sandbox_refuses(source: str) -> None:
    with pytest.raises(SecurityException):
        compile_source(source)


def test_safe_builtins_present() -> None:
    for name in ("sorted", "len", "str", "int", "min", "max", "range", "isinstance"):
        assert name in SAFE_BUILTINS
    for name in ("open", "eval", "exec", "type", "object", "super", "getattr"):
        assert name not in SAFE_BUILTINS


def test_safe_builtins_work() -> None:
    code = compile_source(
        "values = sorted([int(v) for v in ['30','9','101']])\n"
        "msgContext.setData('joined', '-'.join([str(v) for v in values]))\n"
        "msgContext.setData('biggest', max(values))\n"
        "msgContext.setData('rows', [{'id': i, 'value': str(i)} for i in range(2)])\n"
    )
    context = MsgContext.builder().payload("p").topic("t").build()
    evaluate(code, script_variables(context))
    assert context.getData("joined") == "9-30-101"
    assert context.getData("biggest") == 101
    assert context.getData("rows") == [{"id": 0, "value": "0"}, {"id": 1, "value": "1"}]


def test_print_reaches_the_script_logger(caplog) -> None:
    code = compile_source("print('产品id/协议编号：41 / JSON')\nprint()")
    context = MsgContext.builder().payload("p").topic("t").build()
    with caplog.at_level(logging.INFO, logger="script"):
        evaluate(code, script_variables(context))
    script_lines = [record.message for record in caplog.records if record.name == "script"]
    assert script_lines == ["产品id/协议编号：41 / JSON", ""]


def test_json_namespace_matches_hutools_tostring() -> None:
    code = compile_source(
        'obj = json.loads(\'{"temperature":"28.5"}\')\n'
        "array = []\n"
        "for key in obj.keys():\n"
        "    array.append({'id': key, 'value': obj.getStr(key)})\n"
        "msgContext.setPayload(json.dumps(array))\n"
    )
    context = MsgContext.builder().payload('{"temperature":"28.5"}').topic("t").build()
    evaluate(code, script_variables(context))
    assert context.getPayload() == '[{"id":"temperature","value":"28.5"}]'


def test_json_namespace_fails_on_an_array_like_hutools_parseobj() -> None:
    code = compile_source('obj = json.loads(\'[{"id":"x"}]\')\nfor key in obj.keys():\n    pass\n')
    context = MsgContext.builder().payload("[]").topic("t").build()
    with pytest.raises(AttributeError):
        evaluate(code, script_variables(context))


# ---------------------------------------------------------------- the context surface


def test_msg_context_reads_and_writes_both_ways() -> None:
    context = MsgContext()
    context.setTopic("/41/D1ELV3A5TOJS/property/post")
    context.payload = '{"temperature":"28.5"}'
    assert context.getTopic() == context.topic
    assert context.getPayload() == context.payload
    context.serialNumber = "D1ELV3A5TOJS"
    context.setProductId(41)
    context.protocolCode = "JSON"
    assert context.getSerialNumber() == "D1ELV3A5TOJS"
    assert context.getProductId() == 41
    assert context.getProtocolCode() == "JSON"


def test_msg_context_data_map() -> None:
    context = MsgContext()
    assert context.hasData("x") is False
    context.setData("x", 5)
    assert context.hasData("x") is True and context.getData("x") == 5
    with pytest.raises(NullParamException):
        context.setData("y", None)


def test_builder_leaves_the_data_map_null_like_java() -> None:
    built = (
        MsgContext.builder()
        .serialNumber("SN")
        .productId(41)
        .protocolCode("JSON")
        .payload("p")
        .topic("t")
        .build()
    )
    assert built.getDataMap() is None
    assert built.getData("x") is None and built.hasData("x") is False
    assert str(built) == (
        "MsgContext(topic=t, payload=p, serialNumber=SN, productId=41, protocolCode=JSON, dataMap=null)"
    )
    fresh = MsgContext()
    assert fresh.getDataMap() == {}
    built.setData("k", 1)  # a null dataMap is created on the first setData, as Java does
    assert built.getDataMap() == {"k": 1}


def test_placeholders_fill_the_known_keys() -> None:
    context = (
        MsgContext.builder()
        .serialNumber("SN")
        .productId(41)
        .protocolCode("JSON")
        .payload("p")
        .topic("t")
        .build()
    )
    assert context.placeholders("${topic}/${serialNumber}/${productId}") == "t/SN/41"
    context.setData("custom", "1")
    assert context.placeholders("v=${custom}") == "v=1"


def test_placeholders_on_an_empty_context_throws_like_java() -> None:
    """The Java bug: setData(topic, getTopic()) with a null topic hits the null param check."""
    with pytest.raises(NullParamException):
        MsgContext().placeholders("${topic}")


# ---------------------------------------------------------------- the script run


def test_failing_script_leaves_partial_mutations_and_the_next_script_still_runs(beans) -> None:
    _seed_product(beans)
    service = _script_service(beans)
    service.add(_script("D1", 1, 'msgContext.setTopic("/41/D1ELV3A5TOJS/event/post")\njson.loads("[oops")'))
    service.add(_script("D2", 2, "msgContext.setPayload(msgContext.getPayload() + '!')"))
    rule = _rule(beans)
    context = rule.processRuleScript(
        "D1ELV3A5TOJS", 1, "/41/D1ELV3A5TOJS/property/post", '{"temperature":"40"}'
    )
    # the first script set the topic and then raised: the context keeps what it had set
    assert context.getTopic() == "/41/D1ELV3A5TOJS/event/post"
    # the second ran and mutated the payload the first left
    assert context.getPayload() == '{"temperature":"40"}!'


def test_the_seeds_groovy_text_fails_at_compile_and_passes_through(beans) -> None:
    _seed_product(beans)
    service = _script_service(beans)
    service.add(_script(SEED_ID, 1, SEED_GROOVY, name="消息转发规则"))
    rule = _rule(beans)
    context = rule.processRuleScript(
        "D1ELV3A5TOJS", 1, "/41/D1ELV3A5TOJS/property/post", '{"temperature":"28.5"}'
    )
    assert context.getTopic() == "/41/D1ELV3A5TOJS/property/post"
    assert context.getPayload() == '{"temperature":"28.5"}'


def test_selection_order_and_conditions(beans) -> None:
    _seed_product(beans)
    service = _script_service(beans)
    service.add(_script("D-late", 2, "msgContext.setData('run', 'late')"))
    service.add(_script("D-early", 1, "msgContext.setData('run', 'early')"))
    service.add(_script("D-disabled", 3, "msgContext.setData('run', 'no')", enable=0))
    service.add(_script("D-other-product", 4, "msgContext.setData('run', 'other')", productId=99))
    service.add(_script("D-other-event", 5, "msgContext.setData('run', 'event2')", event=2))
    rule = _rule(beans)
    context = rule.processRuleScript("D1ELV3A5TOJS", 1, "/topic", "payload")
    # script_order decides, the second sees the first's output
    assert context.getData("run") == "late"
    condition = service.conditions[-1]
    assert condition.productId == 41
    assert condition.scriptEvent == 1
    assert condition.scriptPurpose == 1
    assert condition.enable == 1
    assert condition.applicationName is None and condition.userId is None


def test_empty_context_for_an_unknown_product(beans) -> None:
    rule = _rule(beans)
    context = rule.processRuleScript("nobody", 1, "/41/x/property/post", "{}")
    assert isinstance(context, MsgContext)
    assert context.getTopic() is None and context.getPayload() is None


def test_empty_context_for_no_matching_script(beans) -> None:
    _seed_product(beans)
    rule = _rule(beans)
    context = rule.processRuleScript("D1ELV3A5TOJS", 2, "/41/x/function/get", "[]")
    assert isinstance(context, MsgContext)
    assert context.getTopic() is None and context.getPayload() is None


def test_the_binding_the_script_sees(beans) -> None:
    _seed_product(beans)
    service = _script_service(beans)
    service.add(
        _script(
            SEED_ID,
            1,
            "msgContext.setData('seen', [msgContext.getTopic(), msgContext.getProductId(), "
            "msgContext.getSerialNumber(), msgContext.getProtocolCode(), msgContext.getPayload()])",
        )
    )
    rule = _rule(beans)
    context = rule.processRuleScript("D1ELV3A5TOJS", 1, "/41/D1ELV3A5TOJS/property/post", '{"a":1}')
    assert context.getData("seen") == [
        "/41/D1ELV3A5TOJS/property/post",
        41,
        "D1ELV3A5TOJS",
        "JSON",
        '{"a":1}',
    ]


# ---------------------------------------------------------------- getDeviceDetail


def test_get_device_detail_reads_the_cache_and_skips_the_database(beans) -> None:
    _seed_product(beans)
    cache = _cache(beans)
    cache.store["device:msg:D1ELV3A5TOJS"] = fastjson.dumps(
        ProductCode(productId=41, protocolCode="JSON", userId=1, tenantId=1), class_names=False
    )
    rule = _rule(beans)
    product = rule.getDeviceDetail("D1ELV3A5TOJS")
    assert product.productId == 41 and product.protocolCode == "JSON" and product.userId == 1
    assert _products(beans).calls == []  # the cache answered


def test_get_device_detail_requeries_a_pre_acl_cache_entry(beans) -> None:
    _seed_product(beans)
    cache = _cache(beans)
    cache.store["device:msg:D1ELV3A5TOJS"] = '{"productId":41,"protocolCode":"JSON"}'  # no userId
    rule = _rule(beans)
    product = rule.getDeviceDetail("D1ELV3A5TOJS")
    assert _products(beans).calls == ["D1ELV3A5TOJS"]  # the entry was upgraded from the database
    assert product.userId == 1
    assert '"userId"' in cache.store["device:msg:D1ELV3A5TOJS"]


def test_get_device_detail_writes_the_cache_on_a_miss(beans) -> None:
    _seed_product(beans)
    rule = _rule(beans)
    product = rule.getDeviceDetail("D1ELV3A5TOJS")
    assert product.productId == 41
    stored = _cache(beans).store["device:msg:D1ELV3A5TOJS"]
    parsed = fastjson.loads(stored, ProductCode)
    assert parsed.productId == 41 and parsed.protocolCode == "JSON" and parsed.userId == 1
    assert set(parsed.to_json().keys()) == {"productId", "protocolCode", "userId", "tenantId"}


def test_get_device_detail_of_an_unknown_serial_is_none(beans) -> None:
    rule = _rule(beans)
    assert rule.getDeviceDetail("nobody") is None
    assert "device:msg:nobody" not in _cache(beans).store


# ------------------------------------------------------- validation: the API's view of the compiler


def _validator():
    from fastbee.app.iot.ruleEngine.security.script_security_validator import ScriptSecurityValidator

    return ScriptSecurityValidator()


def test_validation_compiles_the_text_as_python() -> None:
    """The owner's decision: a script is Python.  A Groovy idiom (a top-level return) compiles
    on the Java backend and not here; a call the sandbox denies at run time compiles on both."""
    validator = _validator()
    assert validator.validateScriptData("payload.size()") is None
    assert validator.validateScriptData("System.exit(1)") is None
    assert validator.validateScriptData("return 1") == "脚本校验失败: 'return' outside function (<script>, line 1)"


def test_validation_reports_the_shared_refusal_texts() -> None:
    validator = _validator()
    assert validator.validateScriptData(None) == "脚本校验失败: 脚本内容不能为空"
    assert validator.validateScriptData("   ") == "脚本校验失败: 脚本内容不能为空"
    assert validator.validateScriptData("x = 1\n" + "#" * 262144) == "脚本校验失败: 脚本不能超过 256 KiB"
    assert validator.validateScriptData("class Sneaky:\n    pass\n") == "脚本校验失败: 规则脚本不允许声明类或包"


def test_validation_keeps_its_message_on_one_line_and_judges_the_language_as_java_does() -> None:
    validator = _validator()
    error = validator.validateScriptData("x = 1\ny = (\n" + "z\n" * 5 + "w = '")
    assert error is not None and error.startswith("脚本校验失败: ") and "\n" not in error
    assert validator.validateLanguage("groovy") is None and validator.validateLanguage(" GROOVY ") is None
    assert validator.validateLanguage(None) == "当前仅支持 groovy 脚本"
    assert validator.validateLanguage("python") == "当前仅支持 groovy 脚本"
