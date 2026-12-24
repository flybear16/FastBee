# 移植计划

本文列出把 Java 后端移植到 Python 的工作单元、执行顺序和每个单元的验收方式。设计理由见 [architecture.md](architecture.md)。

## 目标和完成标准

目标是 `springboot/` 的 Python 复刻。HTTP 接口的路径、参数、状态码和响应体不变，MySQL 表结构和数据不变，`vue/` 前端不改代码即可使用。

下面的每一条都可以用一条命令检验。全部成立时移植完成。

| # | 完成标准 | 检验命令 |
|---|---|---|
| 1 | 397 个已部署接口的路由存在，安全边界相同 | `uv run python tools/conformance.py compare --layer anonymous --target http://localhost:8090 --db fastbee_candidate --redis-db 1`，输出 `DIFF=0` |
| 2 | 193 个 GET 接口的响应与 Java 逐字节一致，含键顺序 | 同上，`--layer authed` |
| 3 | HTTP 层行为一致：尾斜杠、未知路径、错误方法、HEAD、OPTIONS、CORS、错误输入 | 同上，`--layer edge` |
| 4 | 204 个写接口的响应一致，调用后的数据库逐行一致 | 同上，`--layer write` |
| 5 | 设备通过 MQTT 接入、上报、下发，两边留下的数据库行和下发的报文一致 | `uv run python tools/device_journey.py`（尚未建成，见 P4） |
| 6 | 种子里的定时任务按计划触发，`sys_job_log` 两边一致 | `uv run python tools/job_journey.py`（尚未建成，见 P4） |
| 7 | 前端指向复刻版后，登录、首页、设备、产品、场景页面可用 | 浏览器脚本走一遍，无失败的请求 |
| 8 | 测试和静态检查通过 | `uv run pytest -q` 和 `bash tools/lint.sh` |

清单里有 427 个接口，其中 30 个属于 `fastbee-plugs/fastbee-http`。运行包的 `BOOT-INF/lib` 里没有这个模块的 jar，对照实例上这些路由不存在。它们保留在清单里，不计入上面的数字。

## 现状

框架层已完成：请求管线、Jackson 读写、MyBatis 引擎、JDBC 取值、fastjson2（读入标量字段与无类型树都经 jar 核验）、富文本净化器、四层比对台（匿名、带令牌的 GET、HTTP 边界行为、写接口）。427 个接口都已注册，其中 382 个已移植（P0.6 登录链路 4 个，P0.8 通知公告 5 个，S2 字典、参数、翻译 25 个，S1 部门 6 个、岗位 7 个、菜单管理 7 个、角色 15 个、用户 14 个、个人中心 4 个，S3 登录日志 5 个、操作日志 4 个、在线用户 2 个、缓存 7 个、服务器 1 个，S4 通用上传下载 4 个、注册 1 个、接口文档页 1 个、测试接口 6 个，I1 产品 14、物模型 14、物模型模板 12、协议 6、分类 5、授权 4、客户端 4，I2 设备 20、设备用户 8、分组 8、设备日志 3、定时任务 8、运行时 4、用户社交 3（MQTT 客户端管理 2 个留待 P4），I3 新闻 8、新闻分类 7、事件日志 6、功能日志 6、脚本 8、场景联动 7、数据中心 2、仪表盘 2，Q1 定时任务 8、调度日志 5，G1 代码生成 13，I6 视频 49（36 个 `/sip` 接口与 13 个 ZLM 回调；SIP 信令与 UDP 监听留到 P4）（I5 的 NTP 1 个；登出属于安全链路，不在清单里），30 个未部署，其余 45 个由桩回答。Quartz 的 CronExpression 与调度器键值（`fastbee/quartz.py`）经 CronOracle 对 jar 核验；SimpleDateFormat.parse 经 DateFormatOracle 核验。`/profile/**` 的静态文件由 `fastbee/web/resources.py` 按 Spring MVC 的 `ResourceHttpRequestHandler` 回答（媒体类型、条件请求、字节范围）。Excel 的导出和导入（`ExcelUtil`）已经移植，34 个导出接口共用它。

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
| I2 | 设备、设备用户、分组、设备日志、设备任务、运行时、用户社交（已完成；MQTT 客户端管理 2 个留待 P4） | 56 | 23 | 077–208 | `DeviceController`、`DeviceUserController`、`DeviceLogController`、`DeviceJobController`、`GroupController`、`DeviceRuntimeController`、`NettyManagerController`、`UserSocialController` |
| I3 | 新闻、新闻分类、事件日志、功能日志、脚本、场景联动、统计（已完成） | 46 | 27 | 027–205 | `NewsController`、`NewsCategoryController`、`EventLogController`、`FunctionLogController`、`ScriptController`、`SceneController`、`DataCenterController`、`DashBoardController` |
| I4 | 应用端：语言、偏好、三方登录、三方平台、微信 | 32 | 18 | 006–414 | `AppLanguageController`、`AppPreferencesController`、`SocialLoginController`、`SocialPlatformController`、`WeChatController` |
| I5 | 工具：解码、NTP、MQTT 认证与回调 | 12 | 6 | 218–229 | `ToolController` |
| I6 | 视频：SIP 设备与通道、SIP 配置、流媒体、播放器、云台、ZLM 回调（已完成 HTTP 层；SIP 信令留到 P4） | 49 | 34 | 266–427 | `SipDeviceController`、`SipDeviceChannelController`、`SipConfigController`、`MediaServerController`、`PlayerController`、`PtzController`、`ZmlHookController` |
| G1 | 代码生成（已完成） | 13 | 3 | 391–403 | `GenController` |
| H1 | HTTP 插件：Forest 示例、异步、上传、下载、拦截器 | 30 | 12 | 002–407 | `ForestExampleController`、`TestAsyncController`、`TestUploadController`、`TestDownloadController`、`InterceptorController` |
| Q1 | 定时任务与任务日志（已完成） | 13 | 9 | 238–250 | `SysJobController`、`SysJobLogController` |

合计 427 个接口，其中 193 个 GET、234 个写接口。单元表由 `docs/inventory/endpoints.json` 生成。改动清单后，按控制器重新计数。H1 的 30 个接口未部署，不移植也不比对。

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

单元通过的条件是：该单元的接口在前两条命令里全部 `MATCH`，桩清单 `docs/inventory/stubs.txt` 里不再有这些接口，第三条命令通过。

比对台只把录制时刻 `at` 附近的时间戳当作易变值，基线放多久都不会过期。每条基线记录带着自己的 `at`。

## 执行顺序

先建验收工具，再移植接口。风险最大的未知点排在前面。

| 步骤 | 内容 | 为什么排在这里 |
|---|---|---|
| P0.7（已完成） | 写接口比对层：每个写接口至少一个用例，比较响应和调用后的数据库；数据库的 SQL 错误翻译成 Java 的异常类和文本 | 234 个写接口原先没有验收手段。没有它，每个单元都无法证明完成 |
| P0.8（已完成） | 第一个 CRUD 切片：移植 `SysNoticeController` 和它用到的切面（操作日志、分页、数据权限），移植 OWASP 富文本净化器 | 用最小的控制器把 CRUD 需要的框架缺口一次暴露出来。`SysNoticeController` 没有导出接口，Excel 导出顺延到 S2 |
| S2（已完成） | 系统模块的第一组：先给比对台加上按单元格录制 Excel 的能力，移植 `ExcelUtil` 的导出和导入、`SimpleDateFormat`、Hutool `Convert`，再移植 `SysConfigController`、`SysDictTypeController`、`SysDictDataController`、`SysTranslateController` | 前端登录后首先调用系统模块的接口。S2 最简单，32 个导出接口从这里开始有验收 |
| S1 → S3 → S4（已完成） | 系统模块的其余部分。S1 的用户导出带提示框的数据校验，是第一个用到它的导出。S4 带上 `/profile/**` 静态文件：媒体类型表、HTTP 日期头、字节范围、线框规则（HEAD、分块、长度） | S1 引入数据权限和缓存；S4 的静态文件是前端加载头像和图片的路径，也是响应线框第一次被原始字节比对的单元 |
| I1（已完成）→ I2（已完成）→ I3（已完成）→ I6（已完成）→ I5 → I4 | 物联网模块 | I1 的产品、物模型、协议是 I2 设备和 I3 场景的前置。I6 的 HTTP 层在 SIP 决策后先行：它对 SIP 栈的依赖收在一个接缝上 |
| Q1（已完成）→ G1（已完成）→ H1 | 插件模块 | 独立于业务，可以随时插入。H1 未部署，不做 |
| P4 | 运行时：MQTT 接入、定时任务执行、SIP 信令（UDP 监听与发送，接缝在 `fastbee/app/sip/server/transport.py`） | 依赖 I1、I2、Q1 的接口都已移植 |
| P5 | 未决项：生成的模块装载进运行中的复刻版（注册表由接口清单驱动，生成的控制器要登记并重启）、Groovy 脚本执行、XML 请求体、MyBatis-Plus 语句的异常文本、`.xls` 导入、导出接口的 Accept 协商、springfox 的 Swagger 页面与 `/v2|v3/api-docs`（有会话时是 522 KB 与 473 KB 的 OpenAPI 文档，`/swagger-ui/**`、`/webjars/**`、`/swagger-resources` 来自 springfox 的 jar） | 都有记录在案的偏差，不挡接口移植；Swagger 页面前端不调用 |

S1 到 S4 已完成。扇出需要的提交基点已经有了：分支 `fastapi-port`（82e074cd，不推送，master 未动）。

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

已拍板（2026-12-23）：

- 摄像头接入参考国内开源实现（wvp-GB28181-pro + ZLMediaKit）：36 个 HTTP 接口（含 zlmhook）照常移植；SIP 信令栈用 Python 实现（P4/P5），媒体面继续走 ZLMediaKit。
- fastapi/ 允许提交：本地新建分支 fastapi-port 提交（不推送），作为扇出基点。
- H1 HTTP 插件 30 个接口不移植不比对（Java 未部署）。
- Swagger 页面不自移植 springfox：暴露 FastAPI 自带的 OpenAPI 页面（/docs、/openapi.json），接口目录来自移植清单。
- P5 小项由执行方判断：XML 请求体、.xls 导入、导出 Accept 协商保持已记录偏差；Groovy 语法拒绝文本随 Python 脚本决策作废。getPoints 的计数 SQL 已在 G1 验收时关闭（jsqlparser 重印表达式列表的逗号后补空格，带令牌层 0 差异）。

## 审计

每个单元验收后，在 `.audit/decisions.tsv` 追加一行，写明做了什么、为什么、证据文件和结果。验收时的三层比对输出保存在 `.run/conformance-<单元>.txt`。
