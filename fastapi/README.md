# FastBee 后端 · Python/FastAPI 复刻

本目录是 `springboot/` 下 Java 后端的 Python 复刻。HTTP 接口的路径、参数、状态码和响应体，以及 MySQL 表结构，都与 Java 版一致。Java 后端是对照标准，每一条行为结论都在运行中的 Java 实例上核对过。

设计理由见 [docs/architecture.md](docs/architecture.md)，移植计划见 [docs/plan.md](docs/plan.md)。

## 现状

- 427 个接口中，382 个已移植并通过比对：验证码、登录、`getInfo`、`getRouters`（另有登出），通知公告的 5 个接口，参数配置、字典类型、字典数据、翻译导入导出的 25 个接口，部门 6 个、岗位 7 个、菜单管理 7 个、角色 15 个、用户 14 个、个人中心 4 个接口，监控的 19 个接口，通用的 12 个接口，NTP 接口，物联网的产品 14、物模型 14、物模型模板 12、协议 6、分类 5、授权 4、客户端 4 个接口，设备的 20 个、设备用户 8、分组 8、设备日志 3、定时任务 8、运行时 4、用户社交 3 个接口（MQTT 客户端管理的 2 个留待运行时），新闻 8、新闻分类 7、事件日志 6、功能日志 6、脚本 8、场景联动 7、数据中心 2、仪表盘 2 个接口，定时任务 8、调度日志 5 个接口，代码生成的 13 个接口，视频 49 个接口（监控设备与通道、SIP 配置、流媒体服务器、播放器、云台、ZLMediaKit 回调）。Quartz 的 cron 表达式解析与调度器键值（`fastbee/quartz.py`）经 CronOracle 对 quartz-2.3.2 的 jar 逐条核验。`/profile/**` 下的静态文件（头像、图片、上传的文件）按 Spring MVC 的 `ResourceHttpRequestHandler` 回答：媒体类型来自 Spring Boot 自己的映射表，条件请求和字节范围与 Java 版一致（`fastbee/web/resources.py`）。通知公告的新增和修改走移植过来的 OWASP 富文本净化器。Excel 的导出和导入（`ExcelUtil`）已经移植，34 个导出接口共用它，导出文件按单元格与 Java 的比较。
- 代码生成（`/tool/gen/**`）按 Java 模块逐行移植。预览、下载和写出的后端代码是 Python，模板键名沿用 Java 的（`vm/java/domain.java.vm` 等）：前端用键名推导预览页的标签和高亮语言，所以页面不改。模板引擎是 Velocity 2.3 的子集（`fastbee/app/generator/util/velocity.py`），与后端自带的 velocity jar 对照过（`tests/test_velocity.py`）；vue、js、sql、xml 四类模板是 Java 模块的原文件，渲染结果与 Java 逐字节一致（`tests/test_gen_templates.py`，夹具由 `tools/gen_fixtures.py` 从对照实例采集）。
- 视频（`/sip/**`、`/zlmhook/**`）的 HTTP 层按 Java 模块逐行移植：对 ZLMediaKit 的 HTTP 调用用标准库实现，连不上时的回答与 Java 相同；对 SIP 协议栈的依赖收在 `fastbee/app/sip/server/transport.py` 一个接缝上，SIP 信令本身（UDP 监听与发送）留到运行时；`@RateLimiter` 的限流切面在这里第一次用上。真实数据的路径（通道树、播放、云台、带令牌的回调）由 `tools/sip_journey.py` 在两边各走一遍来比。
- 其余 45 个接口由桩回答，清单在 `docs/inventory/stubs.txt`。运行 `uv run tools/stubs.py --check` 可以确认清单是最新的。其中 30 个属于 `fastbee-http` 模块，该模块不在 Java 运行包里，不移植。
- 比对台有四层。写接口层对每个写接口恢复数据库、登录、发请求，再比较响应和数据库前后变化的行。
- `/monitor/server` 的 CPU、内存、主机和磁盘读数与 Java 后端读的是同一批文件（`fastbee/oshi/`，按后端自带的 OSHI 6.6.5 移植，与它自带的 jar 在同一台机器上对照）。JVM 那一段报告的是 Python 进程自己：`total` 是常驻内存，`free` 是其中的文件页，`max` 是 cgroup 的内存上限（没有就取物理内存），`version` 和 `home` 是解释器的。`/monitor/server` 和 `/monitor/cache` 的数值每次都变，比对台只比形状。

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

四层走不到的路径另有一条旅程：`uv run python tools/gen_journey.py` 在两边各把代码生成从头走一遍（导入、编辑、同步、预览、下载、生成到路径、删除），比较每一步的响应、zip 里的文件和 `gen_table` 的行；`uv run python tools/sip_journey.py` 对视频模块做同样的事（真实设备与通道的列表、通道树、播放、云台、带令牌与不带令牌的回调、导出）。写层的默认用例不带 query，读层只请求 id 为 1 的记录，所以“导入→预览”这条链只有它能验。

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
