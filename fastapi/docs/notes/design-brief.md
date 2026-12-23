# Design brief: FastBee backend to a 1:1 Python/FastAPI replica

Shared grounding for the architecture candidates. Everything here was measured against the checkout at `/home/east/ws2026/FastBee` on 2026-12-20.

## Goal

Replace the Spring Boot backend under `springboot/` with a Python backend that behaves identically from outside. The web client under `vue/` must work against it without changes.

## Hard constraints

- HTTP paths, methods, parameters, status codes, response JSON (including key order and date formats) stay identical. The Java backend is the oracle.
- The MySQL schema and existing data do not change. SQL written by the Java code may be reused, never the schema.
- FastAPI is the HTTP framework. Python 3.12, project managed with `uv` from `/home/east/ws2026/FastBee/fastapi/` (the `pyproject.toml` exists; installed: fastapi 0.168, starlette 1.11, sqlalchemy 2.1, pymysql, redis, pyjwt, bcrypt, pillow, openpyxl, httpx; dev: tree-sitter, tree-sitter-java, pytest).
- Nothing is committed. Work happens in the working tree only.
- Blocking calls to MySQL and Redis are the norm (the Java original is one thread per request with JDBC).

## Size

- Java: 917 files, 96k lines. 69 controllers, 427 handler methods (GET 192, POST 130, PUT 54, DELETE 50, method-agnostic 1). 314 handlers carry `@PreAuthorize`, 171 carry `@Log`, 45 write a non-JSON body (Excel export, file download).
- Data access: 53 MyBatis XML files, 499 statements (248 select, 63 insert, 69 update, 119 delete), 2491 `#{}` placeholders, 2565 `<if>`. MyBatis-Plus wrappers account for about 6% (6 mappers, 27 predicates).
- Domain: 84 classes under `domain` packages plus the `entity` package. 44 extend `BaseEntity`.
- Non-HTTP listeners: MQTT over TCP (1884) and MQTT over WebSocket (8083, path `/mqtt`), both one custom Netty broker; SIP over UDP (disabled by default). Quartz jobs are loaded from `sys_job` and `iot_device_job` at startup.

## Facts that constrain the design

- **JSON key order is deterministic.** Beans serialize superclass fields first, then subclass fields, in declaration order, then getter-only properties. Verified: `SysUser` gives `createBy, createTime, updateBy, updateTime, remark, pageNum, pageSize, userId, deptId, ..., timeZone, admin`.
- **`AjaxResult` extends `HashMap`.** Its key order is Java hash order (`msg, code, ...`), not insertion or alphabetical order. `TableDataInfo` is a bean with fields `total, rows, code, msg`.
- **Dates.** `@JsonFormat` fields are strings (`yyyy-MM-dd HH:mm:ss`, sometimes `yyyy-MM-dd`); unannotated `Date` fields are epoch millis. Nulls are serialized unless annotated. `BaseEntity.params` is omitted when empty.
- **Errors before auth.** A missing request body or a missing required query parameter produces HTTP 200 with `code: 500` and a message containing the Java method signature, before the permission check runs.
- **Anonymous request to a protected route.** HTTP 200 with `{"msg":"请求访问：<uri>，认证失败，无法访问系统资源","code":401}`.
- **Sessions.** JWT HS512 with payload `sub` and `login_user_key`. The session lives in Redis `login_tokens:<uuid>` serialized by Fastjson 1.x with `@type` (`"deptId":103L`, `Set[...]`).
- **i18n.** Message strings such as `查询成功` come from `messages*.properties` and change with `Accept-Language`.
- **Pagination.** PageHelper: `pageNum` (default 1), `pageSize` (default 10), `orderByColumn` (camelCase to snake_case), `isAsc`; out-of-range pages clamp to the last page; the count query runs separately.
- **MyBatis semantics.** `mapUnderscoreToCamelCase=true`, `autoMappingBehavior=FULL`. 78 resultMaps, one association and two collections (all in `SysUserMapper.xml`). 34 inserts use generated keys. 46 `${}` raw substitutions in 5 mappers (`${params.dataScope}`, TDengine/IoTDB table names). `<foreach collection="array">` covers 68 of 106 loops (varargs ids).
- **Transactions.** 46 `@Transactional(rollbackFor = Exception.class)` boundaries, all in services.
- **Async work in Java.** Login and operation logs are written asynchronously after the response.
- **Later phases need asyncio.** The MQTT broker and WebSocket server are Netty in Java; a Python broker (for example amqtt, or a custom one) runs on asyncio in the same process or beside it.
- **Rule scripts are Groovy** stored in `iot_script`. No Python-native runtime exists. Out of scope for the HTTP architecture, but the design should not block a sidecar.

## Existing tools (read them, reuse their output)

- `fastapi/tools/java_inventory.py` parses controllers with tree-sitter into `fastapi/docs/inventory/endpoints.json`: per handler the paths, HTTP methods, parameters with binding annotations, `@PreAuthorize` expressions, `@Log`, `@RateLimiter`, return type, and whether it streams.
- `fastapi/tools/conformance.py` records responses from one backend and compares another against them (`record` / `compare`). The anonymous layer has 402 recorded responses in `fastapi/docs/baseline/anonymous.json`.
- `fastapi/tools/dbkit.py` clones, snapshots, restores and row-compares databases inside the MySQL container `fastbee-mysql`.

## Reports

- `fastapi/docs/notes/framework-anatomy.md` (security chain, filters, aspects, exception mapping, token flow, Redis serializers).
- `fastapi/docs/notes/data-access-anatomy.md` (mapper XML census, MyBatis-Plus usage, domain classes, pagination, data scope).
- `fastapi/docs/notes/nonhttp-surface.md` (MQTT broker, device pipeline, Quartz, rule engine, SIP).
- `fastapi/docs/notes/runtime-observations.md` (responses observed on the running Java backend).

## What the design must decide

1. **Execution model.** How handlers run relative to blocking MySQL and Redis calls, and how the asyncio broker phase coexists.
2. **Entities and JSON.** How a Java bean becomes a Python value that serializes with Jackson-exact order and formats, and deserializes from request JSON and query strings. Generated or hand-written.
3. **Mapper layer.** How the 499 XML statements become callable Python: generated source or runtime interpretation, dynamic SQL evaluation, parameter binding, result mapping, PageHelper emulation, transactions.
4. **Binding and responses.** How a request becomes handler arguments with Spring's coercion and error behavior, and how handlers return `AjaxResult`, `TableDataInfo`, streams, and files.
5. **Cross-cutting behavior.** One place each for authentication, permission expressions, operation logging, rate limiting, data scope, and the forced-password-change gate.
6. **Layout and porting recipe.** Module boundaries mirroring the Java packages, route registration driven by the inventory, and the exact steps a worker follows to port one controller with its service.
7. **Verification hooks.** What makes every endpoint reachable by `conformance.py` and deterministic under a database restore.
