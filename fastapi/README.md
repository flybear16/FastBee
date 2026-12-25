# FastBee 后端 · Python/FastAPI 复刻

本目录是 `springboot/` 下 Java 后端的 Python 复刻。HTTP 接口的路径、参数、状态码和响应体，以及 MySQL 表结构，都与 Java 版一致。Java 后端是对照标准，每一条行为结论都在运行中的 Java 实例上核对过。

设计理由见 [docs/architecture.md](docs/architecture.md)，移植计划见 [docs/plan.md](docs/plan.md)。

## 现状

- 427 个接口全部移植并通过比对，没有桩：验证码、登录、`getInfo`、`getRouters`（另有登出），通知公告的 5 个接口，参数配置、字典类型、字典数据、翻译导入导出的 25 个接口，部门 6 个、岗位 7 个、菜单管理 7 个、角色 15 个、用户 14 个、个人中心 4 个接口，监控的 19 个接口，通用的 12 个接口，NTP 接口，物联网的产品 14、物模型 14、物模型模板 12、协议 6、分类 5、授权 4、客户端 4 个接口，设备的 20 个、设备用户 8、分组 8、设备日志 3、定时任务 8、运行时 4、用户社交 3、MQTT 客户端管理 2 个接口，新闻 8、新闻分类 7、事件日志 6、功能日志 6、脚本 8、场景联动 7、数据中心 2、仪表盘 2 个接口，定时任务 8、调度日志 5 个接口，代码生成的 13 个接口，视频 49 个接口（监控设备与通道、SIP 配置、流媒体服务器、播放器、云台、ZLMediaKit 回调），应用端 32 个接口（语言、偏好、三方平台、三方登录、微信），工具 12 个接口（注册、用户选择列表、MQTT 认证与事件回调、上传下载、SDK 生成、话题与指令编解码）。MQTT 客户端列表（`/iot/mqtt/clients`、`/iot/mqtt/client/out`）读的是内嵌 broker 的会话表，broker 已随应用启动（见“运行时”）。Quartz 的 cron 表达式解析与调度器键值（`fastbee/quartz.py`）经 CronOracle 对 quartz-2.3.2 的 jar 逐条核验。`/profile/**` 下的静态文件（头像、图片、上传的文件）按 Spring MVC 的 `ResourceHttpRequestHandler` 回答：媒体类型来自 Spring Boot 自己的映射表，条件请求和字节范围与 Java 版一致（`fastbee/web/resources.py`）。通知公告的新增和修改走移植过来的 OWASP 富文本净化器。Excel 的导出和导入（`ExcelUtil`）已经移植，36 个导出接口共用它，导出文件按单元格与 Java 的比较。
- 代码生成（`/tool/gen/**`）按 Java 模块逐行移植。预览、下载和写出的后端代码是 Python，模板键名沿用 Java 的（`vm/java/domain.java.vm` 等）：前端用键名推导预览页的标签和高亮语言，所以页面不改。模板引擎是 Velocity 2.3 的子集（`fastbee/app/generator/util/velocity.py`），与后端自带的 velocity jar 对照过（`tests/test_velocity.py`）；vue、js、sql、xml 四类模板是 Java 模块的原文件，渲染结果与 Java 逐字节一致（`tests/test_gen_templates.py`，夹具由 `tools/gen_fixtures.py` 从对照实例采集）。
- 视频（`/sip/**`、`/zlmhook/**`）的 HTTP 层按 Java 模块逐行移植：对 ZLMediaKit 的 HTTP 调用用标准库实现，连不上时的回答与 Java 相同；SIP 信令（UDP 监听与收发、注册与摘要认证、MESSAGE 的各类处理器）随运行时一并移植，见“运行时”；`@RateLimiter` 的限流切面在这里第一次用上。真实数据的路径（通道树、播放、云台、带令牌的回调）由 `tools/sip_journey.py` 在两边各走一遍来比。
- 应用端（`/app/language/**`、`/app/preferences/**`、`/iot/platform/**`、`/auth/**`、`/wechat/**`）按 Java 模块逐行移植。三方登录用的 JustAuth 和微信 SDK 里，这个部署走得到的部分移植在 `fastbee/app/iot/service/impl/just_auth.py` 和 `fastbee/app/iot/wechat/`；两个服务的 MyBatis-Plus `BaseMapper` 调用在 `fastbee/app/system/service/impl/mybatis_plus_base_mapper.py`。真实数据的路径（三方平台增删改查与跳转、绑定登录与注册、微信登录与绑定）由 `tools/app_journey.py` 在两边各走一遍来比。
- 工具接口（`/iot/tool/**`）按 Java 模块逐行移植：设备认证（简单认证、加密认证、授权码绑定、自动添加设备、失败限流）和事件回调（设备上下线）在默认配置下走不到——Java 先校验回调令牌，而令牌默认为空。对照实例和复刻版都从 `tools/harness_tokens.env` 加载一组仅供本地比对使用的令牌，`tools/tool_journey.py` 带上令牌在两边各走一遍真实路径，比较认证结果、自动添加的设备行、设备状态变化和 Redis 里的失败计数。不带令牌的请求两边仍答 401 / deny。
- 比对台有四层。写接口层对每个写接口恢复数据库、登录、发请求，再比较响应和数据库前后变化的行。定时任务存在内存里（Java 与复刻版都是），删除任务后恢复数据库不会把它放回内存，所以写层全量要从刚重启的实例上跑：先 `bash tools/candidate.sh restart`，再比对。
- `/monitor/server` 的 CPU、内存、主机和磁盘读数与 Java 后端读的是同一批文件（`fastbee/oshi/`，按后端自带的 OSHI 6.6.5 移植，与它自带的 jar 在同一台机器上对照）。JVM 那一段报告的是 Python 进程自己：`total` 是常驻内存，`free` 是其中的文件页，`max` 是 cgroup 的内存上限（没有就取物理内存），`version` 和 `home` 是解释器的。`/monitor/server` 和 `/monitor/cache` 的数值每次都变，比对台只比形状。
- 桩清单 `docs/inventory/stubs.txt` 现在是空的（清单里的 30 个 `fastbee-http` 接口不在 Java 运行包里，不移植）。运行 `uv run tools/stubs.py --check` 可以确认清单是最新的。

## 运行时

HTTP 层之外，Java 后端还内嵌了一个 MQTT broker、一个连到它的客户端、定时任务的执行和 SIP 信令。移植计划把它们排在接口之后，分四个单元：

- **内嵌 MQTT broker（已完成）**：`fastbee/app/mqtt/` 是 `fastbee-server` 的 mqtt-broker、base-server 和 boot-strap 逐行移植，随应用启动，监听 `server.broker.port`（TCP）和 `server.broker.websocket-port`（WebSocket 的 `/mqtt`）。netty 的 MQTT 3.1.1 编解码在 `fastbee/app/mqtt/codec/`（`tests/test_mqtt_codec.py`）。连接认证分服务端、Web 端、设备端三类，设备端走 `ToolService.clientAuth`；订阅与发布按 Java 的 ACL；设备连接和主动断开会改状态、写在线列表和设备日志。Java 的缺陷照搬：连接异常断开时没有任何处理（会话一直留在表里，设备也一直是“在线”，直到它重连、被踢出或实例重启——每分钟的状态对账任务以会话表为准，所以不会把它改成离线）、遗嘱消息存了不发、QoS 2 不去重。`tools/broker_journey.py` 用一个独立的 MQTT 客户端分别连两边的 broker 逐步比对。
- **平台端自己的客户端、下发与上行处理（已完成）**：`fastbee/app/mqttclient/` 是 `fastbee-mqtt-client` 的逐行移植，用 paho-mqtt 真实地经 TCP 回连自己的 broker（clientId `server-<毫秒>`），所以会话表里同样有一条平台自己的会话，`/iot/mqtt/clients` 不带过滤的列表与 Java 一致。平台发布（`MqttMessagePublishImpl`）把状态、设备信息、对时、属性和功能下发到 `/{productId}/{sn}/...`；设备上报经 `DeviceReportMessageServiceImpl` 和 `DataHandlerImpl` 处理：属性值写进 Redis 的物模型值缓存（`TSLV:{productId}_{编号}`），按物模型配置写设备日志和功能日志，并经 `/ws/service` 推给前台。Java 的半成品照搬：内嵌模式只落库 `property/post`，事件、设备信息、对时、应答这几类上报只转发给订阅者。规则脚本（`RuleProcess`）见下一条。
- **定时任务真实触发（已完成）**：`fastbee/quartz.py` 里的调度器现在会到点执行。一个调度线程等到下一个触发时刻，把每次触发交给 10 个工作线程之一（Quartz 的默认配置：内存存储、10 个线程、错过 60 秒以上算误触发）；系统任务按白名单调用目标方法，设备任务把动作（属性、功能）经平台客户端下发；每次执行写一行 `sys_job_log`。种子里每分钟的 `syncDeviceStatus` 和每两分钟的 `updateSipDeviceOnlineStatus` 也照 Java 执行：前者以 broker 的会话表为准纠正设备状态并下发状态，后者把超时没上线监控设备置为离线。`tools/job_journey.py` 在两个刚重启的实例上验证这些（种子任务的日志行、新建的 5 秒任务、暂停、恢复、立即执行、设备收到的下发报文、状态对账）。
- **规则脚本（已完成）**：`fastbee/app/ruleEngine/` 是 `fastbee-ruleEngine` 插件的移植。`RuleProcess.processRuleScript` 按产品的数据流脚本（`iot_script` 里事件匹配、已启用、按 `script_order` 排序的行）依次处理上报和下发，一个脚本出错只记日志、后面的照常执行，上下文留给后面的步骤；设备的产品缓存在 `device:msg:{sn}`。按已定的决定，脚本是 Python（代替 LiteFlow + Groovy）：脚本里能用的名字是 `msgContext`（主题、载荷）、`print`（写进 `rule/script.log`）和 `json`；沙箱默认拒绝——编译期就拒绝 `import`、类声明、装饰器、`__` 开头的名字和 `open`、`exec`、`eval`、`getattr` 这类名字，运行时只给数据类型和数据处理函数。验证、新增、修改脚本的接口用同一个编译器：语法错误照 Java 的格式回答“脚本校验失败: …”；只在一门语言里合法的文本（例如顶层的 `return`）两边的结论必然不同，这是已知偏差。日志照 `logback.xml` 落盘（`fastbee/logback.py`：`D:/logs` 下的 sys-debug、sys-info、sys-error、sys-user 和 `rule/script.log`，按天滚动），所以“查看脚本日志”的接口 `GET /iot/script/log/{id}` 读到的是这个脚本每次执行的记录。`tools/script_journey.py` 在两个刚重启的实例上验证（18 步）：对象载荷被改写后的报文、物模型值和设备日志，不合法的载荷原样放行，半途出错的脚本，多个脚本依次追加，脚本的启停，下发事件的脚本，`device:msg` 缓存。
- **SIP 信令（已完成）**：`fastbee/app/sip/` 的 `server/jain_sip.py` 与 `server/stack.py` 是 jain-sip 1.3.0（NIST 栈）在 GB28181 信令里用到的那一片的 Python 实现：报文编解码、UDP 监听、服务端与客户端事务（含重传计时）、对话与 ACK、Via 的 rport 与 received、`100 Trying`、对话外的 `BYE`/`CANCEL`/`NOTIFY` 得到的 481；`handler/` 下按 Java 包路径逐类移植 `RegisterReqHandler`（401 挑战、403 wrong password、200 与 Date/Contact/Expires、注销、摘要校验、`sip_device` 与 IoT 设备的登记、`onRegister` 的三个请求）、`MessageRequestProcessor`（404/400/415 与分发）和 `Notify`/`Response` 各 CmdType 的处理器（Keepalive、Alarm、DeviceInfo、Catalog 及空处理器），消息体按 Jackson XmlMapper 的规则读成对象，设备地址与回调地址的 MQTT 发布沿用平台的 `PubMqttClient`。`sip.enabled` 默认关闭（两边基线都在关闭状态下录制）；开启时启动还会按 `MediaServerServiceImpl.syncMediaHookSecurity`（`ApplicationReadyEvent`）为各节点写入 hook 令牌。Java 的两处缺陷照搬：CHANNEL 列表查询在 OGNL 里引用 `parent_id` 导致通道树接口 500（ParamMap 的 BindingException），以及收到设备的 INVITE 后 200 因缺 Contact 头而失败。`tools/sip_signal_journey.py` 扮演一台 GB28181 设备向两边发 UDP 报文并逐步比对（51 步，0 差异）；单元测试在 `tests/test_sip_stack.py`。

对照实例和复刻版不能监听同一个端口，所以 `tools/candidate.sh` 用环境变量 `FASTBEE_BROKER_LISTEN_PORT`（1886）、`FASTBEE_BROKER_WS_LISTEN_PORT`（8086）和 `FASTBEE_SIP_LISTEN_PORT`（5062）改写复刻版的监听端口；配置值不变，接口里回答的仍是配置值。`CANDIDATE_SIP_ENABLED=true bash tools/candidate.sh restart` 与 `ORACLE_SIP_ENABLED=true tools/oracle.sh start` 会在开启 SIP 信令并把 `sip.ip` 指到 127.0.0.1 的情况下启动，只有 SIP 旅程使用。

其余已知偏差列在 [docs/architecture.md](architecture.md) 的“已知偏差”一节。

## 准备环境

你需要以下环境：

1. `uv` 和 Python 3.12 或更高版本。运行 `uv sync` 安装依赖。
2. JDK 8，安装在本机的 `/home/east/jdks/jdk8u504-b01`。对照测试用它编译和运行 `tests/oracle/` 下的 Java 程序。
3. MySQL 容器 `fastbee-mysql`，端口 3308，root 密码 `fastbee`。
4. Redis 容器 `fastbee-redis`，端口 6380。比对台使用它的 0 号库和 1 号库。
5. 数据库快照 `snapshots/seed.sql.gz`。该文件不进版本库。当它不存在时，从装好数据并重置过 admin 密码的开发库制作一次：

```bash
uv run tools/dbkit.py clone --source fastbee --target fastbee_seed
uv run tools/dbkit.py snapshot --source fastbee_seed --out snapshots/seed.sql.gz
```

## 启动复刻版

复刻版在 8090 端口运行，使用 `fastbee_candidate` 数据库和比对 Redis 的 1 号库：

```bash
uv run tools/dbkit.py restore --target fastbee_candidate --from snapshots/seed.sql.gz
bash tools/candidate.sh start
bash tools/candidate.sh wait
```

`tools/candidate.sh status` 查看状态，`stop` 停止，`restart` 重启。日志在 `.run/candidate.log`。启动命令接受与 Java 版相同的 Spring 配置参数，例如 `--server.port`。

## 与 Java 后端比对

先启动 Java 对照实例。它在 8091 端口运行，使用 `fastbee_oracle` 数据库：

```bash
bash tools/oracle.sh start
bash tools/oracle.sh wait
```

然后选一层比对。每次比对都会把目标数据库恢复到快照，并清空目标在比对 Redis 里使用的库：

```bash
uv run python tools/conformance.py compare --layer authed --target http://localhost:8090 --db fastbee_candidate --redis-db 1
```

`--layer` 有四个取值：

- `anonymous`：不带令牌请求每一条路由，检查路由是否存在和安全边界。
- `authed`：带管理员令牌请求每一个 GET 接口，检查读取结果和 JSON 形状。
- `edge`：手工挑选的 HTTP 层行为，包括尾斜杠、未知路径、错误的方法、HEAD、OPTIONS、CORS、错误的分页参数和缺失的请求体，以及浏览器对 `/profile/**` 静态文件会发的请求（各种方法、条件头、字节范围、多段范围）。
- `write`：每个写接口至少一个用例，比较响应、响应头，以及请求前后数据库里变化的行和 Redis 键。用例在 `tools/write_cases.json`，键是 `"方法 探测路径"`。用例的字段：`body`（JSON 请求体）、`raw` 加 `content_type`（原始字节）、`form`（表单字段）、`files`（`{"部分名": "项目内的文件路径"}`，与 `form` 一起按 multipart 发送）、`query`、`path`（替换探测路径）、`headers`、`anonymous`（不带令牌）、`name`。一个接口写了自己的用例后，默认的空请求体用例不再发送。这一层每个用例都恢复一次数据库，跑完需要几分钟。
- Excel 导出的响应不比较字节，按单元格比较：工作表、列宽、行高，以及每个单元格的类型、值和样式。

首行给出结论，例如 `MATCH=33, STUB=157`。桩接口上的差异计为 `STUB`，它是还没移植的接口，不是回归；`DIFF` 只统计已移植接口上的差异。

四层走不到的路径另有旅程：`uv run python tools/gen_journey.py` 在两边各把代码生成从头走一遍（导入、编辑、同步、预览、下载、生成到路径、删除），比较每一步的响应、zip 里的文件和 `gen_table` 的行；`uv run python tools/sip_journey.py` 对视频模块做同样的事（真实设备与通道的列表、通道树、播放、云台、带令牌与不带令牌的回调、导出）；`tools/app_journey.py` 走应用端的三方平台、三方登录、微信和语言偏好；`tools/tool_journey.py` 带上 broker 令牌走注册、用户列表、设备认证、事件回调、上传下载和 SDK 生成；`tools/broker_journey.py` 用独立的 MQTT 客户端连接两边的 broker（接入、订阅、发布、断开、踢出；平台下发时订阅端收到的报文；属性上报后缓存与日志的行）。写层的默认用例不带 query，读层只请求 id 为 1 的记录，所以“导入→预览”这类链路只有旅程能验。旅程都会恢复两个数据库，不要和比对同时跑。broker 旅程还有两个前提：两个实例要刚重启过（异常断开的连接按 Java 的行为不会被清理，会一直留在会话表里，脚本会先检查并拒绝运行）；脚本会先把两边种子里每分钟触发一次的设备状态同步任务暂停（它的触发属于下一个单元），否则 oracle 的计数和状态会在跑到一半时变。

加 `--verbose` 列出比对通过的请求，加 `--filter` 只比对键里含有该子串的请求。Java 代码有改动时，先在对照实例上重新录制基线：

```bash
uv run python tools/conformance.py record --layer authed --target http://localhost:8091 --db fastbee_oracle --redis-db 0
```

每条基线记录带着录制时刻（`at`）。比对时，基线里的时间戳按录制时刻判断是否属于“运行期生成”，所以基线放多久都不会因为时间流逝而报差异。

录制期间不要让别的东西访问对照实例。`tests/test_dispatch.py` 和 `tests/test_firewall.py` 会向它发请求，它们留下的登录日志行会混进正在录制的用例。只重录一组接口时加 `--filter`，例如 `--filter /system/config`，其余基线保持不变。

## Excel 夹具

`tests/fixtures/excel/` 下的三个 `*_oracle.xlsx` 是 Java 对照实例对种子数据的三个导出：字典类型、字典数据、参数配置。`tests/test_excel_util.py` 用同样的数据导出，逐单元格与它们比较。Java 的导出代码、`@Excel` 注解或种子数据改动后，重新取一次：

```bash
uv run python tools/excel_fixtures.py
```

它先把对照数据库恢复到快照，再以管理员身份调用三个导出接口。`translate_import.xlsx` 是用 openpyxl 做的三行翻译表（标签改过的字典类型），是翻译导入用例和测试上传的文件，不由这个脚本生成。

用户导入和头像上传的用例上传的文件由下面的脚本生成，都是确定性的字节，可以随时重做：

```bash
uv run python tools/upload_fixtures.py
```

它写 `tests/fixtures/upload/` 下的四份文件（1×1 的 PNG 与 GIF、一个文本文件、一个没有扩展名的 PNG）和 `tests/fixtures/excel/` 下的 `user_import.xlsx`（两行新用户、一行已存在的 admin）与 `user_import_empty.xlsx`（只有表头）。它还在对照实例、复刻版和开发版三个环境的 `profile` 目录下写边界层要请求的静态文件（文本、脚本、JSON、空文件、中文名的文件和一张图片），修改时间固定在 2023-11-14，所以 `Last-Modified` 与条件请求的答案不随日期变。

## 测试和检查

```bash
uv run pytest -q
bash tools/lint.sh
```

`tools/lint.sh` 先检查源码里每一个 `fastbee.*`、`tools.*` 的导入都能按写的拼写找到模块（Java 包名是驼峰的，Linux 上模块名区分大小写，写错的导入只在走到那条路径时才报错），再跑 ruff。

部分测试除了 JDK 8 还需要 Java 端的构建产物：各模块的 `target/classes`、从 `fastbee-admin.jar` 解压到 `.run/bootjar/` 的依赖 jar、`~/.m2` 里的 jar，以及运行中的对照实例和比对 Redis。缺少任何一项时，对应的测试会跳过。

## Java 代码有改动时

按下面的顺序重新生成。`gen_signatures.py`、`sync_resources.py`、`stubs.py` 和 `gen_owasp_data.py` 支持 `--check`，用于确认生成结果是最新的：

```bash
uv run python tools/java_inventory.py --root ../springboot --out docs/inventory
uv run python tools/gen_signatures.py
uv run tools/sync_resources.py
uv run python tools/gen_domain.py
uv run tools/stubs.py
uv run python tools/gen_owasp_data.py
uv run python tools/gen_mime_types.py
```

七条命令依次更新接口清单、缺失请求体时的错误文本、mapper XML 与消息包与 YAML（含代码生成器的 `generator.yml` 和 vue/js/sql/xml 模板）、实体类、桩清单、富文本净化器的数据表、静态文件的媒体类型表。最后一条编译并运行 `tests/oracle/RichTextOracle.java`，从 `springboot/fastbee-admin/target/fastbee-admin.jar` 捆绑的 OWASP jar 里读出实体表、CSS 属性表和 HTML 元素表，写进 `fastbee/owasp/owasp_data.json`。换了 OWASP jar 的版本后要重跑它。最后一条编译并运行 `tests/oracle/MimeMappingsDump.java`，把 Spring Boot 的 `MimeMappings.DEFAULT` 写进 `fastbee/resources/mime/boot.properties`，并从 spring-web 的 jar 里复制 `mime.types`；换了这两个 jar 的版本后要重跑它。
