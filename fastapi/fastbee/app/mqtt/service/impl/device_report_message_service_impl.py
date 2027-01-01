"""com.fastbee.mqtt.service.impl.DeviceReportMessageServiceImpl (springboot/fastbee-server/mqtt-broker/src/main/java/com/fastbee/mqtt/service/impl/DeviceReportMessageServiceImpl.java):
处理类 处理设备主动上报和设备回调信息.  The embedded broker's uplink: the topic's device and
model type, the JSON protocol decode, and — for the property posts only — the data handler."""

from __future__ import annotations

import logging

from fastbee.web import container

log = logging.getLogger("fastbee.DeviceReportMessageServiceImpl")


class DeviceReportMessageServiceImpl:
    def __init__(self) -> None:
        self.deviceService = container.bean("com.fastbee.iot.service.IDeviceService")  # noqa: N815
        self.jsonProtocolService = container.bean("com.fastbee.json.JsonProtocolService")  # noqa: N815
        self.topicsUtils = container.bean("com.fastbee.common.utils.gateway.mq.TopicsUtils")  # noqa: N815
        self.dataHandler = container.bean("com.fastbee.mq.service.IDataHandler")  # noqa: N815
        self.alertRuleService = container.bean("com.fastbee.iot.service.IAlertRuleService")  # noqa: N815

    # /** 处理设备主动上报数据 */
    def parseReportMsg(self, bo) -> None:  # noqa: N802, A002
        from fastbee.app.common.core.mq.message.device_data import DeviceData
        from fastbee.app.common.enums.server_type import ServerType

        if bo.serverType == ServerType.MQTT:
            # 构建消息
            report = self.buildReport(bo)
            # /*获取协议处理器*/
            data = DeviceData(
                serialNumber=bo.serialNumber,
                topicName=bo.topicName,
                productId=report.productId,
                data=bo.data,
                prop=bo.prop,
            )
            # /*根据协议解析后的数据*/
            reportMessage = self.jsonProtocolService.decode(data, None)  # noqa: N806

            reportMessage.serialNumber = bo.serialNumber
            reportMessage.productId = bo.productId
            reportMessage.platformDate = bo.platformDate
            reportMessage.serverType = bo.serverType
            reportMessage.userId = report.userId
            reportMessage.userName = report.userName
            reportMessage.deviceName = report.deviceName
            self.processNoSub(reportMessage, bo.topicName)

    # /** 构建消息 */
    def buildReport(self, bo):  # noqa: N802
        from fastbee.app.common.enums.things_model_type import getType
        from fastbee.web.errors import ServiceException
        from fastbee.web.i18n import message

        serialNumber = self.topicsUtils.parseSerialNumber(bo.topicName)  # noqa: N806
        device = self.deviceService.selectDeviceBySerialNumber(serialNumber)
        if device is None:  # Optional.ofNullable(device).orElseThrow(设备不存在)
            raise ServiceException(message("device.not.exist"))
        # 设置物模型
        thingsModel = self.topicsUtils.getThingsModel(bo.topicName)  # noqa: N806
        thingsModelType = getType(thingsModel)
        bo.type = thingsModelType
        # 产品id
        bo.productId = device.productId
        # 设备编号
        bo.serialNumber = serialNumber
        return device

    # /** 处理网关设备 */
    def processNoSub(self, message, topicName) -> None:  # noqa: N802, A002
        # 处理设备上报数据
        self.handlerReportMessage(message, topicName)

    # /** 处理设备主动上报属性 */
    def handlerReportMessage(self, message, topicName) -> None:  # noqa: N802, A002
        from fastbee.app.common.enums.server_type import ServerType
        from fastbee.app.common.enums.topic_type import TopicType
        from fastbee.app.mq.model.report_data_bo import ReportDataBo

        if message.serverType == ServerType.MQTT:
            # 处理topic以prop结尾上报的数据 (属性)
            if message.serverType == ServerType.MQTT:
                if not topicName.endswith(TopicType.PROPERTY_POST.topicSuffix) and not topicName.endswith(
                    TopicType.PROPERTY_POST_SIMULATE.topicSuffix
                ):
                    return
        report = ReportDataBo()
        report.serialNumber = message.serialNumber
        report.productId = message.productId
        report.dataList = message.valuesInput.thingsModelValueRemarkItem
        report.type = 1
        report.slaveId = message.slaveId
        report.userId = message.userId
        report.userName = message.userName
        report.deviceName = message.deviceName
        # 属性上报执行规则引擎
        report.isRuleEngine = True
        self.dataHandler.reportData(report)
        self.pythonOnlyAlertCheck(report)

    def pythonOnlyAlertCheck(self, report) -> None:
        """Python-only 自动告警比对: 内部自捕获, 失败不影响上报主流程."""
        self.alertRuleService.checkReport(
            report.serialNumber, report.productId, report.deviceName, report.dataList
        )
