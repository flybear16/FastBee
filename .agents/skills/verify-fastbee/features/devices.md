# 设备管理

平台管理员与用户对设备的主 CRUD 面；设备状态（在线/离线）由内嵌 broker 的会话表驱动。

## Sub-features

- 设备列表/详情：`GET /iot/device/list`（分页、按产品/状态过滤）、`GET /iot/device/{deviceId}`。
- 设备增删改：`POST/PUT /iot/device`、`DELETE /iot/device/{deviceIds}`（逻辑删除，`del_flag`）。
- 设备的物模型值：`GET /iot/device/thingsModelValue/{deviceId}`（读 Redis `TSLV:{product_id}_{SN大写}` 的缓存视图）。
- 设备用户：`/iot/deviceUser/*` 8 个接口（授权用户、分享 `GET /iot/deviceUser/shareUser`、`POST /iot/deviceUser/addDeviceUsers`）。
- 分组：`/iot/group/*` 8 个接口（含 `GET /iot/group/getDeviceIds/{groupId}`、`PUT /iot/group/updateDeviceGroups`）。
- 设备日志：设备日志 3 个接口 + 事件日志（上下线 logType 5/6 落 `iot_event_log`；属性历史 logType=1 才落 `iot_device_log`——不驱动 is_history 属性时它是空的）。

## How to get to it (user POV)

前端"设备管理"页：列表 → 点开详情看运行状态与物模型值；"分组"页把设备挂到分组；设备分享给子用户后在"设备用户"里可见。设备列表里的在线状态来自 broker 会话表每分钟对账（种子任务 `syncDeviceStatus`）。

## Driving it with HTTP + DB

```bash
tok=<Doctor 拿到的 token>
curl -s "http://localhost:8093/iot/device/list?pageNum=1&pageSize=5" -H "Authorization: Bearer $tok"
uv run tools/dbkit.py diff --a fastbee_seed --b fastbee_verify   # 驱动前后对比行
```

选中驱动对象：`docker exec fastbee-mysql mysql -uroot -pfastbee fastbee_verify -e "SELECT d.device_id,d.serial_number,d.product_id,d.status,p.status AS product_status FROM iot_device d JOIN iot_product p USING(product_id) ORDER BY d.device_id"` —— 取 `product_status=2`（已发布）产品的设备做后续 MQTT/上下行驱动。

证据：列表响应、详情响应、增/删前后的 `iot_device` 行（dbkit diff）、`thingsModelValue` 与 Redis TSLV 键的一致性。

## Gotchas

- 设备 `status` 会自己变：每分钟 `syncDeviceStatus` 以 broker 会话表为准纠正状态并下发；异常断开的设备按 Java 缺陷照搬会一直"在线"直到重连/被踢/实例重启。看到"在线"别当回归，先查会话表（`GET /iot/mqtt/clients` 不带过滤）。
- 删除是**物理 DELETE**（两侧 DeviceMapper 都是硬删，代码里不写 `del_flag='2'`）——行真的没了，dbkit diff 少行是预期不是误报。另：`DELETE /iot/device/{ids}` 传多个 id **只删第一个**（`deviceIds[0]`，照搬 Java）。
- 分页参数错误（`pageNum`/`pageSize` 越界）有专门行为，属 `edge` 层覆盖面。
- 种子设备属于种子产品，`mqtt_account/mqtt_password` 在 `iot_product` 行上，不在设备行上。
