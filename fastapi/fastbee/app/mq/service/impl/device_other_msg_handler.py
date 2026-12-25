"""com.fastbee.mq.service.impl.DeviceOtherMsgHandler (springboot/fastbee-gateway/fastbee-mq/src/main/java/com/fastbee/mq/service/impl/DeviceOtherMsgHandler.java):
非属性消息消息处理入口 — the uplink switch of the EMQX mode and the simulate path, on the topic's
4th segment: info, ntp, property (get), function, event, property-offline, function-offline,
property-online and function-online."""

from __future__ import annotations

import logging

from fastbee.web import container

log = logging.getLogger("fastbee.DeviceOtherMsgHandler")


class DeviceOtherMsgHandler:
    def __init__(self) -> None:
        self.topicsUtils = container.bean("com.fastbee.common.utils.gateway.mq.TopicsUtils")  # noqa: N815
        self.dataHandler = container.bean("com.fastbee.mq.service.IDataHandler")  # noqa: N815
        self.messagePublish = container.bean("com.fastbee.mq.service.IMqttMessagePublish")  # noqa: N815

    # /** 非属性消息消息处理入口 */
    def messageHandler(self, bo) -> None:
        name = self.topicsUtils.parseTopicName(bo.topicName)
        data = self.buildReportData(bo)
        if name == "info":
            self.dataHandler.reportDevice(data)
        elif name == "ntp":
            self.messagePublish.publishNtp(data)
        elif name == "property":
            # 接收 property/get 模拟设备数据
            type = self.topicsUtils.parseTopicName4(bo.topicName)  # noqa: N806, A001
        elif name == "function":
            data.isShadow = False
            data.type = 2
            data.isRuleEngine = True
            self.dataHandler.reportData(data)
        elif name == "event":
            data.type = 3
            data.isRuleEngine = True
            self.dataHandler.reportEvent(data)
        elif name == "property-offline":
            data.isShadow = True
            data.type = 1
            self.dataHandler.reportData(data)
        elif name == "function-offline":
            data.isShadow = True
            data.type = 2
            self.dataHandler.reportData(data)
        elif name == "property-online":
            pass
        elif name == "function-online":
            type = self.topicsUtils.parseTopicName4(bo.topicName)  # noqa: N806, A001
            if type == "get":
                log.info("function-online:%s", str(bo))
                # 处理功能下发
                self.messagePublish.sendFunctionMessage(bo)

    # /**组装数据*/
    def buildReportData(self, bo):
        from fastbee.app.mq.model.report_data_bo import ReportDataBo

        message = bytes(bo.data or b"").decode("utf-8", "replace")  # new String(bo.getData())
        log.info("收到设备信息[%s]", message)
        productId = self.topicsUtils.parseProductId(bo.topicName)  # noqa: N806
        dataBo = ReportDataBo()
        dataBo.message = message
        dataBo.productId = productId
        dataBo.serialNumber = bo.serialNumber
        dataBo.isRuleEngine = False
        return dataBo
