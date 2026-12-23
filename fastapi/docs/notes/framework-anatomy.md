# FastBee Spring Boot HTTP Framework Anatomy

Source-grounded anatomy of the HTTP framework layer of `/home/east/ws2026/FastBee/springboot`
(Java 8, Spring Boot 2.5.15, RuoYi-Vue derived, version 2.1.0).
Written for the 1:1 Python/FastAPI replica: HTTP paths, params, response bodies and MySQL schema must not change.

Paths below are relative to `springboot/`. All behaviors marked **[live]** were verified against the running
server at `http://localhost:8080` on 2026-12-20; everything else is from source.

Active profile: `dev` (`fastbee-admin/src/main/resources/application.yml:53`). Port 8080, context-path `/`
(`application.yml:31-34`).

---

## 1. Spring Security filter chain

Config: `fastbee-framework/src/main/java/com/fastbee/framework/config/SecurityConfig.java`

- `@EnableMethodSecurity(prePostEnabled = true, securedEnabled = true)` (SecurityConfig.java:30) — enables `@PreAuthorize`.
- Filter order (SecurityConfig.java:133-139):
  1. **CorsFilter** — registered twice, before both `LogoutFilter` and `JwtAuthenticationTokenFilter`
     (`.addFilterBefore(corsFilter, JwtAuthenticationTokenFilter.class)` and `.addFilterBefore(corsFilter, LogoutFilter.class)`).
  2. **LogoutFilter** — `logoutUrl("/logout")`, success handler `LogoutSuccessHandlerImpl`.
  3. **JwtAuthenticationTokenFilter** — before `UsernamePasswordAuthenticationFilter`.
- CSRF disabled (SecurityConfig.java:103 `.csrf(csrf -> csrf.disable())`).
- Session: `SessionCreationPolicy.STATELESS` (SecurityConfig.java:111).
- Headers: cacheControl disabled, frameOptions `SAMEORIGIN` (SecurityConfig.java:105-107). Live response headers **[live]**:
  `X-Content-Type-Options: nosniff`, `X-XSS-Protection: 1; mode=block`, `X-Frame-Options: SAMEORIGIN`,
  plus `Vary: Origin`, `Vary: Access-Control-Request-Method`, `Vary: Access-Control-Request-Headers`.
  No `Cache-Control` header emitted (disabled).
- AuthenticationManager: `ProviderManager` with a single `DaoAuthenticationProvider`
  (UserDetailsService = `UserDetailsServiceImpl`, encoder = `BCryptPasswordEncoder`) (SecurityConfig.java:73-80).

### permitAll by config (SecurityConfig.java:113-130), exact strings

```java
requests.antMatchers("/login", "/register", "/captchaImage","/iot/tool/register","/iot/tool/ntp","/iot/tool/download",
            "/auth/**/**",
            "/wechat/mobileLogin", "/wechat/miniLogin", "/wechat/wxBind/callback").permitAll()
    .antMatchers(HttpMethod.POST, "/iot/tool/mqtt/auth", "/iot/tool/mqtt/authv5").permitAll()
    .antMatchers(HttpMethod.POST, "/iot/tool/mqtt/webhook", "/iot/tool/mqtt/webhookv5").permitAll()
    .antMatchers("/zlmhook/**").permitAll()
    .antMatchers("/goview/sys/login","/goview/project/getData").permitAll()
    .antMatchers("/app/language/list").permitAll()
    .antMatchers(HttpMethod.GET, "/", "/*.html", "/**/*.html", "/**/*.css", "/**/*.js", "/profile/**").permitAll()
    .antMatchers("/swagger-ui.html", "/swagger-resources/**", "/webjars/**", "/druid/**").permitAll()
    .anyRequest().authenticated();
```

Note `"/auth/**/**"` — the double `**` is a literal Ant pattern quirk; it behaves as `/auth/**`.

### permitAll by annotation

`PermitAllUrlProperties` (fastbee-framework/.../config/properties/PermitAllUrlProperties.java:27-56) scans every
`RequestMappingHandlerMapping` endpoint for `@Anonymous` (method-level or class-level, `com.fastbee.common.annotation.Anonymous`)
and registers each pattern with `{var}` replaced by `*`. Only one user of `@Anonymous` in the tree:
`fastbee-admin/.../web/controller/tool/TestController2.java:25` — class-level `@Anonymous` on `@RequestMapping("/test2")`.

`/v2/api-docs` and `/v3/api-docs` are NOT permitAll. **[live]** `GET /v2/api-docs` without token returns the 401 JSON
(HTTP status 200). TokenService has a special case: for URIs containing `/v2/api-docs` or `/v3/api-docs`, when the
`Authorization` header is empty, the raw JWT is also read from an `Admin-Token` cookie (TokenService.java:336-349).

### The unauthenticated response **[live]**

`AuthenticationEntryPointImpl` (fastbee-framework/.../security/handle/AuthenticationEntryPointImpl.java:27-33):

```java
int code = HttpStatus.UNAUTHORIZED;   // 401
String msg = StringUtils.format("请求访问：{}，认证失败，无法访问系统资源", request.getRequestURI());
ServletUtils.renderString(response, JSON.toJSONString(AjaxResult.error(code, msg)));
```

`ServletUtils.renderString` (fastbee-common/.../utils/ServletUtils.java:141-154) **always sets HTTP status 200**:

```java
response.setStatus(200);
response.setContentType("application/json");
response.setCharacterEncoding("utf-8");
response.getWriter().print(string);
```

Actual live response to `GET /getInfo` without token:

```
HTTP/1.1 200 
Content-Type: application/json;charset=utf-8
{"msg":"请求访问：/getInfo，认证失败，无法访问系统资源","code":401}
```

Key order `msg` then `code` is real: `AjaxResult extends HashMap<String,Object>` (AjaxResult.java:13), Jackson serializes
HashMap in bucket order, which for `{"code","msg"}` is `msg, code` (computed and live-verified). More orders below in §4.

Unknown paths also produce this 401 body — `GET /no/such/path` **[live]** returns the same JSON with the URI in it
(security authorization happens before MVC 404 handling). There is NO distinct 404 body for unknown paths when
unauthenticated. (For an authenticated session an unknown path would hit Spring Boot's default `/error` → whitelabel
JSON `{"timestamp":...,"status":404,...}`, because nothing maps `/error`; unverified live — requires login.)

### Forbidden (@PreAuthorize failure), authenticated

Spring throws `AccessDeniedException` from the method interceptor; `GlobalExceptionHandler` handles it
(GlobalExceptionHandler.java:35-41):

```java
return AjaxResult.error(HttpStatus.FORBIDDEN, "没有权限，请联系管理员授权");
```

HTTP status 200, body `{"msg":"没有权限，请联系管理员授权","code":403}` (msg/code order as above).

### PermissionService ("ss") — fastbee-framework/.../web/service/PermissionService.java

Bean name `@Service("ss")` (PermissionService.java:18-19). Methods:

- `hasPermi(String)` (lines 27-40): false on empty permission or empty LoginUser/permissions; stores permission in
  `PermissionContextHolder`; true if `permissions.contains("*:*:*")` (Constants.ALL_PERMISSION, Constants.java:77) or
  contains the trimmed permission (hasPermissions, lines 155-158). **Exact match only — no wildcards/matching** here.
- `hasAnyPermi(String)` (59-80): comma-separated list (Constants.PERMISSION_DELIMETER = ","), any match wins.
- `lacksPermi` (48-51): inverse.
- `hasRole(String)` (88-108): iterates `loginUser.getUser().getRoles()` roleKeys; true if any roleKey equals
  `"admin"` (Constants.SUPER_ADMIN, Constants.java:82) **or** the trimmed argument — i.e. super-admin passes every
  `hasRole`.
- `hasAnyRoles(String)` (127-146): comma-separated (Constants.ROLE_DELIMETER = ",").
- `lacksRole` (116-119).

**No tenant checks in the framework layer.** No tenant code exists under fastbee-framework (grep for "tenant" returns
nothing); tenant-like logic (deptUserId etc.) lives in services, not in permission evaluation.

Usage in controllers: e.g. `@PreAuthorize("@ss.hasPermi('system:user:list')")`
(fastbee-admin/.../web/controller/system/SysUserController.java:56).

`SecurityUtils` (fastbee-common/.../utils/SecurityUtils.java) programmatic variants exist and differ subtly:
`hasPermi` uses `PatternMatchUtils.simpleMatch(x, permission)` (SecurityUtils.java:147-151) — supports `*` wildcards —
and `hasRole` also uses simpleMatch (lines 173-177). `isAdmin(userId)` = `userId == 1L` (SecurityUtils.java:124-127).
`getLoginUser()` throws `ServiceException("获取用户信息异常", 401)` when there is no authentication (SecurityUtils.java:73-83).

### CORS

`ResourcesConfig.corsFilter()` (fastbee-framework/.../config/ResourcesConfig.java:63-81):

```java
config.setAllowCredentials(true);
config.addAllowedOriginPattern("*");   // any origin
config.addAllowedHeader("*");
config.addAllowedMethod("*");
config.setMaxAge(1800L);
```

**[live]** preflight response to `OPTIONS /getInfo` with Origin `http://localhost`:

```
HTTP/1.1 200
Access-Control-Allow-Origin: http://localhost
Access-Control-Allow-Methods: GET
Access-Control-Allow-Credentials: true
Access-Control-Max-Age: 1800
```

(ACAO echoes the request origin because allowCredentials=true forbids `*`.)

---

## 2. Servlet Filters, HandlerInterceptors, Aspects

### Servlet filter registration — FilterConfig (fastbee-framework/.../config/FilterConfig.java)

1. **XssFilter** — `xssFilterRegistration` (FilterConfig.java:31-45). Only when `xss.enabled=true` (it is,
   application.yml:120). DispatcherType.REQUEST, url patterns from `xss.urlPatterns` = `/system/*,/monitor/*,/tool/*`
   (application.yml:122), order = **HIGHEST_PRECEDENCE**, init-param `excludes` = `/system/notice`.
   `XssFilter` (fastbee-common/.../filter/XssFilter.java:44-68) skips GET/DELETE and excluded URLs entirely; otherwise
   wraps the request in `XssHttpServletRequestWrapper`.
   `XssHttpServletRequestWrapper` (fastbee-common/.../filter/XssHttpServletRequestWrapper.java):
   `getParameterValues` HTML-escapes each value via `EscapeUtil.clean(value).trim()` (lines 30-46); for JSON content
   types it escapes the **entire raw body** then serves it from a byte buffer (lines 48-99). Escaping = HTML entity
   encode (`<` → `&lt;` etc.), so POST bodies under `/system/*`, `/monitor/*`, `/tool/*` are entity-encoded before
   Jackson deserializes them.
2. **RepeatableFilter** — `someFilterRegistration` (FilterConfig.java:47-57), url `/*`, order = **LOWEST_PRECEDENCE**
   (so it runs last, closest to the servlet, *after* security). `RepeatableFilter`
   (fastbee-common/.../filter/RepeatableFilter.java:27-45): only when Content-Type starts with
   `application/json`, wraps in `RepeatedlyRequestWrapper` (caches body bytes so the body can be read twice — needed
   by the repeat-submit interceptor and by @RequestBody).

Since RepeatableFilter is LOWEST and XssFilter HIGHEST, the effective servlet-filter order is:
XssFilter → (Tomcat/Spring Security filters: CorsFilter → LogoutFilter → JwtAuthenticationTokenFilter → authorization) → RepeatableFilter → DispatcherServlet.
Note the JSON body is cached only after security passes; the XSS wrapper (parameter/body escaping) applies before
authentication for the matched URL patterns.

### HandlerInterceptors — ResourcesConfig.addInterceptors (ResourcesConfig.java:51-58)

```java
registry.addInterceptor(repeatSubmitInterceptor).addPathPatterns("/**");
registry.addInterceptor(languageInterceptor).addPathPatterns("/**").excludePathPatterns("/v2/api-docs", "/tool/gen/**");
```

Plus a third registration from `I18nConfig.addInterceptors` (fastbee-framework/.../config/I18nConfig.java:38-43):
`LocaleChangeInterceptor` with param name `lang` (any URL). LocaleResolver = `SessionLocaleResolver` with default
`Locale.SIMPLIFIED_CHINESE` (I18nConfig.java:21-27, Constants.java:27). Interceptor order within the same registry is
registration order (repeatSubmit, language, then I18nConfig's locale interceptor — actual relative order of the two
WebMvcConfigurers is Spring's config-order, but each applies to all `/**`).

1. **RepeatSubmitInterceptor** (fastbee-framework/.../interceptor/RepeatSubmitInterceptor.java:23-45): only acts when
   the handler method has `@RepeatSubmit` (defaults: `interval=5000` ms, `message="不允许重复提交，请稍候再试"`,
   annotation RepeatSubmit.java). If duplicate: `ServletUtils.renderString(response, JSON.toJSONString(AjaxResult.error(annotation.message())))`
   → **HTTP 200** with `{"msg":"不允许重复提交，请稍候再试","code":500}` (msg before code).
   Implementation `SameUrlDataInterceptor` (interceptor/impl/SameUrlDataInterceptor.java:41-85): cache key =
   `repeat_submit:` + requestURI + raw `Authorization` header (line 63-66); body string (from RepeatedlyRequestWrapper)
   or JSON of parameterMap; if same params and within `interval` of the stored time → duplicate. Stores
   `{url: {repeatParams, repeatTime}}` with TTL = interval ms (line 83).
2. **LanguageInterceptor** (fastbee-framework/.../interceptor/LanguageInterceptor.java:27-41): reads header
   `language` (Constants.LANGUAGE, Constants.java:180). If absent/"undefined"/""/"null" →
   `SecurityUtils.getLanguage()` which returns the LoginUser's language or **"en-US"** on any failure
   (SecurityUtils.java:183-196). If it has no `-` it is normalized via `Language.matches`: `"zh"` → `zh-CN`,
   anything else → `en-US` (fastbee-common/.../enums/Language.java:18-24). Then
   `new Locale(language.split("-")[0], language.split("-")[1])` — **a header without `-` after normalization is
   impossible, but garbage like `foo-bar` is accepted; a value like `abc` never reaches here (normalized), while
   `null` header leads to en-US. However a raw value containing `-` with more parts (e.g. `zh-CN-x`) sets locale
   (`zh`, `CN`) silently.** Sets `LocaleContextHolder` so `MessageUtils.message(...)` resolves per-request.
   Practical consequence: **unauthenticated and token-less requests resolve i18n to en-US** (getLoginUser throws →
   fallback), which is why **[live]** `GET /` returned English text.

### Aspects (order of application for a controller method)

- **RateLimiterAspect** `@Before("@annotation(rateLimiter)")` (fastbee-framework/.../aspectj/RateLimiterAspect.java:51-76).
  Redis Lua incr+expire script (RedisConfig.java:54-68); key = `rate_limit:`-prefixed annotation key + (ip or userId when
  `LimitType.IP`/`LimitType.USER`) + class + `-` + method (lines 78-94). `@RateLimiter` defaults: `time=60` s,
  `count=100`, `limitType=DEFAULT` (RateLimiter.java). Over-limit → `throw new ServiceException("访问过于频繁，请稍候再试")`
  → handled by ServiceException handler → HTTP 200 `{"msg":"访问过于频繁，请稍候再试","code":500}`.
  Redis failure → `RuntimeException("服务器限流异常，请稍候再试")` (line 74).
- **DataSourceAspect** `@Order(1)` `@Around` on `@DataSource` (aspectj/DataSourceAspect.java:23-56): pushes datasource
  type into `DynamicDataSourceContextHolder`, clears in finally.
- **DataScopeAspect** `@Before("@annotation(controllerDataScope)")` (aspectj/DataScopeAspect.java:59-183): builds
  `params.dataScope` SQL fragment for non-admin users; scopes `1`=all, `2`=custom (sys_role_dept), `3`=dept, `4`=dept+child
  (find_in_set on ancestors), `5`=self (`userAlias` or `dept_id = 0`); skipped entirely for `isAdmin()`. Clears
  `params.dataScope` first (anti-injection, lines 175-183). Final fragment stored as
  `" AND (" + sqlString.substring(4) + ")"` under key `dataScope` in the first BaseEntity argument (line 167).
- **LogAspect** `@annotation(controllerLog)` (aspectj/LogAspect.java): `@Before` records start time (57-61),
  `@AfterReturning`/`@AfterThrowing` build a `SysOperLog` and push to `AsyncManager` (86-138). What it writes to
  **sys_oper_log**:
  - `status` = 0 success / 1 fail (`BusinessStatus.ordinal()`), `oper_ip` = IpUtils.getIpAddr(), `oper_url` = requestURI
    truncated to 255, `oper_name` = LoginUser.username, `dept_name` from user.dept, on error `error_msg` truncated 2000,
    `method` = `className.methodName()`, `request_method` = HTTP verb, `business_type`/`title`/`operator_type` from the
    `@Log` annotation, `cost_time` ms (lines 94-126).
  - `oper_param`: for PUT/POST/DELETE with empty query map — each non-filtered arg JSON-serialized and space-joined
    (lines 174-213); otherwise JSON of the parameter map. Both truncated to 2000. Sensitive excludes:
    `password, oldPassword, newPassword, confirmPassword` + annotation `excludeParamNames` (lines 49, 218-221).
  - `json_result`: response JSON truncated 2000 when `isSaveResponseData` (lines 161-165).
  - MultipartFile/HttpServletRequest/Response/BindingResult args are filtered out (isFilterObject, 229-256).
  - Insert happens **asynchronously 10 ms later** via `AsyncFactory.recordOper` (manager/AsyncFactory.java:89-101) with
    `oper_location` filled from IP (AddressUtils).
- **MybatisPlusConfig** registers `SqlFilterArgumentResolver` (mybatis/config/MybatisPlusConfig.java:28-31); see §5.
- No Excel aspect exists (checked: only 4 aspects in fastbee-framework: DataScope, DataSource, Log, RateLimiter).

---

## 3. GlobalExceptionHandler

Single `@RestControllerAdvice` in the whole tree:
`fastbee-framework/src/main/java/com/fastbee/framework/web/exception/GlobalExceptionHandler.java`.
All handlers return `AjaxResult`; because `@RestControllerAdvice` bodies go through Jackson and are NOT passed through
`ServletUtils.renderString`, **the HTTP status is 200 for every handled exception** (no @ResponseStatus anywhere).
`code` inside the body varies per handler.

| Exception | Handler at | Body `code` | Exact `msg` |
|---|---|---|---|
| `AccessDeniedException` | :35-41 | 403 | `没有权限，请联系管理员授权` |
| `HttpRequestMethodNotSupportedException` | :46-53 | 500 | `e.getMessage()` — e.g. `Request method 'POST' not supported` **[live]** |
| `ServiceException` (custom, has `code`) | :58-64 | e.getCode() or 500 | e.getMessage() |
| `MissingPathVariableException` | :69-75 | 500 | `请求路径中缺少必需的路径变量[%s]` (variable name) |
| `MethodArgumentTypeMismatchException` | :80-91 | 500 | `请求参数类型不匹配，参数[%s]要求类型为：'%s'，但输入值为：'%s'` (name, requiredType, HTML-escaped value) |
| `RuntimeException` | :96-102 | 500 | `e.getMessage()` |
| `Exception` | :107-113 | 500 | `e.getMessage()` |
| `BindException` (form/query validation) | :118-124 | 500 | `e.getAllErrors().get(0).getDefaultMessage()` |
| `MethodArgumentNotValidException` (@RequestBody validation) | :129-135 | 500 | `e.getBindingResult().getFieldError().getDefaultMessage()` |
| `DemoModeException` | :140-144 | 500 | `演示模式，不允许操作` |

Not handled (fall through): `NotLoginException`, `RequestNotPermitted`, `ConstraintViolationException`,
`HttpMessageNotReadableException`, `MaxUploadSizeExceededException`, `BadCredentialsException`:
- NotLoginException / sa-token: not used in this project (no sa-token dependency).
- BadCredentialsException is consumed inside `SysLoginService.login` (SysLoginService.java:101-113) and converted to
  `UserPasswordNotMatchException` (a ServiceException subclass, message from i18n `user.password.not.match`
  = `用户不存在/密码错误`).
- `HttpMessageNotReadableException` (malformed JSON body) extends RuntimeException → caught by the RuntimeException
  handler → HTTP 200, `code` 500, `msg` = Jackson's message (long English text like
  `JSON parse error: Unexpected character...; nested exception is com.fasterxml.jackson.databind...`). Not i18n'd.
- `MaxUploadSizeExceededException` extends RuntimeException (Tomcat actually throws `IllegalStateException`/
  `MaxUploadSizeExceededException` before the controller) → RuntimeException handler with the container message.
- `ConstraintViolationException` (from ValidationUtils programmatic checks) extends RuntimeException → RuntimeException
  handler, msg = e.getMessage() (a set-of-violations toString, not pretty).
- Handler matching order matters: `ServiceException` handler must be hit before `RuntimeException` (Spring picks the
  most specific handler). `GlobalExceptionHandler` has **no** `NotLoginException`/`AuthorizationException` handlers.

Handler-produced bodies therefore always have HTTP 200 + JSON `{"msg":..., "code":...}` (HashMap order puts `msg` first).

---

## 4. Response shapes and serialization

### AjaxResult — fastbee-common/.../core/domain/AjaxResult.java

`extends HashMap<String,Object>`, keys `"code"` (int), `"msg"` (String), `"data"` (Object) (CODE_TAG/MSG_TAG/DATA_TAG
at lines 18-24). `data` key **omitted when data == null** (constructor lines 52-60 guard `StringUtils.isNotNull(data)`).
Extra keys are added ad hoc via `.put(...)` (e.g. login adds `token`, captcha adds `uuid`/`img`/`captchaEnabled`).
Also `AjaxResult(int code, String msg, Object data, int total)` adds `"total"` (lines 70-79).

Static factories:
- `success()` → `{code:200, msg:"操作成功"}` (86-89)
- `success(Object data)` → `{code:200, msg:"操作成功", data}` (96-99)
- `success(String msg[, data])` (117-132), `warn(String)` → code 601 (140-155), `error()` → `{code:500, msg:"操作失败"}` (162-165),
  `error(String)`, `error(int code, String msg)` (197-200).

**JSON key order** (Jackson serializes the HashMap; capacity 16, no resize under 12 keys — verified live and by
hash computation):

| keys present | JSON key order |
|---|---|
| code,msg | `msg, code` |
| code,msg,data | `msg, code, data` |
| code,msg,token,needChangePwd (login) | `msg, code, needChangePwd, token` |
| code,msg,user,needChangePwd,roles,permissions (getInfo) | `msg, code, permissions, roles, needChangePwd, user` |
| code,msg,captchaEnabled | `msg, code, captchaEnabled` |
| code,msg,captchaEnabled,uuid,img (captchaImage) | `msg, img, code, captchaEnabled, uuid` |
| code,msg,url,fileName,newFileName,originalFilename (upload) | `msg, fileName, code, newFileName, url, originalFilename` |

(A Python replica should emit keys in exactly these orders to be byte-identical.)

### TableDataInfo — fastbee-common/.../core/page/TableDataInfo.java

Plain bean: `total` (long), `rows` (List), `code` (int), `msg` (String) — declared in that order; Jackson honors
declaration order, so JSON is `{"total":...,"rows":[...],"code":200,"msg":"查询成功"}`. Field order matters here
(unlike AjaxResult).
- `BaseController.getDataTable(list)` (fastbee-common/.../core/controller/BaseController.java:87-95):
  `code = 200`, `msg = MessageUtils.message("query.success")` → i18n `查询成功` (zh) / `The query succeeds` (en-US),
  `rows = list`, `total = new PageInfo(list).getTotal()` (PageHelper aware).
- Overload `getDataTable(list, total)` (97-105) takes total explicitly.
- `TableDataInfo.build(IPage)` / `build(List)` / `build()` (MyBatis-Plus flavored, TableDataInfo.java:52-81): same code
  200, msg hardcoded `"查询成功"` (NOT i18n).

### R — fastbee-common/.../core/domain/R.java

`{code, msg, data}` bean; `data` **always present** (may be null, lines 67-74); code 200 ok / 500 fail (R.java:16-19).
Used by a few services, not by admin controllers. No PagerTableDataInfo/HawkResult classes exist (grep verified);
other wrappers present but marginal: `CommonResult`, `PageParam`, `PageResult`, `PageEntity` (yudao-style, in
fastbee-common/core/domain, unused by admin web controllers).

### BaseEntity — fastbee-common/.../core/domain/BaseEntity.java

Fields and JSON:
- `searchValue` — `@JsonIgnore` (line 29-30) → never serialized.
- `createBy` (String), `createTime` (Date) `@JsonFormat(pattern = "yyyy-MM-dd HH:mm:ss")` (42-43), `updateBy`,
  `updateTime` Date with same pattern (55-56), `remark`.
- `params` — `Map<String,Object>` with `@JsonInclude(JsonInclude.Include.NON_EMPTY)` (112-115): **omitted when null or
  empty; present when populated** (e.g. `dataScope` injected by DataScopeAspect). Getter lazily initializes to
  `new HashMap<>()` (165-170).
- `pageNum`/`pageSize` (Integer, `@TableField(exist=false)`) serialized when non-null (103-107). `getPageNum()`
  defaults to 1, `getPageSize()` defaults to `Integer.MAX_VALUE` (87-97; DEFAULT_PAGE_NUM=1, DEFAULT_PAGE_SIZE=
  Integer.MAX_VALUE at 67-72). `buildPage()` (77-85) builds an MP `Page` with those defaults, forcing pageNum>=1.
- No `@JsonInclude` on the class — null fields ARE serialized as null for subclasses (unless the subclass says otherwise).

Serialization rules (global):
- HTTP: standard Spring Boot Jackson; **no custom ObjectMapper, no FastJson converter, no Long→String** (grep verified).
  Only customizer: timezone = JVM default (`ApplicationConfig.java:22-26`).
- `java.util.Date` without @JsonFormat → epoch millis number. With pattern (BaseEntity) → `yyyy-MM-dd HH:mm:ss`.
- `java.time.LocalDateTime` (BaseDO, used by MyBatis-Plus services) → ISO `"2026-12-20T03:21:03"` (JSR310 module is
  auto-registered by Boot; no yml `spring.jackson` section exists).
- Long → JSON number (64-bit, will overflow JS Number beyond 2^53); BigDecimal → number; nulls → explicit `null`.
- `mybatis-plus` yml (`application.yml:102-110`): typeAliasesPackage `com.fastbee.**.domain`, mapperLocations
  `classpath*:mapper/**/*Mapper.xml`, configLocation `classpath:mybatis/mybatis-config.xml`, id-type AUTO,
  logic-delete-value 1 / logic-not-delete-value 0.
- `BaseDO` (fastbee-common/.../core/domain/BaseDO.java:17-41): `createBy/updateBy` String, `createTime/updateTime`
  **LocalDateTime**, `delFlag Boolean @TableLogic`. So MP-based entities expose ISO datetimes while PageHelper/RuoYi
  entities expose `yyyy-MM-dd HH:mm:ss`.

---

## 5. Pagination

### PageHelper path (classic RuoYi controllers)

- `BaseController.startPage()` → `PageUtils.startPage()` (fastbee-common/.../utils/PageUtils.java:18-26):
  ```java
  PageHelper.startPage(pageNum, pageSize, orderBy).setReasonable(reasonable);
  ```
- Request params read by `TableSupport.getPageDomain()` (core/page/TableSupport.java:41-50):
  `pageNum` (default 1), `pageSize` (default **10**), `orderByColumn`, `isAsc`, `reasonable`.
  Conversion via `Convert.toInt/Convert.toBool` — invalid values fall back to defaults (no error).
- `PageDomain` (core/page/PageDomain.java): `isAsc` default `"asc"` (line 31), setter maps `ascending`→`asc`,
  `descending`→`desc` (148-163); `reasonable` default `true` (line 34).
- `getOrderBy()` (46-53): `StringUtils.toUnderScoreCase(orderByColumn) + " " + isAsc` — camelCase column converted to
  snake_case, empty if no orderByColumn.
- **Injection guard**: `SqlUtil.escapeOrderBySql` (fastbee-common/.../utils/sql/SqlUtil.java:31-42): value must match
  `[a-zA-Z0-9_\ \,\.]+` (SQL_PATTERN line 21) else `throw new UtilException("参数不符合规范，不能进行查询")`; length
  > 500 → `UtilException("参数已超过最大限制，不能进行查询")`. UtilException (extends RuntimeException) →
  GlobalExceptionHandler → HTTP 200 `{"msg":"参数不符合规范，不能进行查询","code":500}`. (A `+` in isAsc would also fail
  the pattern.)
- yml (`application.yml:113-116`): `pagehelper.helperDialect: mysql`, `supportMethodsArguments: true`,
  `params: count=countSql`. **No `reasonable` in yml** — reasonable comes from the request param (default true), so
  out-of-range pageNum snaps to the last page (`reasonable=true` behavior). `supportMethodsArguments: true` means
  PageHelper may also pick up pageNum/pageSize/orderBy from mapper method arguments of supported types — combined
  with explicit `startPage()` it is harmless but means a stray `RowBounds`-like param could auto-paginate.
- `startOrderBy()` (BaseController.java:65-73): order-by only, `PageHelper.orderBy(SqlUtil.escapeOrderBySql(...))`.
- `clearPage()` clears the ThreadLocal (BaseController.java:78-81).
- `getDataTable(list)` (§4) wraps with `new PageInfo(list).getTotal()`.

### MyBatis-Plus Page path

- MP interceptor: `MybatisPlusConfig.mybatisPlusInterceptor()` with `AutoPaginationInnerInterceptor`,
  `setOverflow(true)` (mybatis/config/MybatisPlusConfig.java:33-48) — overflow=true snaps out-of-range pageNum to the
  first/last page. Dialect auto-detected per connection (mybatis/config/AutoPaginationInnerInterceptor.java:13-31).
- Page built either from `BaseEntity.buildPage()` (no sorting) or `PageDomain.build()` (PageDomain.java:58-111):
  sort parsing splits orderByColumn and isAsc by `","` (StringUtils.SLASH is a `","` constant), maps
  `ascending/descending`, throws `ServiceException("排序参数有误")` when isAsc count mismatches (unless 1) or value
  is neither asc nor desc (lines 81-111). Columns escaped via `SqlUtil.escapeOrderBySql` then toUnderScoreCase.
- `SqlFilterArgumentResolver` (framework/config/SqlFilterArgumentResolver.java:26-92): resolves controller parameters
  of type `Page<?>` from query params **`current`, `size`, `ascs`, `descs`** (NOT pageNum/pageSize), filtering
  ascs/descs against keyword blacklist `master,truncate,insert,select,delete,update,declare,alter,drop,sleep`
  (silently drops offending items). Used only by controllers that take an MP `Page` parameter directly.

---

## 6. Parameter binding conventions to copy

- **@PathVariable**: no regex patterns anywhere in the tree (grep for `{...:...}` in mappings found none). Standard:
  `@GetMapping(value = { "/", "/{userId}" })` with `@PathVariable(value = "userId", required = false) Long userId`
  (SysUserController.java:97-99) — same handler serves `/system/user/` and `/system/user/{id}`; missing id = null.
  Type mismatch (e.g. `/system/user/abc`) → `MethodArgumentTypeMismatchException` → 500 body
  `请求参数类型不匹配，参数[userId]要求类型为：'java.lang.Long'，但输入值为：'abc'`.
- **Arrays/lists from query**: Spring MVC default — `?userIds=1&userIds=2` or `?userIds=1,2` both bind
  `List<Long>/Long[]`. LogAspect's `ServletUtils.getParamMap` joins repeated values with `,` (ServletUtils.java:95-103)
  when logging.
- **@RequestParam**: defaults apply; optional multipart params use plain parameter names
  (`MultipartFile file`, `List<MultipartFile> files` — CommonController.java:83, 110; avatar uses
  `@RequestParam("avatarfile") MultipartFile file` — SysProfileController.java:156).
- **@RequestBody**: plain `@RequestBody` (required=true default). Missing/empty body →
  `HttpMessageNotReadableException` → RuntimeException handler → HTTP 200 code 500 with Jackson's English message.
  Unknown JSON properties: Jackson default `FAIL_ON_UNKNOWN_PROPERTIES` is **disabled by Spring Boot** → silently ignored.
- **Validation groups**: none used. No AddGroup/EditGroup anywhere (grep verified). Controllers use bare
  `@Validated @RequestBody` (e.g. SysUserController.java:158, SysConfigController.java:97).
- **Custom validators**: only `@Xss` (fastbee-common/.../xss/Xss.java, validator XssValidator.java), default message
  `不允许任何脚本运行`; used at `fastbee-service/fastbee-system-service/.../domain/SysNotice.java:58`
  (`@Xss(message = "公告标题不能包含脚本字符")`).
- **@DateTimeFormat**: not used anywhere in fastbee-admin/fastbee-common (grep verified). Date query params bind via
  the `@InitBinder` in BaseController (BaseController.java:40-52): a `PropertyEditorSupport` that calls
  `DateUtils.parseDate(text)` (multi-format lenient parse) — applies to any `Date` parameter of controllers extending
  BaseController.
- **Downloads**: methods take `HttpServletResponse response` and stream; see §11.
- **Headers used**:
  - `Authorization` — token header (`token.header` yml), `Bearer ` prefix stripped (TokenService.java:350-354).
  - `language` — locale (LanguageInterceptor).
  - `User-Agent` — parsed into LoginUser.browser/os and sys_logininfor (TokenService.java:265-272, AsyncFactory.java:40-59).
  - `X-Requested-With: XMLHttpRequest` — isAjaxRequest helper (AuthenticationEntryPointImpl.java:36-39,
    ServletUtils.java:161-183; also accept: application/json, URIs ending .json/.xml, `__ajax` param). Not used by
    any filter decision in this codebase (the entry point doesn't branch on it).
  - `Admin-Token` cookie — only for swagger api-docs URIs without Authorization header (TokenService.java:336-349).
  - `lang` query param — LocaleChangeInterceptor (I18nConfig.java:29-36).
  - `Origin`/CORS request headers — CorsFilter.

---

## 7. Validation error surface

- @RequestBody validation: `MethodArgumentNotValidException` → first **field error** default message only;
  no field names included, HTTP 200, `code` 500.
  Real example (SysConfig, fastbee-service/fastbee-system-service/.../domain/SysConfig.java:59-60, constraint
  `@NotBlank(message = "参数名称不能为空")`): posting `{}` to `POST /system/config` yields
  `{"msg":"参数名称不能为空","code":500}`.
- Form/query binding validation: `BindException` → first global-or-field error default message.
- i18n: constraint messages are hardcoded Chinese in the domain classes (not i18n bundles); i18n bundles
  (`fastbee-admin/src/main/resources/i18n/messages*.properties`) cover login/user/log strings, resolved through
  `MessageUtils` with the request locale from LanguageInterceptor (see §2). Default locale zh-CN
  (I18nConfig.java:21-27), but token-less requests get en-US (SecurityUtils.getLanguage fallback), so e.g.
  `getDataTable` msg is `The query succeeds` in English, `查询成功` in Chinese.
- Programmatic checks (`ValidationUtils`) throw `ConstraintViolationException` → RuntimeException handler.

---

## 8. Token and login

### TokenService — fastbee-framework/.../web/service/TokenService.java

- Config (application.yml:95-99): `token.header: Authorization`, `token.secret: ${TOKEN_SECRET:abcdefghijklfastbeesmartrstuvwxyz}`,
  `token.expireTime: 1440` minutes (1 day; comment claims default 30 min but config is 1440).
- JWT: `Jwts.builder().setClaims(claims).signWith(SignatureAlgorithm.HS512, secret).compact()` (TokenService.java:280-285).
  Claims: `login_user_key = <UUID>` (Constants.LOGIN_USER_KEY, Constants.java:112) and `sub = username`
  (Constants.JWT_USERNAME = Claims.SUBJECT, Constants.java:122). **No exp/iat claims** — expiry lives only in Redis.
- Redis: `login_tokens:<uuid>` → LoginUser (fastjson2 JSON with `@type`), TTL 1440 min; plus a parallel
  `login_userId:<userId>` → same object, same TTL (refreshToken, TokenService.java:243-258; CacheConstants.java:13-18).
  `neverExpire=TRUE` sessions are stored **without TTL** (lines 249-252).
- `getLoginUser(request)`: read header, strip `Bearer ` (`token.replace(Constants.TOKEN_PREFIX, "")` —
  `replace` replaces ALL occurrences of "Bearer " anywhere in the string, TokenService.java:350-354), parse JWT,
  fetch Redis by uuid, set `requestToken` (71-88). Any exception → null (so a corrupt token = anonymous, not error).
- `verifyToken(loginUser)` (219-225): if remaining validity <= 20 min (MILLIS_MINUTE_TWENTY, line 55), refresh
  (sliding expiration on every authenticated request near expiry).
- `refreshToken` (243-258): resets loginTime/expireTime, rewrites both Redis keys.
- `createToken(loginUser)` (154-165): `PasswordPolicy.requiresChange(loginUser)` (computes needChangePwd flag),
  uuid via `IdUtils.fastUUID()`, sets UA/IP (setUserAgent 265-272: `UserAgent.parseUserAgentString(header)`,
  `IpUtils.getIpAddr()`, `AddressUtils.getRealAddressByIP(ip)`), refresh, then JWT with 2 claims.
- Multi-tenant-client tokens (`addToken`/`updateToken`/`createToken(loginUser, secret, expireTime)`, 167-211) exist
  for sys_client records with per-client secrets (`Bearer `-prefixed stored value).

### LoginUser — fastbee-common/.../core/domain/model/LoginUser.java

Fields: `userId, deptId, token, requestToken, loginTime (Long ms), expireTime (Long ms), ipaddr, loginLocation,
browser, os, permissions (Set<String>), user (SysUser), language, deptUserId, neverExpire (Boolean, default FALSE),
needChangePwd (Boolean, nullable)`. Implements UserDetails; `getAuthorities()` returns null (line 286-288);
`@JSONField(serialize=false)` on password and the 4 UserDetails flags (fastjson2 — affects Redis serialization only,
Jackson ignores it, so HTTP JSON of LoginUser would include them; LoginUser is never directly returned by HTTP).

### PasswordPolicy quirk (fastbee-common/.../utils/PasswordPolicy.java)

- `requiresChange(loginUser)`: null user → true; user `fastbee` (demo, non-admin) → sets needChangePwd=false, returns
  false; else computes once by BCrypt-matching stored hash against `admin123`/`123456` (lines 14-27).
- `allowedWhileChanging(method, path)` (28-32): while needChangePwd, the JwtFilter blocks everything except
  `GET /getInfo`, `GET /getRouters`, `GET /system/user/profile`, `PUT /system/user/profile/updatePwd`,
  `POST /logout` with a **403 JSON written directly** (JwtAuthenticationTokenFilter.java:39-45):
  `{"code":403,"needChangePwd":true,"msg":"请先修改出厂默认密码"}` with Content-Type `application/json;charset=UTF-8`
  and HTTP status **403** (SC_FORBIDDEN — the only place that sets a non-200 HTTP status for JSON).

### Login flow — SysLoginController + SysLoginService

`POST /login`, body `LoginBody {username,password,code,uuid,phonenumber}` (fastbee-common/.../model/LoginBody.java).

`SysLoginController.login` (fastbee-admin/.../system/SysLoginController.java:52-63):
```java
AjaxResult ajax = AjaxResult.success();
String token = loginService.login(username, password, code, uuid, request.getHeader("language"));
ajax.put("token", token);
ajax.put("needChangePwd", PasswordPolicy.requiresChange(tokenService.getLoginUserByToken(token)));
```
Response **[shape]**: `{"msg":"操作成功","code":200,"needChangePwd":false,"token":"<jwt>"}` (key order per §4).

`SysLoginService.login` (fastbee-framework/.../web/service/SysLoginService.java:86-125), in order:
1. `validateCaptcha` (222-241): only when `sys.account.captchaEnabled` config is true (`configService.selectCaptchaEnabled()`).
   Key `captcha_codes:<uuid>`; missing → `CaptchaExpireException` (i18n `user.jcaptcha.expire` = `验证码已失效`);
   key deleted immediately (single use); `code.equalsIgnoreCase(captcha)` mismatch → `CaptchaException`
   (`user.jcaptcha.error` = `验证码错误`). Both are ServiceException subclasses → HTTP 200, code 500.
2. `loginPreCheck` (248-277): empty username/password → `UserNotExistsException` (i18n `not.null` logged, user-visible
   message = class default `用户不存在/密码错误`); password length outside `[PASSWORD_MIN_LENGTH, PASSWORD_MAX_LENGTH]`
   or username outside `[USERNAME_MIN_LENGTH, USERNAME_MAX_LENGTH]` (UserConstants) → `UserPasswordNotMatchException`;
   IP blacklist `sys.login.blackIPList` config → `BlackListException`.
3. `authenticationManager.authenticate(...)` → `UserDetailsServiceImpl.loadUserByUsername` (framework/.../UserDetailsServiceImpl.java:37-60):
   unknown user → ServiceException i18n `user.not.exists` (`用户不存在/密码错误`); delFlag="2" → `user.password.delete`
   (`对不起，您的账号已被删除`); status="1" → `user.blocked` (`用户已封禁，请联系管理员`); then
   `passwordService.validate(user)`.
4. `SysPasswordService.validate` (SysPasswordService.java:48-80): retry counter key `pwd_err_cnt:<username>`;
   `user.password.maxRetryCount: 5`, `user.password.lockTime: 10` minutes (application.yml:90-93). Exceeded →
   `UserPasswordRetryLimitExceedException` (i18n `密码输入错误{0}次，帐户锁定{1}分钟`). BCrypt mismatch →
   increment counter (TTL lockTime minutes), throw `UserPasswordNotMatchException`; match → clear counter.
5. BadCredentialsException specifically → login record with `user.password.not.match`, throw `UserPasswordNotMatchException`;
   other exceptions → `ServiceException(e.getMessage())` (SysLoginService.java:101-113).
6. Success: async login record (`AsyncFactory.recordLogininfor(username, "Success", i18n user.login.success)`),
   `loginUser.setLanguage(language-header)`, `recordLoginInfo(userId)` (updates sys_user.login_ip/login_date,
   284-291), default-password warning (log only, 135-142), then `tokenService.createToken(loginUser)`.

Login records → **sys_logininfor** via `AsyncFactory.recordLogininfor` (manager/AsyncFactory.java:37-81): status
`0` for Success/Logout/Register, `1` for Error; user_name, ipaddr, login_location, browser, os, msg. Written async
(10 ms delay, ScheduledThreadPoolExecutor via AsyncManager, manager/AsyncManager.java:43-46).

### Captcha — GET /captchaImage (fastbee-admin/.../common/CaptchaController.java:50-98)

Response: `{"msg":"操作成功","img":"<base64 jpg>","code":200,"captchaEnabled":true,"uuid":"<32-hex>"}` **[live verified
order]**. When captcha disabled, only `{"msg":"操作成功","code":200,"captchaEnabled":false}`. Key `captcha_codes:<uuid>`
TTL 2 min (`Constants.CAPTCHA_EXPIRATION = 2`, Constants.java:97). Type `math` (application.yml:10): text like `1+2@3`
split at `@` — display part before, answer after (CaptchaController.java:69-81; KaptchaTextCreator generates `a*b`,
`a/b`, `a+b`, or `a-b` with operands 0-10). Image 160x60 jpg, Base64 (no data: prefix).
Kaptcha config: framework/config/CaptchaConfig.java (char captcha: 4 chars; math: 6-char space, KaptchaTextCreator,
no noise, ShadowGimpy).

### logout — POST /logout

`LogoutSuccessHandlerImpl` (framework/.../handle/LogoutSuccessHandlerImpl.java:40-53): deletes
`login_tokens:<uuid>`, async login record status `Logout` (`user.logout.success` = `退出成功`), responds via
renderString → HTTP 200 `{"msg":"退出成功","code":200}` (en-US: `The exit was successful`).

### getInfo — GET /getInfo (SysLoginController.java:70-90)

```java
ajax.put("user", user);                      // SysUser object (includes password hash — no @JsonIgnore!)
ajax.put("needChangePwd", PasswordPolicy.requiresChange(loginUser));
ajax.put("roles", roles);                    // Set<String> e.g. ["admin"]
ajax.put("permissions", permissions);        // Set<String> e.g. ["*:*:*"]
```
Also: if the cached permission set differs from the freshly computed one, it updates the cache (79-83).
Roles from `SysPermissionService.getRolePermission` (framework/.../SysPermissionService.java:36-49): admin user →
`{"admin"}`; else roleKeys from DB. Permissions from `getMenuPermission` (57-87): admin → `{"*:*:*"}`;
else union of role menu perms (normal-status roles only), or by-user perms when no roles.
Key order (computed §4): `msg, code, permissions, roles, needChangePwd, user`.
SysUser serialization: all fields (no @JsonIgnore on password — SysUser.java:73-75), `createTime/updateTime`
formatted `yyyy-MM-dd HH:mm:ss` via BaseEntity, `roles`/`dept` nested objects per entity annotations.

### getRouters — GET /getRouters (SysLoginController.java:97-103)

`AjaxResult.success(menuService.buildMenus(menus))` → `{"msg":"操作成功","code":200,"data":[RouterVo...]}`.
`RouterVo` (fastbee-service/fastbee-system-service/.../vo/RouterVo.java:11-57) — class-level
`@JsonInclude(JsonInclude.Include.NON_EMPTY)`: fields `name, path, hidden (boolean), redirect, component, query,
alwaysShow (Boolean), meta (MetaVo), children (List<RouterVo>)`; **empty/absent members are omitted** (NON_EMPTY
covers null strings, false booleans? — NON_EMPTY omits null and empty collections; primitive `hidden` is always
serialized as false/true; `alwaysShow` Boolean null omitted). MetaVo carries `title`, `icon`, `noCache`,
`link` (same NON_EMPTY pattern in RuoYi).

---

## 9. Redis

### RedisConfig — fastbee-framework/.../config/RedisConfig.java

- `RedisTemplate<Object,Object>`: key & hash-key serializer `StringRedisSerializer`; value & hash-value serializer
  `FastJson2JsonRedisSerializer` (lines 28-38).
- Value bytes = `JSON.toJSONString(t, JSONWriter.Feature.WriteClassName)` (FastJson2JsonRedisSerializer.java:34) —
  objects are stored with a leading `"@type":"com.fastbee...ClassName"` property; deserialize with
  `JSONReader.Feature.SupportAutoType` (line 46). Strings store as quoted JSON strings; Integers as plain numbers.
- `@EnableCaching` present but **no @Cacheable/@CachePut/@CacheEvict anywhere** (grep verified).
- Lua rate-limit script bean `limitScript` (42-68): incr with expire on first hit, returns current count.
- **No distributed locks in RedisCache** (no setIfAbsent/tryLock — grep verified).
- Publish: `RedisCache.publishPageMessage`-style `redisTemplate.convertAndSend(channel, message)`
  (fastbee-common/.../core/redis/RedisCache.java:706).

### RedisCache API (fastbee-common/.../core/redis/RedisCache.java)

`setCacheObject(key, value[, timeout, unit])`, `expire`, `getExpire`, `hasKey`, `getCacheObject`, plus typed helpers
(set/map/list/lock-free) — the replica only needs value-ops for the framework layer keys below.

### Key prefixes (CacheConstants.java:13-48) and usage/TTL

| Key | Purpose | TTL | Writer |
|---|---|---|---|
| `login_tokens:<uuid>` | LoginUser per session | 1440 min (token.expireTime), sliding +20min refresh; none if neverExpire | TokenService.java:236-257 |
| `login_userId:<userId>` | LoginUser by user id (multi-device "latest" view; BaseController.getLoginUser prefers it) | same as above | TokenService.java:239-256 |
| `captcha_codes:<uuid>` | captcha answer (String) | 2 min | CaptchaController.java:63,83 |
| `sys_config:<configKey>` | sys_config cache | none (explicit refresh/delete on CRUD) | system service SysConfigServiceImpl |
| `sys_dict:<dictType>` | dict-data cache | none | SysDictTypeServiceImpl |
| `repeat_submit:<url><authHeader>` | repeat-submit fingerprint `{url:{repeatParams,repeatTime}}` | @RepeatSubmit.interval ms (default 5000) | SameUrlDataInterceptor.java:66-83 |
| `rate_limit:<key...>` | rate limiter counters (Lua) | @RateLimiter.time s (default 60) | RateLimiterAspect.java:57-66 |
| `pwd_err_cnt:<username>` | password retry counter (Integer) | user.password.lockTime = 10 min | SysPasswordService.java:43-46,73 |

Other prefixes found in services (not framework layer): `login:bind:user:`, `login:social:user:`,
`login:error:msg:`, `wx:bind:user:` (fastbee-service/fastbee-iot-service/.../SocialLoginServiceImpl.java:69-75).

---

## 10. Static and auxiliary endpoints

- **Root** `/`: `SysIndexController.index()` `@RequestMapping("/")` — any HTTP method (PUT / → 200 **[live]**); returns
  a **plain String** (not JSON) built from i18n `index.welcome.message` = `欢迎使用{0}后台管理框架，当前版本：v{1}，请通过前端地址访问。`
  served with Content-Type `application/json;charset=utf-8` anyway (string body, StringHttpMessageConverter).
  **[live]** English: `Welcome to the fastbee backend management framework, the current version: v2.1.0, please access it through the front-end address.`
- **Static resources** (ResourcesConfig.java:36-46): `/profile/**` → `file:{RuoYiConfig.profile}/`
  (`application.yml:8`: profile = `/home/east/ws2026/FastBee/uploadPath`); `/swagger-ui/**` →
  `classpath:/META-INF/resources/webjars/springfox-swagger-ui/` with `CacheControl maxAge(5h) cachePublic()`.
  SecurityConfig also permitAll's `/*.html`, `/**/*.html`, `/**/*.css`, `/**/*.js` GETs.
- **Swagger** (springfox 3.0.3, `SwaggerConfig.java`): Docket OAS_30, enabled when `swagger.enabled` (dev: true),
  `pathMapping: /dev-api` used as host path mapping prefix. Only methods annotated `@ApiOperation` are scanned
  (SwaggerConfig.java:59). Endpoints: `/swagger-ui.html` + `/swagger-ui/**`, `/swagger-resources`
  (live returns `[{"name":"default","url":"/v3/api-docs","swaggerVersion":"3.0.3","location":"/v3/api-docs"}]` **[live]**),
  `/v3/api-docs` and `/v2/api-docs` (**require auth**; api-docs URIs also accept Admin-Token cookie — §1).
  `SwaggerController` (`fastbee-admin/.../tool/SwaggerController.java`) maps swagger-ui related routes if enabled.
  No knife4j dependency (pom verified).
- **Druid** (application.yml:75-83): `spring.datasource.druid.stat-view-servlet.enabled: true`, `url-pattern: /druid/*`,
  `loginUsername: fastbee`, `loginPassword: fastbee`. **[live]** `/druid/index.html` → 302 to `/druid/login.html`;
  login page 200 text/html. `DruidConfig` (framework/config/DruidConfig.java:20-59) adds a filter rewriting
  `/druid/js/common.js` to strip banner ads.
- **Actuator**: not configured in yml (no management section); **[live]** `GET /actuator` → 401-JSON body (HTTP 200),
  i.e. no actuator endpoints are exposed.
- **404/405**: unauthenticated → both produce the 401-JSON body (authorization precedes dispatch). Authenticated, a
  wrong method on an existing path → GlobalExceptionHandler `{"msg":"Request method 'POST' not supported","code":500}`
  HTTP 200 — proven live on a permitAll path: `POST /captchaImage` → exactly that body **[live]**. Unknown path with
  valid session → Boot default error JSON (not reproducible without login; source-derived).
- **OPTIONS**: handled by CorsFilter before security → preflight response as in §1, empty body **[live]**.
- **HEAD**: `HEAD /` → 200 with headers incl. Content-Length: 79 and empty body **[live]** (handled by the same
  `@RequestMapping("/")` via Spring's HttpHeadResponseWrapper).

---

## 11. File upload and download

- Upload path: `RuoYiConfig.profile` = `/home/east/ws2026/FastBee/uploadPath` (application.yml:8);
  `getUploadPath()` = `<profile>/upload`, `getAvatarPath()` = `<profile>/avatar`, `getDownloadPath()` =
  `<profile>/download/`, `getImportPath()` = `<profile>/import` (fastbee-common/.../config/RuoYiConfig.java:107-133).
- **POST /common/upload** (CommonController.java:82-103): multipart param `file`. Saved by
  `FileUploadUtils.upload(baseDir, file)` → filename `/{yyyy/MM/dd}/{uuid}.{ext}` with `Seq` suffix
  (FileUploadUtils.java:101-127: `FilenameUtils.getBaseName(original) + "_" + Seq.getId(...) + "." + ext`; path part
  `/profile/upload/...` computed by `getPathFileName` 143+). Returns:
  `{"msg":"操作成功","fileName":"/profile/upload/2026/12/20/<file>_<seq>.<ext>","code":200,"newFileName":"<seq>.<ext>","url":"http://<host>[:port]/profile/upload/...","originalFilename":"<original>"}`
  (key order per §4; url = `serverConfig.getUrl() + fileName`, ServerConfig.java:27-32 = scheme+host+port+contextPath).
- **POST /common/uploads**: same but `files` list; returns comma-joined `urls`, `fileNames`, `newFileNames`,
  `originalFilenames` (CommonController.java:109-141).
- Constraints: `DEFAULT_MAX_SIZE = 50MB` (FileUploadUtils.java:28) checked manually, plus container
  `spring.servlet.multipart.max-file-size: 10MB`, `max-request-size: 20MB` (application.yml:59-62). Allowed extensions
  (MimeTypeUtils.DEFAULT_ALLOWED_EXTENSION): `bmp,gif,jpg,jpeg,png,doc,docx,xls,xlsx,ppt,pptx,html,htm,txt,rar,zip,gz,bz2,mp4,avi,rmvb,pdf`.
  Violations raise FileSizeLimitExceededException/InvalidExtensionException → caught by the controller's
  `catch (Exception e)` → `AjaxResult.error(e.getMessage())` (HTTP 200 code 500; messages like
  i18n `upload.exceed.maxSize`).
- **Avatar POST /system/user/profile/avatar**: multipart param `avatarfile`, images only (IMAGE_EXTENSION),
  `FileUploadUtils.upload(getAvatarPath(), file, IMAGE_EXTENSION)`, updates sys_user.avatar; response
  `{"msg":"操作成功","imgUrl":"/profile/avatar/...","code":200}` (SysProfileController.java:155-173).
- **GET /common/download?fileName=&delete=**: serves `<profile>/download/<fileName>`; response
  `application/octet-stream`; filename rewritten to `<currentTimeMillis()><name-after-first-underscore>`;
  headers via `FileUtils.setAttachmentResponseHeader` (FileUtils.java:204-219):
  `Content-disposition: attachment; filename=<percentEncoded>;filename*=utf-8''<percentEncoded>`,
  `Access-Control-Expose-Headers: Content-Disposition,download-filename`, and `download-filename` header
  (percentEncode = URLEncoder UTF-8 with `+`→`%20`, lines 227-231). `checkAllowDownload` rejects names not matching
  `[a-zA-Z0-9_\-\\|\\.\u4e00-\u9fa5]+` (FILENAME_PATTERN, FileUtils.java:33) or containing directory traversal.
  **Errors are swallowed** (catch logs only, CommonController.java:72-75) → client gets empty 200 with the headers already set.
- **GET /common/download/resource?resource=**: strips `/profile` prefix (`StringUtils.substringAfter(resource,
  Constants.RESOURCE_PREFIX)`) and serves `<profile>/<rest>`; same headers (CommonController.java:146-171).
- **Excel export** (e.g. POST /system/user/export, SysUserController.java:65-73): `ExcelUtil.exportExcel(response,...)`
  sets `Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`, charset utf-8
  (ExcelUtil.java:532-538) and streams xlsx via `wb.write(response.getOutputStream())` (595-606); the
  attachment headers for excel exports go through the same setAttachmentResponseHeader in the download path.
- URL→file mapping for `/profile/**`: static handler maps `/profile/**` → `file:<profile>/` (ResourcesConfig.java:39-40),
  and it is permitAll (GET) in SecurityConfig.java:127.

---

## 12. Startup / lifecycle work (framework + admin modules)

Exhaustive scan for ApplicationRunner/CommandLineRunner/@PostConstruct/InitializingBean/ApplicationListener in
fastbee-framework + fastbee-admin:

- `PermitAllUrlProperties` implements `InitializingBean, ApplicationContextAware`
  (config/properties/PermitAllUrlProperties.java:27): after properties set, scans all handler methods to build the
  `@Anonymous` permitAll URL list consumed by SecurityConfig (must run before the security chain is built).
- `ShutdownManager` `@PreDestroy` (manager/ShutdownManager.java:18-22): shuts down AsyncManager's
  scheduled executor on context close.
- `AsyncManager` (manager/AsyncManager.java): singleton lazily pulling bean `scheduledExecutorService`
  (ThreadPoolConfig.java:48-62: core 50, daemon threads named `schedule-pool-%d`, CallerRunsPolicy) — executes
  oper-log/login-log inserts with a 10 ms delay.
- `ThreadPoolConfig` (framework/config/ThreadPoolConfig.java:32-43): `threadPoolTaskExecutor` core 50 / max 200 /
  queue 1000 / keepAlive 300s / CallerRunsPolicy.
- Boot's `spring.task.execution.pool` yml (application.yml:67-73: core 20, max 200, queue 3000) configures the
  default applicationTaskExecutor separately.
- `I18nConfig`, `CaptchaConfig`, `DruidConfig`, `FilterConfig`, `ResourcesConfig`, `SecurityConfig`, `SwaggerConfig`,
  `MybatisPlusConfig` (+ `idGenerator` snowflake bound to local NIC, and `MybatisPlusMetaObjectHandler`), `DataSourceConfig`
  — all plain `@Configuration` beans, no lifecycle work beyond creation.
- Everything else (MQTT broker, liteflow rule loading, quartz) lives in fastbee-server/protocol/plugs modules, not
  framework/admin (covered by nonhttp-surface.md).

---

## 13. Quirks easy to miss in a reimplementation

1. **HTTP status is 200 for all framework JSON errors** — 401/403/500 are body `code`s only, via `renderString`
   (ServletUtils.java:145) or @RestControllerAdvice. The single exception is the forced password-change filter block
   (JwtAuthenticationTokenFilter.java:41-44) which writes HTTP **403** with body
   `{"code":403,"needChangePwd":true,"msg":"请先修改出厂默认密码"}` and key order `code,msg` (raw string, not HashMap).
2. **AjaxResult is a HashMap** — JSON key order is hash-bucket order (`msg` before `code`; specific orders in §4),
   not insertion order. A Python replica must hard-code those orders per response type.
3. **404 for unknown paths is invisible when unauthenticated** — security returns the 401-JSON first **[live]**.
   The 405 message is Spring's English `Request method 'POST' not supported` with code 500 **[live]**.
4. **401 msg embeds the request URI**: `请求访问：{uri}，认证失败，无法访问系统资源` (AuthenticationEntryPointImpl.java:31).
5. **i18n locale**: token-less requests get **en-US** (SecurityUtils.getLanguage fallback, SecurityUtils.java:190-195),
   so even the table query msg differs by locale (`查询成功` / `The query succeeds`, messages_en_US.properties:113).
   `AjaxResult.success()`'s hardcoded `操作成功` never localizes.
6. **JwtFilter's password-policy gate** runs before authentication completion and can short-circuit with 403 (§8);
   it also silently persists a migrated `needChangePwd` flag back to Redis (JwtAuthenticationTokenFilter.java:36-38).
7. **`token.replace("Bearer ", "")`** strips every occurrence of the prefix anywhere in the header value
   (TokenService.java:350-354) — not just a leading prefix.
8. **Redis values carry `@type`** (fastjson2 WriteClassName/SupportAutoType) — a replica that stores plain JSON will
   not round-trip identically; anything reading Redis directly (other Java services) expects `@type`.
9. **Two parallel LoginUser caches** (`login_tokens:<uuid>` and `login_userId:<id>`); BaseController.getLoginUser
   reads the userId one (BaseController.java:189-198) — a replica must keep both in sync on refresh/logout-elsewhere.
10. **Sliding expiry**: token refreshes only when <20 min remain, on any authenticated request (TokenService.java:219-225).
11. **XSS filter entity-encodes JSON bodies** for `/system/*`, `/monitor/*`, `/tool/*` POST/PUT before Jackson sees
    them (FilterConfig.java:24-45, XssHttpServletRequestWrapper.java:48-99) — e.g. notice titles with `<` are stored
    escaped; `/system/notice` is excluded from filtering but `SysNotice.title` uses the `@Xss` validator instead.
12. **RepeatSubmit dedupe key includes the raw Authorization header** and body fingerprint; first request within
    interval stores, a same-body retry is rejected with HTTP 200 `{"msg":"不允许重复提交，请稍候再试","code":500}`
    (SameUrlDataInterceptor.java:63-84).
13. **getInfo leaks the BCrypt password hash** — `SysUser.password` has no @JsonIgnore (SysUser.java:73-75); the
    replica should reproduce the response shape but is safer to keep the field since the front-end never displays it
    (parity decision documented here).
14. **getRouters data uses NON_EMPTY inclusion** — absent `redirect`/`component`/`meta` keys are omitted, not null
    (RouterVo.java:11).
15. **PageHelper `reasonable` defaults true from the request layer** (PageDomain.java:34) even though yml doesn't set
    it; MP `PaginationInnerInterceptor.setOverflow(true)` (MybatisPlusConfig.java:46) mirrors it for MP pages. So
    `pageNum=9999` returns the last page, not empty data, on both paths.
16. **Two different pagination param families**: classic controllers read `pageNum/pageSize/orderByColumn/isAsc/reasonable`;
    MP `Page` parameter controllers read `current/size/ascs/descs` (SqlFilterArgumentResolver.java:56-59).
17. **Order-by whitelist regex** `[a-zA-Z0-9_ ,\.]+` + 500-char cap with Chinese error messages
    (SqlUtil.java:16-42); invalid input → HTTP 200 code 500, not 400.
18. **Druid stat-view servlet with credentials fastbee/fastbee** (application.yml:78-83) and 302 to login.html **[live]**;
    permitAll'd in SecurityConfig — replica must expose or intentionally drop this (path parity requirement).
19. **Swagger api-docs are authenticated** despite `/swagger-ui.html` being permitAll; the Admin-Token cookie fallback
    exists solely for that path (TokenService.java:341-348).
20. **CORS**: `allowCredentials(true)` + `allowedOriginPattern("*")` → responses echo Origin; max-age 1800;
    CorsFilter is registered *before* the JWT filter so preflight never needs a token (ResourcesConfig.java:63-81,
    SecurityConfig.java:137-138).
21. **SysIndexController maps `/` for ALL methods** and returns a non-JSON string body with a JSON content type
    (SysIndexController.java:25-29, **[live]**).
22. **`/auth/**/**`** is a sloppy Ant pattern (SecurityConfig.java:118) — treat as `/auth/**`.
23. **Async log writes**: sys_oper_log/sys_logininfor inserts go through a 10ms-delayed single-thread-pool schedule
    (AsyncManager.java:43-46) — under load, ordering is not guaranteed; replica can write directly but should keep
    the same columns (§2 LogAspect list).
24. **MessageUtils vs hardcoded strings**: entry-point/logout/query.success messages are i18n'd; AjaxResult defaults
    (`操作成功`/`操作失败`), validation messages, and DataScope/RateLimiter messages are hardcoded Chinese — a
    replica must localize exactly where the Java code does.
25. **`getDataTable` msg is localized but `TableDataInfo.build()`'s `"查询成功"` is not** (BaseController.java:91 vs
    TableDataInfo.java:55) — the same endpoint family can emit either depending on which constructor the controller used.
26. **Excel export endpoints return void and swallow errors** (ExcelUtil.java:595-606 logs only) — a failure yields a
    truncated/empty 200 xlsx response, not an error body.
