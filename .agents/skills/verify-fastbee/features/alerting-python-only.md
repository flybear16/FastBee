# 自动告警（python-only 域）

本仓库在 Java 上游之外新增的域（上游无此代码，表也不在种子快照里）：告警规则在设备上报时求值，命中则落告警日志、可静默、可经 MQTT 通知。

## Sub-features

- 告警规则：`/iot/alertRule/*` 5 个接口（list/{id}/POST/PUT/DELETE）；规则 = 物模型 `identifier` + `operator`（数值比对，支持 `> < >= <= ==`，未知跳过）+ `thresholdValue`，作用于上报的物模型值（域定义见 `fastbee/app/iot/domain/alert_rule.py`）；静默 TTL=`silenceSeconds`（缺省 3600s）。
- 告警日志：`/iot/alertLog/*` **4 个接口**（list/{id}/POST/PUT，无 DELETE——APP 无 delete 封装，落点时就没做）；命中规则自动落 `iot_alert_log` 行（`processStatus=2` 未处理），也可手工 `POST`。
- 静默：同一告警在静默窗口内不重复触发（端到端已四轮复验，见提交 b9e5aa61 的教训）。
- MQTT 通知：命中后经平台客户端向通知主题发布；订阅者收到帧（订阅投递已端到端验证）。
- 相关表：`iot_alert_rule`、`iot_alert_log` —— 都在 `fastbee/db/python_only_schema.sql`，**不在种子快照里**。

## How to get to it (user POV)

用户在告警规则页给某产品的某属性设阈值（如 temperature > 40）→ 设备上报超阈值 → 告警日志页出现一条记录（可配静默不刷屏），订阅通知主题的客户端收到告警报文。

## Driving it with HTTP + MQTT + DB

```bash
uv run python - <<'PY'
import sys, json, time; sys.path.insert(0, "tools"); import conformance
import httpx, redis, pymysql
base, rdb = "http://localhost:8093", 4
c = httpx.Client(base_url=base, timeout=10, trust_env=False)  # 宿主有 SOCKS 代理，必须关 trust_env
tok = conformance.login(c, rdb, 6380)
h = {"Authorization": f"Bearer {tok}"}
db = pymysql.connect(host="localhost", port=3308, user="root", password="fastbee",
                     database="fastbee_verify", cursorclass=pymysql.cursors.DictCursor)
with db.cursor() as cur:
    cur.execute("SELECT product_id,product_name FROM iot_product WHERE status=2 ORDER BY product_id LIMIT 1")
    row = cur.fetchone(); pid, pname = row["product_id"], row["product_name"]
    cur.execute("SELECT identifier FROM iot_things_model WHERE product_id=%s ORDER BY model_id", (pid,))
    ident = cur.fetchone()["identifier"]
# 1) 建规则（字段是 domain 的真名：thresholdValue/silenceSeconds/enable，content 里 {value} 会被替换）
r0 = c.post("/iot/alertRule", json={
    "alertName": "verify-high-temp", "alertLevel": 3, "productId": pid, "productName": pname,
    "identifier": ident, "operator": ">", "thresholdValue": "1",
    "silenceSeconds": 60, "content": "过高 {value}", "enable": 1}, headers=h)
print("create rule:", r0.json())
rules = c.get("/iot/alertRule/list?pageNum=1&pageSize=10", headers=h).json()
rule_id = rules["rows"][0]["alertRuleId"]
# 2) 设备上报超阈值（MQTT 驱动见 telemetry feature，监听端口 1888）→ /{pid}/{sn}/alert/post 收到通知帧、iot_alert_log +1
#    订阅端用 web 客户端：username="web"，password=登录 JWT
# 3) 静默：silenceSeconds 窗口内同设备同规则再报，日志不新增（fire 与否看 GET /iot/alertLog/list 的 total）
PY
```

证据：规则行（`iot_alert_rule`）、命中产生的 `iot_alert_log` 行、订阅通知主题收到的帧、静默窗口前后两次上报的日志行数差。规则求值引擎的字段与分支以 `fastbee/app/iot/domain/alert_rule.py` 及其 service 实现为准——本文件记路径与流程，字段细节随代码走。

## Gotchas

- **恢复种子 = 数据清零**：种子快照不含这两张表（`dbkit.py restore` 自动重建表结构，行不保留）；若遇表不存在，多半是库被手工 drop 过，重跑一次 `dbkit.py restore` 即可。
- 这些接口是 python-only：Java 对照实例上**不存在**，不要试图用 oracle 验 parity——它的验证标准是自身实现与需求，不是上游。
- 规则求值发生在**上报处理链**里：规则建好后必须真实走一次 MQTT 上行才触发，直接改 Redis TSLV 不算数（那不是用户路径）。
- 静默逻辑按窗口判重，验证时要控制两次上报的间隔；间隔本身也是规则行的一部分，改了它预期就变。
- TopicType 白名单：`/alert/post` 曾因不在白名单导致断连（b9e5aa61 修复）；再遇 MQTT 通知相关断连先查白名单。
- 通知订阅端是 **web 身份**：username=`web`、password=登录 JWT，且 **clientId 必须以 `web` 开头**——前缀决定认证分支，别的 clientId（如 `maint-web-sub`）会被路由到设备认证分支直接拒绝，订阅了也永远收不到帧（01-01 维护轮实测踩过）。SUBSCRIBE 要在 CONNACK 之后发，早发的会静默丢失。
- `GET /iot/mqtt/clients` 在干净房的无参形态下照 Java 回 `{"code":500,"msg":null}`——oracle 基线的 stub 条目逐字一致，不是回归（broker_journey 的条件下它才返回会话列表）。
