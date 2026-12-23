"""com.fastbee.data.controller.dashBoard.DashBoardController (springboot/fastbee-open-api/src/main/java/com/fastbee/data/controller/dashBoard/DashBoardController.java):
mqtt状态数据: the embedded broker's own counters.  The broker comes with the runtime (P4); the
session, subscription and retain counts answer the broker-less zeros here."""

from __future__ import annotations

from fastbee.app.common.constant.fast_bee_constant import FastBeeConstant
from fastbee.app.common.core.redis.redis_cache import RedisCache
from fastbee.app.iot.model.dashBoard.dash_mqtt_metrics import DashMqttMetrics
from fastbee.app.iot.model.dashBoard.dash_mqtt_stat import DashMqttStat
from fastbee.web import container
from fastbee.web.jackson import AjaxResult


class DashBoardController:
    def __init__(self) -> None:
        self.redisCache: RedisCache = container.bean("com.fastbee.common.core.redis.RedisCache")
        self.sessionStore = None  # ISessionStore: the broker's session table, the runtime (P4)

    def stats(self) -> AjaxResult:  # mqtt状态数据
        stat = DashMqttStat()
        stat.connection_count = self._session_size()
        stat.connection_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_CONNECT_TOTAL)
        stat.subscription_count = 0  # ClientManager.topicMap.size()
        stat.subscription_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_SUBSCRIBE_TOTAL)
        stat.retain_count = 0  # RetainMsgManager.getSize()
        stat.retain_total = self.getTotal(FastBeeConstant.REDIS.MESSAGE_RETAIN_TOTAL)
        stat.session_count = self._session_size()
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

    def _session_size(self) -> int:
        return 0  # sessionStore.getSessionMap().size(): no broker sessions until the runtime (P4)
