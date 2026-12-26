# FastBee App 与 SDK 子项目说明

> 落盘日期：2026-12-26。对应 FastBee 生态的移动端与硬件端两个独立仓库，已克隆为本仓库根目录下的子项目。

## 一、总览

两个仓库都属于「蜂信物联」（Gitee 组织 beecue，作者 kerwincui），均为 Apache-2.0 协议，2024 年 8 月建仓，仍在活跃维护（最近更新 2026-11）。

| 仓库 | 定位 | 语言 | Star/Fork |
|---|---|---|---|
| [FastBee-App](https://gitee.com/beecue/fastbee-app) | 移动端（人看设备） | JavaScript (UniApp) | 111 / 153 |
| [FastBee-Sdk](https://gitee.com/beecue/fastbee-sdk) | 硬件端（设备连平台） | C/C++ 为主 | 48 / 89 |

三层结构：**App 仓库管"人看设备"，SDK 仓库管"设备连平台"，本仓库（springboot + vue，及 Python 复刻 fastapi/）是中间的平台本体**。App 和 SDK 都通过标准 API / MQTT 协议对接平台。

## 二、FastBee-App（移动端）

UniApp 一套代码发布多端：微信小程序、Android、iOS、H5（Vue2）。

- 技术栈：UniApp + uView 2.0 + Vuex + uChart，Easycom 组件规范
- 实时通信：MQTT over WebSocket——H5 用 ws/wss，小程序和 App 端用 wxs
- 开发工具：HBuilder 3.3+，运行前先 `npm install`

核心功能：

1. 设备配网（单设备全平台支持；多设备配网仅微信小程序）
2. 扫设备二维码绑定到账号（二维码含设备编号、产品 ID）
3. 设备实时监控（`components/deviceMonitor`）与图表展示（uChart）

关键目录：

```
apis/               接口管理 + 拦截器
common/mqttTool/    MQTT 工具
components/         组件库（deviceMonitor 实时监测等）
pages/tarbar/       底部导航（首页/动态/个人中心）
env.config.js       API 与 MQTT 服务器地址配置（改这里对接环境）
manifest.json       各平台配置（uniapp AppId、微信小程序 AppId）
```

对接要点：`env.config.js` 开发默认 `http://localhost:8080` + `ws://localhost:8083/mqtt`。
**本地环境注意**：内置 MQTT broker 已挪到 1884，对接候选端需同步改此文件。
小程序要求接口 https / wss，需 Nginx 挂证书；App 端 wss 偶发失败可能与 mqtt.js 版本有关。

## 三、FastBee-Sdk（硬件端）

设备接入 SDK 与示例集合，语言以 C/C++ 为主。

| 目录 | 平台/语言 | 内容 |
|---|---|---|
| `Arduino/` | C++ | ESP32、ESP8266 示例；`FastBeeArduino` 核心库、`FastBeeBluetooth` 蓝牙配网、`FastBeeGateway` 网关、`FastbeeModbus`、`FastBeeEsp32` 整合框架 |
| `ESP-IDF/` | C | `esp_fastbee_aliyun` 阿里云 IoT 对接示例 |
| `RaspberryPi/` | Python | 树莓派示例 |
| `合宙/` | Lua / C | 合宙芯片（含 Air724）示例 |

功能特性：多协议接入（MQTT、HTTP、CoAP、Modbus、TCP 0x00）、OTA 远程升级、多种配网（AP 模式、蓝牙）、AES/Base64 数据加密、设备认证与日志。

## 四、本地子项目布局（2026-12-26 建立）

两仓库已克隆到本仓库根目录（各自带独立 `.git`，已加入 `.gitignore`，不作为 submodule）：

| 项 | 约定 |
|---|---|
| 位置 | `/home/east/ws2026/FastBee/fastbee-app`、`/home/east/ws2026/FastBee/fastbee-sdk` |
| 上游 | remote `origin` → Gitee（beecue），**仅拉取**：push URL 已置为 `DISABLED` |
| 下游 | remote `fork` → GitHub 私有仓库 `flybear16/fastbee-app`、`flybear16/fastbee-sdk`（均 PRIVATE，已推送 master） |

remote 命名与主仓库习惯一致（origin=上游，fork=自己的仓库）。

推送上游会被拒绝（push URL 为 DISABLED）；拉取上游更新后推送下游：

```bash
git -C fastbee-app pull origin master && git -C fastbee-app push fork master
```
