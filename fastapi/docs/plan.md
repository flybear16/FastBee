# 移植计划

本文列出把 Java 后端移植到 Python 的工作单元、执行顺序和每个单元的验收方式。设计理由见 [architecture.md](architecture.md)。

## 目标和完成标准

目标是 `springboot/` 的 Python 复刻。HTTP 接口的路径、参数、状态码和响应体不变，MySQL 表结构和数据不变，`vue/` 前端不改代码即可使用。

下面的每一条都可以用一条命令检验。全部成立时移植完成。

| # | 完成标准 | 检验命令 |
|---|---|---|
| 1 | 427 个清单接口的路由存在，安全边界相同 | `uv run python tools/conformance.py compare --layer anonymous --target http://localhost:8090 --db fastbee_candidate --redis-db 1`，输出 `DIFF=0` |
| 2 | 全部 GET 接口的响应与 Java 逐字节一致，含键顺序（`/async/test` 除外：20000×200 自压测，照抄实现但不带令牌发送） | 同上，`--layer authed` |
| 3 | HTTP 层行为一致：尾斜杠、未知路径、错误方法、HEAD、OPTIONS、CORS、错误输入 | 同上，`--layer edge` |
| 4 | 216 个写接口的响应一致，调用后的数据库逐行一致 | 同上，`--layer write` |
| 5 | 设备通过 MQTT 接入、上报、下发，两边的应答、下发的报文、留下的数据库行和 Redis 键一致 | `uv run python tools/broker_journey.py`（接入、订阅、发布、下发报文、属性上报落库，69 步已一致） |
| 6 | 种子里的定时任务按计划触发，`sys_job_log` 两边一致 | `uv run python tools/job_journey.py`（已建成：17 步一致） |
| 7 | 设备上报和下发经过规则脚本后的主题、载荷、物模型值和设备日志两边一致 | `uv run python tools/script_journey.py`（已建成：18 步一致） |
| 8 | 设备按 GB28181 接入（REGISTER 摘要认证）、心跳、目录、报警，平台下发云台控制，两边的 UDP 应答、数据库行与 MQTT 事件一致 | `uv run python tools/sip_signal_journey.py`（两边以 `sip.enabled=true` 启动：51 步已一致） |
| 9 | 前端指向复刻版后，登录、首页、设备、产品、场景页面可用 | 浏览器脚本走一遍，无失败的请求 |
| 10 | 测试和静态检查通过 | `uv run pytest -q` 和 `bash tools/lint.sh` |

清单里有 427 个接口，全部已部署：`fastbee-plugs/fastbee-http` 的 30 个于 2026-12-27 随上游激活（提交 39596846）进入运行包——此前该模块的 jar 不在 `BOOT-INF/lib`、对照实例一律 404，按 H1 拍板排除在比对数字之外。

## 现状

框架层已完成：请求管线、Jackson 读写、MyBatis 引擎、JDBC 取值、fastjson2（读入标量字段与无类型树都经 jar 核验）、富文本净化器、四层比对台（匿名、带令牌的 GET、HTTP 边界行为、写接口）。427 个接口都已注册并移植，没有桩（P0.6 登录链路 4 个，P0.8 通知公告 5 个，S2 字典、参数、翻译 25 个，S1 部门 6 个、岗位 7 个、菜单管理 7 个、角色 15 个、用户 14 个、个人中心 4 个，S3 登录日志 5 个、操作日志 4 个、在线用户 2 个、缓存 7 个、服务器 1 个，S4 通用上传下载 4 个、注册 1 个、接口文档页 1 个、测试接口 6 个，I1 产品 14、物模型 14、物模型模板 12、协议 6、分类 5、授权 4、客户端 4，I2 设备 20、设备用户 8、分组 8、设备日志 3、定时任务 8、运行时 4、用户社交 3、MQTT 客户端管理 2，I3 新闻 8、新闻分类 7、事件日志 6、功能日志 6、脚本 8、场景联动 7、数据中心 2、仪表盘 2，Q1 定时任务 8、调度日志 5，G1 代码生成 13，I6 视频 49（36 个 `/sip` 接口与 13 个 ZLM 回调；SIP 信令与 UDP 监听留到 P4），I4 应用端 32（语言 6、偏好 6、三方平台 6、三方登录 7、微信 7），I5 工具 12（注册、用户选择列表、MQTT 认证与回调、上传下载、SDK 生成、话题与编解码；登出属于安全链路，不在清单里），H1 的 HTTP 插件 30 个（Forest 示例；2026-12-27 上游激活后移植比对，见下）。Quartz 的 CronExpression 与调度器键值（`fastbee/quartz.py`）经 CronOracle 对 jar 核验；SimpleDateFormat.parse 经 DateFormatOracle 核验。`/profile/**` 的静态文件由 `fastbee/web/resources.py` 按 Spring MVC 的 `ResourceHttpRequestHandler` 回答（媒体类型、条件请求、字节范围）。Excel 的导出和导入（`ExcelUtil`）已经移植，36 个导出接口共用它。

2026-12-26 浏览器级总验收通过：397 个已部署接口的 handler 全部在位（UNPORTED=0），33 个前端路由走查 31 个全绿（两个后端控制台页一是 Druid，已按拍板用等价页面替代，一是 springfox，属已记录偏差），关键 CRUD 闭环，定时任务与 MQTT 冒烟正常。四层全量回归与全部旅程的最后一次 0 差异记录在 R4 验收（2026-12-25）；此后的修复（Druid 等价页、OCR 评审修复、retained 推送修复）各自带单元测试并通过全量 pytest。走查报告在 `.run/notes/total-acceptance.md`（不属于版本库）。

2026-12-27：fastbee-http 30 个接口随上游激活（39596846）纳入复刻。上游实测暴露该模块从未被接进运行时（根 pom 连 dependencyManagement 都没有它），补齐后 oracle 真实应答，行为矩阵成为移植规格：amap 三端点真外呼（时间戳易变→shape 模式）、gitee/12306 走占位符缺失的定长 500 串、上传族按 HashMap 桶序落盘、下载族把报文体写进实例 cwd 的 `D:\TestDownload\...` 字面反斜杠名、多个端点按 Java 硬编码自调用 localhost:8080 无凭证吃 401。Python 侧 Forest 等价层 + 五个 controller + FileService 共 416 行，探针 29/29 逐行一致（amap timestamp 除外）；四层比对在隔离候选（8092）全绿：匿名 393+9、带令牌 184+8、边界 125、写 874+10+7。`/async/test`（20000×200 自压测，约小时级）忠实实现但不带令牌发送（conformance 的 UNSENT_AUTHED）。

## 工作单元

每个单元对应一组 Java 控制器，连同控制器用到的服务、Mapper 接口和 Mapper XML。“写接口”一列是不含 GET 的接口数。编号是该单元接口在清单里的序号范围。

| 单元 | 范围 | 接口 | 写接口 | 清单序号 | 控制器 |
|---|---|---|---|---|---|
| P0.6 | 登录链路（已完成） | 5 | 1 | 001–230 | `SysIndexController`、`CaptchaController`、`SysLoginController` |
| S1 | 用户、部门、岗位、角色、菜单、个人中心（已完成） | 52 | 31 | 310–383 | `SysUserController`、`SysDeptController`、`SysPostController`、`SysRoleController`、`SysMenuController`、`SysProfileController` |
| S2 | 字典、参数、通知公告、翻译（已完成） | 30 | 19 | 302–366 | `SysDictDataController`、`SysDictTypeController`、`SysConfigController`、`SysNoticeController`、`SysTranslateController` |
| S3 | 监控：缓存、登录日志、操作日志、在线用户、服务（已完成） | 19 | 10 | 231–262 | `CacheController`、`SysLogininforController`、`SysOperlogController`、`SysUserOnlineController`、`ServerController` |
| S4 | 通用：文件上传下载、注册、接口文档页、测试接口（已完成，连同 `/profile/**` 静态文件和 I5 的 NTP 接口） | 12 | 6 | 030–404 | `CommonController`、`SysRegisterController`、`SwaggerController`、`TestController`、`TestController2` |
| I1 | 产品、物模型、协议、分类、授权、客户端、物模型模板（已完成） | 58 | 35 | 057–263 | `ThingsModelController`、`ThingsModelTemplateController`、`ProductController`、`ProtocolController`、`CategoryController`、`ProductAuthorizeController`、`OauthClientDetailsController`、`AuthResourceController` |
| I2 | 设备、设备用户、分组、设备日志、设备任务、运行时、用户社交（已完成；MQTT 客户端管理 2 个读内嵌 broker 的会话表，见 R1） | 56 | 23 | 077–208 | `DeviceController`、`DeviceUserController`、`DeviceLogController`、`DeviceJobController`、`GroupController`、`DeviceRuntimeController`、`NettyManagerController`、`UserSocialController` |
| I3 | 新闻、新闻分类、事件日志、功能日志、脚本、场景联动、统计（已完成） | 46 | 27 | 027–205 | `NewsController`、`NewsCategoryController`、`EventLogController`、`FunctionLogController`、`ScriptController`、`SceneController`、`DataCenterController`、`DashBoardController` |
| I4 | 应用端：语言、偏好、三方登录、三方平台、微信（已完成） | 32 | 18 | 006–414 | `AppLanguageController`、`AppPreferencesController`、`SocialLoginController`、`SocialPlatformController`、`WeChatController` |
| I5 | 工具：注册、用户选择列表、解码、NTP、MQTT 认证与回调、上传下载、SDK 生成、话题（已完成） | 12 | 6 | 218–229 | `ToolController` |
| I6 | 视频：SIP 设备与通道、SIP 配置、流媒体、播放器、云台、ZLM 回调（已完成 HTTP 层；SIP 信令留到 P4） | 49 | 34 | 266–427 | `SipDeviceController`、`SipDeviceChannelController`、`SipConfigController`、`MediaServerController`、`PlayerController`、`PtzController`、`ZmlHookController` |
| G1 | 代码生成（已完成） | 13 | 3 | 391–403 | `GenController` |
| H1 | HTTP 插件：Forest 示例、异步、上传、下载、拦截器（已完成；2026-12-27 上游激活 39596846 后移植比对） | 30 | 12 | 002–407 | `ForestExampleController`、`TestAsyncController`、`TestUploadController`、`TestDownloadController`、`InterceptorController` |
| Q1 | 定时任务与任务日志（已完成） | 13 | 9 | 238–250 | `SysJobController`、`SysJobLogController` |

合计 427 个接口，其中 193 个 GET、234 个写接口。单元表由 `docs/inventory/endpoints.json` 生成。改动清单后，按控制器重新计数。H1 的 30 个接口自 2026-12-27 起随上游激活纳入移植与比对（`/async/test` 只匿名发送，带令牌层除外）。

## 每个单元的交付和验收

移植一个单元时，遵循下面的约束：

- 一个 Java 类对应一个 Python 模块，路径是 `fastbee/app/<Java 包路径>/<snake_case 类名>.py`。Java 的方法名和字段名原样保留。
- 控制器和服务逐行对应 Java 源码。SQL 不重写，走 `fastbee/mybatis/` 引擎执行原 Mapper XML。
- 不改接口，不改数据库表结构和数据。
- 行为以 Java 对照实例的实测为准。拿不准的行为先在对照实例上量，再写代码。
- 框架层的缺口（新的切面、新的绑定方式、引擎缺的 SQL 特性）单独报告，不在单元里顺手改 `fastbee/web/` 和 `fastbee/mybatis/`。

一个单元的验收分两步：

1. 执行者自己跑下面三条命令，输出贴进报告。
2. 主线程在一个新的进程里重跑这三条命令，并抽查响应字节。验收以主线程的运行为准，不采信自述。

```bash
uv run python tools/conformance.py compare --layer authed --target http://localhost:8090 --db fastbee_candidate --redis-db 1 --filter <该单元的路径前缀>
uv run python tools/conformance.py compare --layer write --target http://localhost:8090 --db fastbee_candidate --redis-db 1 --filter <该单元的路径前缀>
uv run pytest -q && bash tools/lint.sh
```

单元通过的条件是：该单元的接口在前两条命令里全部 `MATCH`，桩清单 `docs/inventory/stubs.txt` 里不再有这些接口，第三条命令通过。四层只发默认请求，真实数据的路径另写一条旅程脚本在两边各走一遍（范式是 `tools/gen_journey.py`、`tools/sip_journey.py`、`tools/app_journey.py`、`tools/tool_journey.py`）。子代理报告的“与本单元无关的差异”，主线程先在对照实例上复现，再下结论。

比对台只把录制时刻 `at` 附近的时间戳当作易变值，基线放多久都不会过期。每条基线记录带着自己的 `at`。

写层全量要从刚重启的候选实例上跑（先 `bash tools/candidate.sh restart`）。定时任务存在内存里：删除任务的用例把它从内存里拿掉，下一个用例前的数据库恢复不会放回去，所以接着再跑一遍时 `PUT /iot/job/run` 的用例会差一条。Java 对照实例连跑两遍出现的是同一条差异。

## 执行顺序

先建验收工具，再移植接口。风险最大的未知点排在前面。

| 步骤 | 内容 | 为什么排在这里 |
|---|---|---|
| P0.7（已完成） | 写接口比对层：每个写接口至少一个用例，比较响应和调用后的数据库；数据库的 SQL 错误翻译成 Java 的异常类和文本 | 234 个写接口原先没有验收手段。没有它，每个单元都无法证明完成 |
| P0.8（已完成） | 第一个 CRUD 切片：移植 `SysNoticeController` 和它用到的切面（操作日志、分页、数据权限），移植 OWASP 富文本净化器 | 用最小的控制器把 CRUD 需要的框架缺口一次暴露出来。`SysNoticeController` 没有导出接口，Excel 导出顺延到 S2 |
| S2（已完成） | 系统模块的第一组：先给比对台加上按单元格录制 Excel 的能力，移植 `ExcelUtil` 的导出和导入、`SimpleDateFormat`、Hutool `Convert`，再移植 `SysConfigController`、`SysDictTypeController`、`SysDictDataController`、`SysTranslateController` | 前端登录后首先调用系统模块的接口。S2 最简单，32 个导出接口从这里开始有验收 |
| S1 → S3 → S4（已完成） | 系统模块的其余部分。S1 的用户导出带提示框的数据校验，是第一个用到它的导出。S4 带上 `/profile/**` 静态文件：媒体类型表、HTTP 日期头、字节范围、线框规则（HEAD、分块、长度） | S1 引入数据权限和缓存；S4 的静态文件是前端加载头像和图片的路径，也是响应线框第一次被原始字节比对的单元 |
| I1（已完成）→ I2（已完成）→ I3（已完成）→ I6（已完成）→ I4（已完成）→ I5（已完成） | 物联网模块 | I1 的产品、物模型、协议是 I2 设备和 I3 场景的前置。I6 的 HTTP 层在 SIP 决策后先行：它对 SIP 栈的依赖收在一个接缝上 |
| Q1（已完成）→ G1（已完成）→ H1 | 插件模块 | 独立于业务，可以随时插入。H1 未部署，不做 |
| P4 | 运行时，分四个单元 R1 内嵌 MQTT broker、R2 平台发布与上行处理、R3 定时触发与 Python 脚本、R4 SIP 信令（设计见下文） | HTTP 接口全部移植后，剩下的都是不经过 HTTP 的行为；R1 是 R2 和 `/iot/mqtt/clients` 内容的前提 |
| P5（已完成） | Collator（中文按拼音排序）从 JDK 规则表生成数据落地（`fastbee/web/collation.py`，经 `tests/oracle/CollationOracle.java` 核验）；导出接口的 Accept 协商两边实测相同，不算偏差；其余小项保留为已记录偏差：生成模块装载（生成的控制器登记进接口清单并重启后即可服务）、XML 请求体、MyBatis-Plus 语句的异常文本、`.xls` 导入、springfox 的 Swagger 页面与 `/v2|v3/api-docs`（`/swagger-ui/**`、`/webjars/**`、`/swagger-resources` 来自 springfox 的 jar），见 architecture.md 的 Known deviations | 小项全部有结论，或落地或记录在案；Swagger 页面前端不调用 |

HTTP 接口的各单元（S1 到 S4、I1 到 I6、Q1、G1）已完成并提交在分支 `fastapi-port`（master 未动），之后每个运行时单元各提交一次。2026-12-25 起分支推送到 fork `flybear16/FastBee`（origin `beecue/FastBee` 对登录账号无写权限，推送走 `fork` remote）。

## 运行时（P4）的设计

Java 后端在 HTTP 之外还跑着四样东西。源码通读的摘要在 `.run/notes/broker-digest.md`（不属于版本库），下面是与移植有关的事实和决定。

**范围**

- 内嵌 MQTT broker（`fastbee-server` 的 boot-strap、iot-server-core、base-server、mqtt-broker，约 5100 行）：TCP 监听 `server.broker.port`（1884），WebSocket 监听 `server.broker.websocket-port`（8083）的 `/mqtt`；MQTT 3.1.1 编解码；空闲 70 秒断开；连接、订阅、发布、QoS 应答、保留消息、ACL；会话表以设备编号为键。非 MQTT 的 TCP/UDP 服务没有启动。
- 服务端自己的客户端（`fastbee-mqtt-client`，Paho）：clientId 是 `server-<毫秒时间戳>`，连 `tcp://127.0.0.1:<端口>`。内嵌模式下行的处理由 broker 自己做（`MqttPublish.sendToMQ`），只把 `property/post` 落库。
- 平台发布（`MqttMessagePublishImpl`）：状态、属性与功能、NTP、设备信息，主题 `/{productId}/{sn}/...`。
- 定时：Quartz 用内存存储，启动时清空后装载 `iot_device_job` 和 `sys_job`；可调用的目标只有白名单里的 5 个；每次执行写一行 `sys_job_log`。`deviceJob.syncDeviceStatus` 以 broker 的会话表为准纠正设备状态：它会把“库里离线、会话还在”的设备改回在线，但连接异常断开的会话一直留在表里（Java 没有 channelInactive），所以设备异常掉线后没有任何机制把它改成离线。
- 脚本：`RuleProcess.processRuleScript`（LiteFlow 加 Groovy）。按已拍板的决定用 Python 执行：`fastbee/app/ruleEngine/` 移植 `FlowExecutor`、`FlowLogExecutor`、`MsgContext`、`SecureGroovyScriptExecutor` 和 `BusinessScriptInterceptor` 的那一片，LiteFlow 的链只有 `THEN(脚本id)` 一种形状，脚本每次执行时读数据库里的当前行（Java 在事务提交后登记编译结果，效果相同）。沙箱照 Java 的意图默认拒绝：编译期拒绝 `import`、类声明、装饰器、`__` 开头的名字和 `open`、`exec`、`eval`、`getattr` 这类名字，运行时的全局名字只有 `msgContext`、`print`、`json` 和一组数据处理的内建函数。验证、新增、修改脚本的接口用同一个编译器（`ScriptSecurityValidator`）。日志照 `logback.xml` 落盘（`fastbee/logback.py`），`GET /iot/script/log/{id}` 因此能读到脚本执行的记录。
- SIP 信令（`sip-server`，约 9100 行）：`sip.enabled` 默认关闭；UDP 5061；REGISTER 的摘要认证、心跳、目录查询、INVITE 与 BYE。

**决定**

1. broker 与 HTTP 层在同一个进程里。`ISessionStore`、`ClientManager` 这些 bean 被 `/iot/mqtt/clients` 和平台发布直接读写，Java 也是如此。
2. 网络 I/O 在 uvicorn 的事件循环上（`asyncio.start_server` 和 `websockets`），认证、落库、上下线这些业务调用经 `asyncio.to_thread` 进线程池：现有的服务代码和数据库引擎是线程绑定的。一条连接的报文按顺序处理，上一条的业务完成后再读下一条，对应 Netty 事件循环的顺序语义。Java 在设备上线时于 I/O 线程里睡 500 毫秒，复刻版在业务线程里同样睡。
3. 服务端自己的客户端用 `paho-mqtt`（Java 用的也是 Paho），真实地经 TCP 回连自己的 broker，这样会话表里同样有一条 `server-<毫秒>`，订阅、ACL、踢出的行为与 Java 一致。`PubMqttClient` 和 `PubMqttCallBack` 逐行移植。
4. 模块布局照 Java 包：`fastbee/app/mqtt/{server,handler,manager,service,auth,acl,codec,model,utils}`、`fastbee/app/base/...`。I5 留下的接缝（`session_store_impl`、`session_manger`、`client_manager`、`mqtt_message_publish_impl`、`pub_mqtt_client`、`transport`）扩成完整的类。
5. 对照实例和复刻版不能监听同一个端口。复刻版的监听端口可以用环境变量 `FASTBEE_BROKER_LISTEN_PORT`、`FASTBEE_BROKER_WS_LISTEN_PORT`、`FASTBEE_SIP_LISTEN_PORT` 改写；`server.broker.port` 等配置值不变，接口里回答的仍是配置值。这是复刻版多出来的配置面，只有 `tools/candidate.sh` 使用。
6. Java 的缺陷照搬，并记入 architecture.md 的已知行为：连接异常断开时没有回调，设备直到对账任务才改成离线；遗嘱消息存了不发；`$delayed/` 前缀算出来就丢弃；内嵌模式只处理 `property/post`；场景联动 `SceneContext` 没有调用方；QoS 2 不去重；`removeClient` 的 `endsWith` 守卫不生效。

**单元和验收**

| 单元 | 内容 | 验收 |
|---|---|---|
| R1（已完成） | 内嵌 broker：监听、编解码、连接与认证、订阅、发布、QoS 应答、保留消息、ACL、会话与路由表、空闲断开 | `tools/broker_journey.py`：一个独立的 MQTT 客户端分别连两边的 broker，按服务端、Web 端、设备端（简单认证、加密认证、授权码、自动添加设备）连接，订阅、发布、断开；比较应答码、收到的报文、`iot_device` 与 `iot_device_log` 的行、Redis 键（在线列表、失败计数、消息计数）和 `/iot/mqtt/clients` 的回答。两个实例要先重启：异常断开的连接会一直留在会话表里，脚本查到上一轮的会话就拒绝运行 |
| R2（已完成） | 服务端自己的客户端、平台发布、上行处理（属性落库、物模型值缓存、影子） | 同一条旅程的后半部分（69 步）：一个观察者订阅下发和上报的主题，比较服务调用、数据同步和 Webhook 触发的平台下发报文（主题、载荷、QoS、retain），属性上报后的物模型值缓存、设备日志与功能日志、消息计数；`/iot/mqtt/clients` 不带 `isClient` 的列表两边一致，比对台对这两个接口改为严格比对 |
| R3a（已完成） | 定时任务真实触发：调度器到点执行、系统任务与设备任务的执行、每次写 `sys_job_log`；两个设备任务 `syncDeviceStatus` 与 `updateSipDeviceOnlineStatus` | `tools/job_journey.py`：两个刚重启的实例上，种子任务按分钟触发后的日志行；新建每 5 秒触发一次的系统任务和设备任务，比较日志行、设备收到的下发报文、暂停与恢复、立即执行；设备状态对账把被 Webhook 置为离线但会话还在的设备改回在线 |
| R3b（已完成） | 规则脚本：`RuleProcess` 与 Python 脚本引擎（代替 LiteFlow 与 Groovy），`device:msg:{sn}` 产品缓存，验证/新增/修改脚本按 Python 编译，日志照 logback.xml 落盘 | `tools/script_journey.py`：两个刚重启的实例上，对象载荷的上报经规则改写后的报文、物模型值缓存、设备日志与消息计数；不合法的载荷脚本出错后原样放行（两边的日志里都有出错记录）；半途出错的脚本改写了主题、跳过了后续解析；多个脚本按顺序追加；停用的脚本不执行；下发事件（事件 2）的脚本改写服务调用的载荷；`device:msg:{sn}` 两边一致。`POST /iot/runtime/service/invoke` 的比对连 Redis 一起比，基线从刚重启的 oracle 重录 |
| R4（已完成） | SIP 信令：jain-sip（NIST 栈）在 GB28181 里用到的切片——UDP 监听与发送、报文编解码、服务端与客户端事务与重传、对话与 ACK、Via 的 rport/received；REGISTER 的摘要认证与注销、MESSAGE 处理器（Keepalive、Alarm、DeviceInfo、Catalog，薄处理器）、INVITE/BYE/ACK/CANCEL/SUBSCRIBE/OPTIONS/NOTIFY/INFO 的请求处理器、Http 云台经 MESSAGE 下发 DeviceControl；消息体按 Jackson XmlMapper 读入；`syncMediaHookSecurity` 的启动时刻 | `tools/sip_signal_journey.py`：扮演一台 GB28181 设备，向两边的 SIP 端口发 UDP 报文并逐步比对：未知设备用默认配置注册与注销、心跳与目录查询，产品 88 的设备建配置后注册、平台三个请求、DeviceInfo/Catalog 应答与通道行、心跳、报警的 MQTT 事件、各类 MESSAGE 错误码、设备发起的 INVITE/ACK/BYE/CANCEL/SUBSCRIBE/OPTIONS/NOTIFY/INFO、云台接口下发的 DeviceControl、中文通道名的通道树（拼音序）与带行政区划通道时的 500、最后的行与 Redis 键（51 步，0 差异）。两边都要临时开启 `sip.enabled`（`ORACLE_SIP_ENABLED=true`、`CANDIDATE_SIP_ENABLED=true`），`sip.ip` 由启动脚本指到 127.0.0.1 |

## 扇出

单元之间按 Java 包划分，各自写各自的 Python 模块。下面几处是共享文件，按这些规则避免冲突：

| 共享点 | 规则 |
|---|---|
| `fastbee/server.py` 的 bean 装配 | 每个包各自提供装配函数（例如 `fastbee/app/iot/wiring.py`），`server.py` 只调用包级函数。已加入：`framework/wiring.py`、`system/wiring.py` |
| `fastbee/web/`、`fastbee/mybatis/`、`fastbee/db/` | 执行者不改。缺口写进报告，由主线程修并补测试 |
| `tools/`、`tests/oracle/`、`docs/baseline/` | 执行者不改。基线只由主线程重新录制 |
| `docs/inventory/stubs.txt` | 执行者运行 `uv run tools/stubs.py` 更新。它由代码生成，冲突时重新生成即可 |
| `.audit/decisions.tsv` | 主线程在每个单元验收后追加一行 |

每个并行的执行者在自己的 git worktree 里工作，基点是 `fastapi-port` 分支的最新提交。

## 待定决策

已拍板（2026-12-23）：代码生成的模板允许换成 Python 风格，渲染内容不必逐字节一致；规则/场景脚本直接用 Python，P4 按 Python 执行、validate 按 Python 语法校验，不做 Groovy 旁路。种子里的脚本行按"数据库不动"保留原样。

R3b 落地（2026-12-25）：验证、新增、修改脚本都按 Python 编译，拒绝的文本沿用 Java 的前缀和格式。两边的结论只对“只在一种语言里合法”的文本不同（例如顶层的 `return` 在 Groovy 里合法、在 Python 里是语法错误），记为已知偏差；比对台里脚本的用例文本改成两种语言里都合法的写法，这样共用的行为（校验顺序、类型错误、SQL 错误）仍逐字节比对。

已拍板（2026-12-23）：

- 摄像头接入参考国内开源实现（wvp-GB28181-pro + ZLMediaKit）：36 个 HTTP 接口（含 zlmhook）照常移植；SIP 信令栈用 Python 实现（P4/P5），媒体面继续走 ZLMediaKit。
- fastapi/ 允许提交：本地新建分支 fastapi-port 提交（不推送），作为扇出基点。
- H1 HTTP 插件 30 个接口不移植不比对（Java 未部署）。
- Swagger 页面不自移植 springfox：暴露 FastAPI 自带的 OpenAPI 页面（/docs、/openapi.json），接口目录来自移植清单。
- P5 小项由执行方判断：XML 请求体、.xls 导入、导出 Accept 协商保持已记录偏差；Groovy 语法拒绝文本随 Python 脚本决策作废。getPoints 的计数 SQL 已在 G1 验收时关闭（jsqlparser 重印表达式列表的逗号后补空格，带令牌层 0 差异）。

更新（2026-12-25）：导出 Accept 协商实测两边相同（旧记录的 400 不再复现），不算偏差。分支 `fastapi-port` 开始推送，remote 是 fork `flybear16/FastBee`（origin 对登录账号无写权限）。

已拍板（2026-12-26）：总验收新发现的 Druid 控制台 UI（`/druid/**`）不按 Java 原页移植，用等价页面替代（`fastbee/db/druid_console.py`）。

## 审计

每个单元验收后，在 `.audit/decisions.tsv` 追加一行，写明做了什么、为什么、证据文件和结果。验收时的三层比对输出保存在 `.run/conformance-<单元>.txt`。
