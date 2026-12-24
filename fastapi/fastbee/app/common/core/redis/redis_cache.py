"""com.fastbee.common.core.redis.RedisCache (springboot/fastbee-common/src/main/java/com/fastbee/common/core/redis/RedisCache.java).

Every value goes through the fastjson2 serializer the Java backend uses (fastbee.fastjson), so a
key written here reads back in Java and the other way round. The sorted-set methods use the
StringRedisTemplate in Java: plain strings.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

import redis

from fastbee import fastjson
from fastbee.web.errors import JavaError
from fastbee.web.jackson import LinkedHashMap

log = logging.getLogger("fastbee.redis")

NANOSECONDS, MICROSECONDS, MILLISECONDS, SECONDS, MINUTES, HOURS, DAYS = (
    "NANOSECONDS",
    "MICROSECONDS",
    "MILLISECONDS",
    "SECONDS",
    "MINUTES",
    "HOURS",
    "DAYS",
)
_UNIT_SECONDS = {
    NANOSECONDS: 1e-9,
    MICROSECONDS: 1e-6,
    MILLISECONDS: 1e-3,
    SECONDS: 1,
    MINUTES: 60,
    HOURS: 3600,
    DAYS: 86400,
}
_NUMERIC = re.compile(r"[0-9]*\.?[0-9]+")


def _serialize(value: Any) -> bytes:
    """FastJson2JsonRedisSerializer.serialize: null gives no bytes."""
    return b"" if value is None else fastjson.dumps(value).encode()


class RedisCache:
    def __init__(self, client: redis.Redis):
        self.redisTemplate = client

    # ------------------------------------------------------------ values

    def setCacheObject(
        self, key: str, value: Any, timeout: int | None = None, timeUnit: str | None = None
    ) -> None:
        """缓存基本的对象，Integer、String、实体类等。  A null value is stored as no bytes at all,
        the way FastJson2JsonRedisSerializer serializes it."""
        raw = _serialize(value)
        if timeout is None:
            self.redisTemplate.set(key, raw)
        else:
            # Spring hands the driver a long in the unit's millis; the float product must not leak
            self.redisTemplate.set(key, raw, ex=round(timeout * _UNIT_SECONDS[timeUnit or SECONDS]))

    def expire(self, key: str, timeout: int, unit: str = SECONDS) -> bool:
        """设置有效时间；true=设置成功"""
        return bool(self.redisTemplate.expire(key, round(timeout * _UNIT_SECONDS[unit])))

    def getExpire(self, key: str) -> int:
        """有效时间，秒；-2 键不存在，-1 永不过期"""
        return int(self.redisTemplate.ttl(key))

    def hasKey(self, key: str) -> bool:
        return bool(self.redisTemplate.exists(key))

    containsKey = hasKey

    def getCacheObject(self, key: str) -> Any:
        raw = self.redisTemplate.get(key)
        return None if not raw else fastjson.loads(raw)

    def deleteObject(self, key) -> bool:
        if isinstance(key, (list, tuple, set, frozenset)):
            return self.redisTemplate.delete(*key) > 0 if key else False
        return self.redisTemplate.delete(key) > 0

    def incr(self, key: str, delta: int) -> int:
        """递增；delta 必须大于 0"""
        if delta < 0:
            raise JavaError("递增因子必须大于0")
        return int(self.redisTemplate.incrby(key, delta))

    def incr2(self, key: str, liveTime: int) -> int:
        """计数器自增，返回自增前的值；第一次自增时按小时设置过期时间"""
        current = int(self.redisTemplate.incr(key))
        if current == 1 and liveTime > 0:
            self.redisTemplate.expire(key, liveTime * 3600)
        return current - 1

    # ------------------------------------------------------------ lists, sets, hashes

    def setCacheList(self, key: str, dataList: list) -> int:
        return self.redisTemplate.rpush(key, *[_serialize(item) for item in dataList]) if dataList else 0

    def getCacheList(self, key: str) -> list:
        return [fastjson.loads(raw) for raw in self.redisTemplate.lrange(key, 0, -1)]

    def setCacheSet(self, key: str, dataSet) -> int:
        return self.redisTemplate.sadd(key, *[_serialize(item) for item in dataSet]) if dataSet else 0

    def getCacheSet(self, key: str) -> list:
        return [fastjson.loads(raw) for raw in self.redisTemplate.smembers(key)]

    def setCacheMap(self, key: str, dataMap: dict | None) -> None:
        if dataMap is not None and dataMap:
            self.redisTemplate.hset(
                key, mapping={field: _serialize(value) for field, value in dataMap.items()}
            )

    def getCacheMap(self, key: str) -> dict:
        return LinkedHashMap(
            {field.decode(): fastjson.loads(raw) for field, raw in self.redisTemplate.hgetall(key).items()}
        )

    def setCacheMapValue(self, key: str, hKey: str, value: Any) -> None:
        self.redisTemplate.hset(key, hKey, _serialize(value))

    def getCacheMapValue(self, key: str, hKey: str) -> Any:
        raw = self.redisTemplate.hget(key, hKey)
        return None if raw is None else fastjson.loads(raw)

    def getMultiCacheMapValue(self, key: str, hKeys) -> list:
        return [
            None if raw is None else fastjson.loads(raw) for raw in self.redisTemplate.hmget(key, list(hKeys))
        ]

    def deleteCacheMapValue(self, key: str, hKey: str) -> bool:
        return self.redisTemplate.hdel(key, hKey) > 0

    def keys(self, pattern: str) -> list[str]:
        return [key.decode() for key in self.redisTemplate.keys(pattern)]

    def scan(self, query: str) -> list[str]:
        """根据条件扫描所有键"""
        out = []
        for _, batch in self.redisTemplate.scan_iter(match=query, count=1000):
            out.append(batch.decode())
        return out

    # ------------------------------------------------------------ sets and sorted sets of strings

    def _quiet(self, work, fallback):
        try:
            return work()
        except redis.RedisError:  # Java prints the stack trace and returns the fallback
            log.exception("Redis operation failed")
            return fallback

    def sAdd(self, key: str, *values) -> int:
        return self._quiet(lambda: self.redisTemplate.sadd(key, *[_serialize(value) for value in values]), 0)

    def sSetAndTime(self, key: str, time: int, *values) -> int:
        def add():
            count = self.redisTemplate.sadd(key, *[_serialize(value) for value in values])
            if time > 0:
                self.expire(key, time)
            return count

        return self._quiet(add, 0)

    def setRemove(self, key: str, *values) -> int:
        return self._quiet(lambda: self.redisTemplate.srem(key, *[_serialize(value) for value in values]), 0)

    def zSetAdd(self, key: str, value: str, score: float) -> bool:
        return self._quiet(lambda: bool(self.redisTemplate.zadd(key, {value: score})), False)

    def zRem(self, key: str, *values) -> bool:
        return self._quiet(lambda: self.redisTemplate.zrem(key, *values) is not None, False)

    def zRemBySocre(self, key: str, start: float, end: float) -> int | None:
        return self._quiet(lambda: int(self.redisTemplate.zremrangebyscore(key, start, end)), None)

    def zRank(self, key: str, value: str) -> int | None:
        return self._quiet(
            lambda: None if (rank := self.redisTemplate.zrank(key, value)) is None else int(rank), None
        )

    def zRange(self, key: str, start: int, end: int) -> list[str] | None:
        return self._quiet(
            lambda: [member.decode() for member in self.redisTemplate.zrange(key, start, end)], None
        )

    def zRangeByScore(self, key: str, start: float, end: float) -> list[str] | None:
        return self._quiet(
            lambda: [member.decode() for member in self.redisTemplate.zrangebyscore(key, start, end)], None
        )

    def zSize(self, key: str) -> int | None:
        return self._quiet(lambda: int(self.redisTemplate.zcard(key)), None)

    def getListKeyByPrefix(self, prefix: str) -> list[str]:
        return self.keys(prefix + "*")

    # ------------------------------------------------------------ raw hashes

    def hashScan(self, key: str, pattern: str | None = None, count: int = 1000):
        """匹配获取键值对，pattern 为 None 时获取全部"""
        for field, raw in self.redisTemplate.hscan_iter(key, match=pattern, count=count):
            yield field.decode(), fastjson.loads(raw)

    def hashEntity(self, key: str) -> dict:
        """boundHashOps(key).entries(): the values come back through the template's value
        serializer, so a stored String is that String again, the JSON text it serializes to, not
        the quoted literal kept in Redis (hashGetAllByKeys reads the raw bytes instead)."""
        return {field.decode(): fastjson.loads(raw) for field, raw in self.redisTemplate.hgetall(key).items()}

    def hashPutAll(self, key: str, maps: dict) -> None:
        """opsForHash().putAll: the hash values go through the template's value serializer, so a
        String is stored as the JSON string it serializes to, and read back as that String.  An
        empty map writes nothing, as DefaultHashOperations.putAll does."""
        if maps:
            self.redisTemplate.hset(key, mapping={field: _serialize(value) for field, value in maps.items()})

    def hashPutAllObj(self, key: str, maps: dict) -> None:
        self.redisTemplate.hset(key, mapping={field: _serialize(value) for field, value in maps.items()})

    def hashGetAllByKeys(self, keys, hkeyCondition: str = "") -> dict:
        """批量获取设备物模型值；hkeyCondition 是字段名后缀，空串不过滤"""
        mapList: dict = {}
        for key in keys:
            result = self.redisTemplate.hgetall(key)
            if not result:
                return {}
            answer = {
                field.decode(): raw.decode()
                for field, raw in result.items()
                if not hkeyCondition or field.decode().endswith(hkeyCondition)
            }
            mapList[key] = answer
        return mapList

    def hashGetAllMatchByKeys(self, keys, operator: str, id: str, triggerValue: str) -> dict:
        """批量获取匹配触发器的物模型值（定时告警用）"""
        mapList: dict = {}
        for key in keys:
            result = self.redisTemplate.hgetall(key)
            if not result:
                return {}
            for field, raw in result.items():
                field = field.decode()
                if field in (id, id + "#V"):
                    value = json.loads(json.loads(raw))["value"]
                    if self._ruleResult(operator, value, triggerValue):
                        mapList[key] = value
        return mapList

    def getStringAllByKeys(self, keys) -> dict:
        """根据key集合获取字符串"""
        mapList: dict = {}
        for key in keys:
            raw = self.redisTemplate.get(key)
            if raw is None:
                return {}
            mapList[key] = raw.decode()
        return mapList

    @staticmethod
    def _ruleResult(operator: str, value: str, triggerValue: str) -> bool:
        """规则匹配结果"""
        if value == "":
            return False
        if operator in (">", "<", ">=", "<="):
            if _NUMERIC.fullmatch(value) and _NUMERIC.fullmatch(triggerValue):
                return _compare(operator, float(value), float(triggerValue))
            return False
        if operator == "=":
            return value == triggerValue
        if operator == "!=":
            return value != triggerValue
        if operator == "contain":
            return triggerValue in value
        if operator == "notcontain":
            return triggerValue not in value
        return False


def _compare(operator: str, left: float, right: float) -> bool:
    return {">": left > right, "<": left < right, ">=": left >= right, "<=": left <= right}[operator]
