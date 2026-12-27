"""com.fastbee.iot.mapper.FirmwareMapper — python-only(fastbee-app 固件接口需要,无 Java
接口文件)。RETURNS 声明单行查询;其余 select 为 list、写语句为 int 的默认形状。"""

RETURNS = {
    "selectFirmwareByFirmwareId": "one",
    "selectLatestFirmwareByProductId": "one",
}
