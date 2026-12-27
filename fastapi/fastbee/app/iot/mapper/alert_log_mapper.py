"""com.fastbee.iot.mapper.AlertLogMapper — python-only(fastbee-app 告警日志接口需要,无
Java 接口文件)。RETURNS 声明单行查询;其余 select 为 list、写语句为 int 的默认形状。"""

RETURNS = {
    "selectAlertLogByAlertLogId": "one",
}
