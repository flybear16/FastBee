"""com.fastbee.data.controller.dashBoard.DashBoardController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/dashBoard/DashBoardController.java):
mqtt状态数据: the embedded broker's own counters, read from its session table, its topic map
and its retained messages."""

from __future__ import annotations

from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.core.redis.redis_cache import RedisCache
from fastbee.app.iot.model.dashBoard.dash_mqtt_metrics import DashMqttMetrics
from fastbee.app.iot.model.dashBoard.dash_mqtt_stat import DashMqttStat
from fastbee.app.mqtt.manager import client_manager
from fastbee.app.mqtt.manager.retain_msg_manager import RetainMsgManager
from fastbee.web import container
from fastbee.web.jackson import AjaxResult


class DashBoardController:
    def __init__(self) -> None:
        self.redisCache: RedisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.sessionStore = container.bean("com.fastbee.base.service.ISessionStore")

    def stats(self) -> AjaxResult:  # mqtt状态数据
        stat = DashMqttStat()
        stat.connection_count = len(self.sessionStore.getSessionMap())
        stat.connection_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_CONNECT_TOTAL)
        stat.subscription_count = len(client_manager.topicMap)
        stat.subscription_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_SUBSCRIBE_TOTAL)
        stat.retain_count = RetainMsgManager.getSize()
        stat.retain_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_RETAIN_TOTAL)
        stat.session_count = len(self.sessionStore.getSessionMap())
        stat.session_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_CONNECT_TOTAL)
        return AjaxResult.success(stat)

    def metrics(self) -> AjaxResult:  # mqtt统计
        metrics = DashMqttMetrics()
        metrics.send_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_SEND_TOTAL)
        metrics.receive_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_RECEIVE_TOTAL)
        metrics.auth_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_AUTH_TOTAL)
        metrics.connect_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_CONNECT_TOTAL)
        metrics.subscribe_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_SUBSCRIBE_TOTAL)
        metrics.today_received = self.getTotal(FastBeeConstant.REDIS.MESSAGE_RECEIVE_TODAY)
        metrics.today_send = self.getTotal(FastBeeConstant.REDIS.MESSAGE_SEND_TODAY)
        return AjaxResult.success(metrics)

    def getTotal(self, key: str) -> int:  # noqa: N802
        value = self.redisCache.getCacheObject(key)
        return 0 if value is None else value

