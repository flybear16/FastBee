# FastBee 复刻 · 验证功能地图

一个 feature 文件 = 一个用户可见的功能域。每个文件回答：它是什么、用户怎么走到它、怎么用本 skill 的 harness 驱动、哪些坑。源码漂移或新功能上线时更新对应文件；map 是本仓库验证的长期事实源，只驱动一个顺手入口的证明不算完整。

| 文件 | 功能域 | 主表面 |
|---|---|---|
| [auth.md](auth.md) | 认证与会话（验证码/登录/getInfo/getRouters/登出） | HTTP |
| [devices.md](devices.md) | 设备管理（列表/详情/设备用户/分组） | HTTP + DB |
| [products-and-things-model.md](products-and-things-model.md) | 产品、分类与物模型（含模板/缓存/同步） | HTTP + DB |
| [telemetry-uplink-downlink.md](telemetry-uplink-downlink.md) | 设备上下行（MQTT 接入、属性上报、指令下发） | MQTT + HTTP + Redis |
| [alerting-python-only.md](alerting-python-only.md) | 自动告警（规则/日志/静默/MQTT 通知，python-only 域） | HTTP + MQTT + DB |

候选后续条目（map 还没建，需要时先补文件再驱动）：定时任务真实触发（`tools/job_journey.py` 的单实例版）、规则脚本（`fastbee/app/ruleEngine/`、脚本日志落盘）、场景联动、视频 SIP/ZLMediaKit（默认关闭，见 SKILL Launch 的 SIP 开关）、固件（`/iot/firmware/*`，python-only）。

共用前提都在 [../SKILL.md](../SKILL.md)：Launch（含干净房）、Doctor、登录配方、清理规矩。路由事实源：`fastapi/docs/inventory/endpoints.json`。
