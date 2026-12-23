# 运行中 Java 后端的探测记录

来源是对 `http://localhost:8080`(fastbee-admin.jar,dev 配置)的实际请求。与源码冲突时以源码为准,并回头修本文件。

## 未认证

- 受保护路由返回 **HTTP 200**,响应体 `{"msg":"请求访问：<URI>，认证失败，无法访问系统资源","code":401}`。消息里带请求 URI。
- 受保护路由的 POST/PUT 不带 body 也是 401,与 Content-Type 无关。
- 公开路由缺 body 时返回 HTTP 200、`code:500`,消息为 `Required request body is missing: public <返回类型> <FQCN>.<方法>(...)`,含完整 Java 方法签名。
- 缺必填 query 参数时 `code:500`,消息 `Required request parameter '<name>' for method parameter type <Type> is not present`。
- 公开路由见 `tools/conformance.py` 的 `PUBLIC_PREFIXES`,共 15 个探测点返回非 401。

## 登录

1. `GET /captchaImage` 返回键 `msg, img, code, captchaEnabled, uuid`。
2. 答案在 Redis `captcha_codes:<uuid>`,字符串类型,值是带 JSON 引号的数字如 `"2"`,TTL 120 秒。答错一次即被删除。
3. `POST /login` body `{username,password,code,uuid}`,成功返回 `{"msg":"操作成功","code":200,"needChangePwd":<bool>,"token":"<jwt>"}`。
4. 用户不存在或密码错误返回 `{"msg":"User does not exist/password is incorrect","code":500}`。
5. token 为三段 JWT,HS512,载荷 `{"sub":"<userName>","login_user_key":"<uuid>"}`。请求头 `Authorization: Bearer <token>`。
6. Redis `login_tokens:<uuid>` 存 LoginUser,序列化格式是 Fastjson 1.x 带 `@type`(`"deptId":103L`、`"permissions":Set["*:*:*"]`)。

## 强制改密

- admin 密码等于出厂默认值时 `needChangePwd: true`。此时除登录、改密等接口外,业务接口返回 **HTTP 403**,响应体 `{"code":403,"needChangePwd":true,"msg":"请先修改出厂默认密码"}`。

## 响应形状样例

- `GET /getInfo` 返回键序 `msg, code, permissions, roles, needChangePwd, user`。admin 的 `permissions` 是 `["*:*:*"]`,`roles` 是 `["admin"]`。
- user 对象含 `pageNum: 1`、`pageSize: 2147483647`、`createBy`、`createTime`(格式 `yyyy-MM-dd HH:mm:ss`)、`updateBy: null`、`updateTime: null`、`remark`。
- `GET /getRouters` 返回 `data` 为路由树,节点键含 `name, path, hidden, redirect, component, alwaysShow, meta{title, icon, noCache, link}`。
- `GET /app/language/list` 是 TableDataInfo,键序 `total, rows`。

## JWT 签名密钥(实测于标准答案实例)

- `token.secret` 默认值 `abcdefghijklfastbeesmartrstuvwxyz` 共 33 个字符,不是合法 base64 长度。JJWT 0.9 的解码器按完整的 4 字符组解码,丢弃末尾不足一组的字符,得到 24 字节密钥。用原始字符串字节验签会失败。
- 用这 24 字节密钥,PyJWT 能验过 Java 签发的 token,Python 签发的 token Java 也接受。Java 的头部是 `{"alg":"HS512"}`,PyJWT 会多写 `"typ":"JWT"`。

## Redis 会话字节格式(实测,fastjson2 WriteClassName)

`login_tokens:<uuid>` 的值示例片段:

```
{"@type":"com.fastbee.common.core.domain.model.LoginUser","browser":"Unknown","deptId":103L,"expireTime":1797795745231,"ipaddr":"127.0.0.1","loginLocation":"内网IP","loginTime":1797709345231,"needChangePwd":false,"neverExpire":false,"os":"Unknown","permissions":Set["*:*:*"],"token":"<uuid>","user":{"admin":true,"createBy":"admin","createTime":"2021-12-15 21:36:18",...
```

- 顶层对象带 `@type`,嵌套对象与字段声明类型一致时不带。空 HashMap 写成 `{"@type":"java.util.HashMap"}`。
- 对象的键按 Java String 自然序(字母序)排列,顶层和嵌套都是。
- Long 值在 Integer 范围内带 `L` 后缀(`103L`、`1L`),超出范围的不带(`1797795745231`)。
- Set 写成 `Set[...]`。Date 写成 `yyyy-MM-dd HH:mm:ss`。
- 并行键 `login_userId:<userId>` 存同一对象。

## 日期序列化(实测,纠正报告)

- 没有 `@JsonFormat` 的 `java.util.Date` 输出 ISO 字符串带时区偏移,如 `"2026-12-20T03:36:10.000+08:00"`,不是毫秒数。`SysUserOnline.loginTime` 是 `Long` 类型的毫秒数。
- `monitor/logininfor/list` 的 `loginTime` 是 `yyyy-MM-dd HH:mm:ss` 格式但比本地时间慢 8 小时(UTC),是 Java 版现有行为。

## 环境事实

- 本机环境变量配有 SOCKS 代理(`ALL_PROXY=socks5h://127.0.0.1:10808`)。httpx 访问本机必须 `trust_env=False`,否则报缺少 socksio。
- 仓库的 `springboot/sql/fastbee.sql` 里 admin 的密码哈希不是 `admin123`(56 个候选都不匹配)。本地容器 `fastbee-mysql` 里的 admin 已重置为 `admin123`,旧哈希在 `admin-password-reset.txt`。

## HTTP 层行为(实测于标准答案实例)

- 所有响应都带 `X-Content-Type-Options: nosniff`、`X-XSS-Protection: 1; mode=block`、`X-Frame-Options: SAMEORIGIN`、`Vary: Origin, Access-Control-Request-Method, Access-Control-Request-Headers`。
- Content-Type 有三种。处理器返回的 JSON 是 `application/json`;`renderString` 写出的(如 401)是 `application/json;charset=utf-8`;根路径文本是 `text/plain;charset=UTF-8`。
- 尾斜杠等价:`/system/user/list/` 与不带斜杠结果相同。双斜杠、大小写不同、多一段路径均 404。
- 未认证访问未知路径返回 401 JSON(带 URI)。已认证访问未知路径返回 **HTTP 404**,响应体 `{"timestamp":...,"status":404,"error":"Not Found","path":"..."}`,Content-Type `application/json`。
- 路径存在但方法不符返回 HTTP 200 `{"msg":"Request method 'POST' not supported","code":500}`。
- HEAD 请求同 GET,无响应体。不带 Origin 的 OPTIONS 返回 `Allow: GET,HEAD,DELETE,OPTIONS` 与空的 `Accept-Patch` 头。预检返回 `Access-Control-Allow-Origin: <origin>`、`Access-Control-Allow-Credentials: true`、`Access-Control-Max-Age: 1800`。普通 GET 带 Origin 时也返回前两个。

## PageHelper 的真实 SQL(取自 Java 调试日志)

- 计数查询被改写:select 列表换成 `count(0)`,去掉 order by,其余不变。例:`SELECT count(0) FROM sys_user u LEFT JOIN sys_dept d ON u.dept_id = d.dept_id WHERE u.del_flag = '0'`。
- 分页查询在原 SQL 末尾追加 ` order by <列> <方向> LIMIT ?, ?`,偏移量是 Long,每页数是 Integer。
- 多列排序 `orderByColumn=u.userName,createTime&isAsc=descending,ascending` 得到 `order by u.user_name,create_time descending,ascending`,是非法 SQL,Java 版现有行为。
- `pageNum=9999` 被钳制到最后一页。`/iot/device/all?pageNum=1&pageSize=1` 没有被自动分页,`supportMethodsArguments` 不影响。
