# 设备上下行（MQTT 接入、属性上报、指令下发）

物联网平台的心脏：真设备经内嵌 broker 接入，上报物模型值；平台经同一 broker 下发指令。HTTP、Redis、DB、broker 四处都留痕，是最能证明"整个应用活着"的 feature。

## Sub-features

- 设备接入认证：简单认证 clientId `S&{sn}&{product_id}&1` + 产品 `mqtt_account`/`mqtt_password`；加密认证 `E&...` + AES(`password&过期毫秒`, `mqtt_secret`)；错误密码拒绝并有 Redis 失败计数（`mqtt:auth:fail:*`）；未知 sn 自动添加设备。
- 订阅 ACL：**设备主体订阅一律放行**（归属判定在认证时做），产品/主题归属限制只对 web 主体生效，SERVER 另有发布后缀白名单；非法过滤器（`#`/`+` 开头、无 `/` 等）直接断开连接。
- 上行：`POST /{product_id}/{sn}/property/post`，payload `[{"id":"temperature","value":"30.5"},...]` → 值写 Redis `TSLV:{product_id}_{SN大写}`（hash，field=identifier，value=ValueItem JSON）、写设备日志、经 `/{product_id}/{sn}/ws/service` **MQTT 主题**扇出（前台以 web 客户端订阅该主题可见，无独立 WebSocket 通道）；`/property/simulate/post` 同样落值。
- 下行：平台发布到 `/{product_id}/{sn}/function/get`（服务调用走 shadow 分支），订阅中的设备收到帧；`iot_function_log` 落一行。
- 在线状态：连接/断开改 `iot_device.status`、写 `device:online:list`（Redis zset）与 `iot_event_log`，计数器在 `message:*`。
- 会话表：`GET /iot/mqtt/clients` 读 broker 会话（平台自己的 `server-<毫秒>` 客户端常驻其中）。

## How to get to it (user POV)

用户给真设备（或 APP 的模拟设备）配好 MQTT 地址和三元组 → 设备连上、状态变"在线" → 上报属性，详情页物模型值刷新 → 用户在平台点"功能下发"，设备收到指令。这条链每一环都可观测。

## Driving it with MQTT + HTTP + Redis

选设备和凭据的 SQL、payload 形状、TSLV 键名都在 SKILL.md 的 Drive 节；逐帧收发的完整参照实现是 `tools/broker_journey.py`（两侧比对版，单侧驱动直接抄它的 `Side`/`Client` 用法）。最小上行验证（干净房端口代入）：

```bash
uv run python - <<'PY'
import httpx, json, redis, pymysql
# 1) 从种子挑已发布产品的设备，读产品三元组
db = pymysql.connect(host="localhost", port=3308, user="root", password="fastbee",
                     database="fastbee_verify", cursorclass=pymysql.cursors.DictCursor)
with db.cursor() as cur:
    cur.execute("SELECT product_id,mqtt_account,mqtt_password FROM iot_product WHERE status=2 AND vertificate_method IS NOT NULL ORDER BY product_id")
    p = cur.fetchall()[0]
    cur.execute("SELECT device_id,serial_number FROM iot_device WHERE product_id=%s ORDER BY device_id", (p["product_id"],))
    d = cur.fetchone()
topic = f"/{p['product_id']}/{d['serial_number']}"
# 2) 设备连 broker（干净房监听端口），上报两条真 identifier
import paho.mqtt.client as mqtt
from paho.mqtt.client import CallbackAPIVersion
got = []
c = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=f"S&{d['serial_number']}&{p['product_id']}&1")
c.on_message = lambda cl,u,m: got.append((m.topic, m.payload))
c.username_pw_set(p["mqtt_account"], p["mqtt_password"])
c.connect("localhost", 1888, 60)          # broker TCP 监听端口（干净房 1888）
c.loop_start()
c.publish(topic + "/property/post", '[{"id":"temperature","value":"30.5"},{"id":"humidity","value":"60"}]', 1)
import time; time.sleep(1)
# 3) 三处落痕
r = redis.Redis(port=6380, db=4)
tslv = {k.decode(): v.decode() for k, v in r.hgetall(f"TSLV:{p['product_id']}_{d['serial_number'].upper()}").items()}
import sys; sys.path.insert(0, "tools"); import conformance
hc = httpx.Client(base_url="http://localhost:8093", timeout=10, trust_env=False)  # trust_env=False: 宿主有 SOCKS 代理
tok = conformance.login(hc, 4, 6380)
info = hc.get(f"/iot/device/thingsModelValue/{d['device_id']}",
              headers={"Authorization": f"Bearer {tok}"}).json()
print("tslv:", tslv); print("http:", info.get("code")); print("frames:", got)
c.disconnect(); c.loop_stop()
PY
```

证据：MQTT 发布/收帧记录、`TSLV:...` 的 hash 内容、`thingsModelValue` HTTP 响应、`iot_event_log` 的上线行、`device:online:list` 成员。

## Gotchas

- 两个端口概念：**监听**端口由 `FASTBEE_BROKER_LISTEN_PORT`/`FASTBEE_BROKER_WS_LISTEN_PORT` 环境变量决定（干净房 1888/8094）；接口里回答的**配置**端口恒为 `--server.broker.port=1885`/`websocket-port=8084`。连错端口是环境错误不是产品缺陷。
- 内嵌模式只落库 `property/post`；事件、设备信息、对时、应答类上报只转发给订阅者不落库（Java 半成品照搬）。
- Java 缺陷照搬三条：异常断开不清会话（设备"在线"到重连/被踢/重启）、遗嘱消息存而不发、QoS2 不去重。驱动时撞到别当 bug。
- 种子里唯一启用的规则脚本是 **Groovy 源码**（product 41，"消息转发规则"），而 Python 引擎的编译器只认 Python——**全新种子下每次上行它都编译失败**（实例日志出现"规则脚本执行发生错误"），payload **原样通过**。payload 没被改写不是 bug；改写只在把脚本 PUT 成 Python 版之后才发生（`tools/script_journey.py` 就是这么做的）。
- 平台自己的 `server-<毫秒>` 会话常在会话表里；比对会话数时把它算进去。
- broker_journey 类比对要求**刚重启**的实例（旧会话会污染会话表，脚本会自检并拒绝）；单实例驱动没这要求，但解释会话表内容时记住它。
