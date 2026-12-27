"""com.fastbee.iot.mapper.AlertRuleMapper — python-only(自动告警规则,无 Java 接口文件)。
RETURNS 声明单行查询;其余 select 为 list、写语句为 int 的默认形状。"""

RETURNS = {
    "selectAlertRuleByAlertRuleId": "one",
}
