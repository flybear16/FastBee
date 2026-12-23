# FastBee Java backend — data-access & JSON-serialization anatomy

Facts that decide how to build the Java→Python transpiler for the 1:1 FastAPI replica.
Source tree: `springboot/` (Java 8, Spring Boot 2.5.15, MyBatis, MyBatis-Plus, dynamic-datasource, PageHelper).
All counts computed by scripts under `/tmp/fb_analyze/` (tag parser, OGNL normalizer, MP receiver analysis, field census); every number is measured, not estimated.

## 1. Mapper XML

**Files and statements.** 53 files, 499 statements: 248 `<select>`, 63 `<insert>`, 69 `<update>`, 119 `<delete>`.
Per module:

| module | files | statements |
|---|---|---|
| fastbee-service/fastbee-iot-service | 26 | 290 |
| fastbee-service/fastbee-system-service | 19 | 136 |
| fastbee-plugs/fastbee-generator | 2 | 18 |
| fastbee-plugs/fastbee-quartz | 2 | 14 |
| fastbee-server/sip-server | 4 | 41 |

Two files parse but contain 0 statements (`AppLanguageMapper.xml`, `AppPreferencesMapper.xml` — comment stubs; those mappers are pure MyBatis-Plus).
Largest file: `DeviceMapper.xml` (38 statements). `#{}` placeholders total 2491.

**Tag census** (open tags across all 53 files): `if` 2565, `result` 944, `include` 118, `trim` 97, `where` 75, `foreach` 106, `set` 13, `resultMap` 78, `id` 20, `sql` 52, `choose`/`when`/`otherwise` 2 each, `association` 1, `collection` 2. **Not used at all:** `<bind>`, `<selectKey>`, `<databaseId>`/`databaseIdProvider`, `<cache>`, `<typeAlias>`.

**OGNL `test` shapes** (2563 `if`/`when` tests, normalized by variable-name abstraction):

| shape | count | examples |
|---|---|---|
| `x != null` | 1450 | `GenTableColumnMapper.xml:66` `test='sort != null'` |
| `x != null and x != ''` | 986 | `GenTableColumnMapper.xml:51` `test="columnName != null and columnName != ''"` |
| `x != null and x != 0` | 51 | `SysJobLogMapper.xml:73` `test='jobLogId != null and jobLogId != 0'` |
| 4-clause time range | 13 | `DeviceLogMapper.xml:48` `test="beginTime != null and beginTime != '' and endTime != null and endTime != ''"` |
| `1==1` (always true, for WHERE) | 10 | `DeviceJobMapper.xml:65` `test='1==1'` |
| `x != null and x != 0` (no space variants) | ~24 | `DeviceJobMapper.xml:136` `test='productId != null and productId!=0'` |
| `x == null` | 6 | `IotDbLogMapper.xml:149` `test='device.logType == null'` |
| bare boolean property | 3 | `ProductMapper.xml:53` `test='includeSystem'`, `SysDeptMapper.xml:55` `test='deptCheckStrictly'` |
| `params.<k> != null and params.<k> != ''` | 24 | `GenTableMapper.xml:70` `test="params.beginTime != null and params.beginTime != ''"` |
| OR / equality-to-literal | 4 | `DeviceMapper.xml:328` `test='userId == null || userId == 0'`, `ThingsModelMapper.xml:87` `test='type!=null and type==4'`, `DeviceMapper.xml:576` `test='hasSub != null and hasSub == 2'` |
| list size (property form) | 2 | `TDDeviceLogMapper.xml:187` / `IotDbLogMapper.xml:191` `test="device.identityList != null and device.identityList.size > 0"` |

Zero occurrences of `''.equals(x)`, of `list.size() > 0` (method-call form), and of `instanceof`. `params.*` keys used: `beginTime`/`endTime` (20 each), `beginActiveTime`/`endActiveTime` (8 each). Whitespace variants of the same shape are common (`x !=null`, `x !=''`) — the transpiler's OGNL normalizer must be whitespace-insensitive.

**`${}` raw substitutions: 46 total**, every site:

- `${database}` ×16 — TDengine/IoTDB db name: `TDDeviceLogMapper.xml:43,47,61,81,98,103,111,118,126,133,145,157,179,202`, `IotDbLogMapper.xml:43,47`
- `${device.serialNumber}` ×4, `${device.identify}` ×3, `${device.beginTime}`/`${device.endTime}` ×3+3, `${identify}` ×1, `${dataCenterParam.*}` ×3, `${data.serialNumber}` ×1, `${serialNumber}` ×1 — TDengine child-table names and time bounds: `IotDbLogMapper.xml:123-212`, `TDDeviceLogMapper.xml:61,81,98`
- `${params.dataScope}` ×5 — `SysUserMapper.xml:89,106,124`, `SysRoleMapper.xml:55`, `SysDeptMapper.xml:46`
- `${tableName}` ×3, `${idColumn}`, `${nameColumn}` — `SysTranslateMapper.xml:14,34,43` (dynamic per-product translation tables)
- `${checkTimeCondition}` ×1 — `SipDeviceMapper.xml:200` (a WHERE fragment passed as `@Param("checkTimeCondition")` String from Java)

**`<foreach>` attributes:** `collection` 106 (`array` 68, `list` 17, `sourceClientList` 4, `sysUserIds` 2, `device.identityList` 2, `depts` 2, and 1 each: `userIds`, `sceneIdList`, `ids`, `identityList`, `identifyList`, `deviceNumbers`, `deviceIds`, `data.list`, `businessTypes`), `item` 106, `separator` 106 (`","` 102, `" "` 2 — the TDengine multi-statement batch, `TDDeviceLogMapper.xml:83`), `open`/`close` 90, `index` 16. `array` dominates because delete-by-ids methods take Java varargs arrays (`Long... ids`) without `@Param`, which MyBatis binds as `array`/`list`.

**`<sql id>`/`<include refid>`:** 52 `<sql>` fragments, 118 `<include>`s. Naming: `selectXxxVo` (full column list + joins, e.g. `SysUserMapper.xml:51-61` `selectUserVo`, included by `selectUserByUserName:128` and `selectUserById:133`), plus `Base_Column_List` and `productMetadataColumns`. `refid` values are always plain ids in the same namespace (no `namespace.refid` cross-file includes).

**`<resultMap>`:** 78 maps, 944 `<result>`, 20 `<id>`. Two composite maps:
- `SysUserMapper.xml:7-30` `SysUserResult` — `<association property="dept" javaType="SysDept" resultMap="deptResult">` (line 28, the single association) and `<collection property="roles" javaType="java.util.List" resultMap="RoleResult">` (line 29). Nested maps `deptResult:32-40`, `RoleResult:42-49` reuse join-aliased columns (`dept_status`, `role_status`).
- `IotDbLogMapper.xml` maps columns with dotted IoTDB paths (`column="root.ln.device_log.serial_number"`).
All other maps are flat column→property. `autoMappingBehavior=FULL` and `mapUnderscoreToCamelCase=true` (`mybatis-config.xml`) mean many selects rely on implicit mapping even where a resultMap exists.

**ID generation:** 0 `<selectKey>`; 34 `<insert>` use `useGeneratedKeys="true" keyProperty="..."` (e.g. `insertUser` → `keyProperty="userId"`, `SysUserMapper.xml:149`; `insertDevice` → `deviceId`, `DeviceMapper.xml:358`). Three TDengine/IoTDB saves set `useGeneratedKeys="false"` (`TDDeviceLogMapper.xml:60,80`, `IotDbLogMapper.xml:51`, plus `SceneScriptMapper.xml:96`, `ScriptMapper.xml:85`).

**databaseId:** none — no multi-db branches in XML; dialect differences live in separate mappers per TSDB instead.

**Naming and callers:** statement ids are `selectXxxList` / `selectXxxByYyy` / `insertXxx` / `updateXxx` / `deleteXxxById` / `checkXxxUnique` / `batchXxx`; the Java mapper interface method name matches the id exactly (namespace = interface FQN). 51 mapper interfaces; 109 `@Param("...")` occurrences total. Multi-param methods always use explicit `@Param` (e.g. `TDDeviceLogMapper.java:47` `saveBatch(@Param("database") String database, @Param("data") TdLogDto data)`); unannotated varargs arrays bind as `array`.

## 2. MyBatis-Plus

**Mappers extending BaseMapper:** exactly 6, all via the local `BaseMapperX<T> extends BaseMapper<T>` (`fastbee-common/.../mybatis/mapper/BaseMapperX.java:23`): `AppPreferencesMapper`, `SysClientMapper`, `SysTranslateMapper`, `AppLanguageMapper`, `GenTableMapper`, `GenTableColumnMapper`. The other 45 are plain MyBatis interfaces.

**IService/ServiceImpl:** 3 classes extend MP `ServiceImpl` — `AppPreferencesServiceImpl`, `AppLanguageServiceImpl`, `SysClientServiceImpl`. Everything else is hand-written services over plain mappers.

**Wrapper usage** (calls on wrapper-typed receivers, whole repo): `.eq` 22 (20 of them the **conditional overload** `lqw.eq(query.getId() != null, SysClient::getId, query.getId())`, `SysClientServiceImpl.java:76-89`, `AppPreferencesServiceImpl.java:169-171`), `.between` 3 (`SysClientServiceImpl.java:96`, `AppPreferencesServiceImpl.java:175`, `AppLanguageServiceImpl.java:64`), `.in` 1 (`AppPreferencesServiceImpl.java:118`), `.like` 1 conditional (`AppLanguageServiceImpl.java:60`). **Not used anywhere:** ne/gt/ge/lt/le/orderByDesc/orderByAsc on real receivers, `.set`/UpdateWrapper, `.last`, `.apply`, nested lambdas, groupBy, select-projection. The framework helpers `QueryWrapperX`/`LambdaQueryWrapperX` (with `xxxIfPresent` methods, `fastbee-framework/.../mybatis/QueryWrapperX.java`) are defined but unused by production services; the services build plain `Wrappers.lambdaQuery()`. Lambda column refs use method handles (`SysClient::getClientKey`), so the transpiler needs entity-field→column mapping from `@TableName/@TableId` plus camelCase→snake_case.

**BaseMapper/IService method calls** (in MP-importing files): `insert` 5, `updateById` 4, `delete` 3, `saveBatch` (via `Db.saveBatch` inside `BaseMapperX.insertBatch`, `BaseMapperX.java:90-102`) 3, `selectPage` 3 (`new Page<>(pageNum, pageSize)` from entity getters), `save` 2, `selectList` 2, `selectById` 2, `selectOne` 1, `deleteById` 1, `page` 1, `updateBatchById` 1, `insertBatch` (custom XML foreach statements in `EventLogMapper.xml:102`, `FunctionLogMapper.xml:102`, `ThingsModelMapper.xml:344`, `SceneDeviceMapper.xml:116`, `ProductAuthorizeMapper.xml`, `GenTableColumnMapper.xml:127`) — the name is shared between custom XML batch inserts and the MP default method, distinguishable by mapper type.

**Entity annotations:** `@TableName` 4 (`GenTable.java:23` `"gen_table"`, `AppLanguage.java:22`, `AppPreferences.java:24`, `SysClient.java:22`), `@TableId` 4 (2 with `type = IdType.AUTO`), `@TableField` 19 — **every one is `@TableField(exist = false)`** marking non-column fields (query/page helpers on `BaseEntity:27,103,106,112`, `SysUser:119,122`, `SysDictType:52-60`, `SysMenu:98-107`, `SysDictData:74-83`, `PageEntity:25,29,57`, `GenTable:141`), `@TableLogic` 2 (`BaseDO.java:40` `private Boolean delFlag`, `SysClient.java:61`). `@FieldStrategy`, `@EnumValue`, `@KeySequence`, `@Version`, `@InterceptorIgnore`: 0. Global db-config: `id-type: AUTO`, `logic-delete-value: 1`, `logic-not-delete-value: 0` (`application.yml:106-110`).

**Custom type handlers / enum mappings:** none. The one enum in responses (`ClientType`) is a plain enum serialized by name; `RedisKeyDefine` uses `@JsonValue` (2) but is Redis-only.

**Null handling on insert/update:** XML statements include a column only when its `<if>` passes (the `x != null and x != ''` idiom), so null/empty fields are omitted and DB defaults apply — e.g. `insertUser` builds `insert into sys_user(<if>...col,</if> create_time) values(<if>...val,</if> current_timestamp)` (`SysUserMapper.xml:149-179`). MP inserts/updates use the default NOT_NULL field strategy, and `MybatisPlusMetaObjectHandler` (`fastbee-framework/.../MybatisPlusMetaObjectHandler.java:22-39`) auto-fills `createTime`/`updateTime`/`createBy`/`updateBy`/`deleteFlag("1")` on insert and `updateBy`/`updateTime` on update — the Python port must reproduce both the omission semantics and the audit fill.

## 3. Domain classes

**Counts:** 84 classes under `/domain/` packages (fastbee-common 24, iot-service 26, system-service 20, framework 6, plugs 4, sip 4); 9 more under `/vo/`,`/dto/`; the response entities for system tables live in `fastbee-common/core/domain/entity/` (`SysUser`, `SysDept`, `SysRole`, `SysMenu`, `SysDictType`, `SysDictData`, `SysConfig`...).

**Base classes:** `BaseEntity` (43 domain classes extend it; 44 repo-wide) fields — `searchValue` (`@JsonIgnore`, `@TableField(exist=false)`), `createBy`, `createTime` (`@JsonFormat(pattern="yyyy-MM-dd HH:mm:ss")`), `updateBy`, `updateTime` (same format), `remark`, `pageNum`/`pageSize` (`@TableField(exist=false)`, with `getPageNum()` defaulting 1 and `getPageSize()` defaulting `Integer.MAX_VALUE`), `params Map<String,Object>` (`@JsonInclude(JsonInclude.Include.NON_EMPTY)`, `@TableField(exist=false)`, getter lazily returns empty map — `BaseEntity.java:21-115`). `PageEntity` (2 subclasses) adds `@JsonProperty(access = WRITE_ONLY)` pageNum/pageSize (serialized responses omit them, deserialization accepts them — `PageEntity.java:24,28`). `BaseDO` (1) is the MP base with `@TableLogic delFlag`. `AjaxResult extends HashMap<String,Object>` with constant keys `code`/`msg`/`data` (`AjaxResult.java:13-24`).

**Lombok:** `@Data` on 27 classes, `@EqualsAndHashCode` 13 (`callSuper = true` on entity classes), `@Accessors` 1. The legacy RuoYi-style domain classes (SysUser, Device, Product...) have **explicit getters/setters**, no Lombok — Jackson property order follows source declaration order there.

**Jackson annotations (repo-wide):** `@JsonFormat` 42 — all field-level; patterns: `yyyy-MM-dd HH:mm:ss` ×19 in domain (+2 in BaseEntity), `yyyy-MM-dd` ×6 (e.g. `Device.activeTime`, `Device.java:115`), and one with explicit `shape = STRING, timezone = "GMT+8"` (`DeviceLog.java:34`). `@JsonInclude` 8 (Product ×6 `NON_NULL` per-field on mqttAccount/mqttPassword/mqttSecret..., `RouterVo.java:11` and `TreeSelect.java:26` class-level `NON_EMPTY`), `@JsonProperty` 9 (2 WRITE_ONLY in PageEntity; 7 renames in sip `GB28181Device.java` — `"DeviceID"`, `"DeviceName"`, `"Manufacturer"`, `"Model"`, `"Firmware"`, `"Channel"`, `"SN"`), `@JsonIgnore` 5 (BaseEntity.searchValue + others), `@JsonSerialize` 1 (the `@Sensitive` meta-annotation, `Sensitive.java:20` — `@Sensitive` itself is applied nowhere), `@JsonValue` 2 (RedisKeyDefine enum). All annotations are per-field except the two class-level `@JsonInclude(NON_EMPTY)`.

**Field type census** (865 non-static fields in /domain/ classes): `String` 490, `Long` 145, `Integer` 129, `Date` 26, `List<X>` 16, `double` 12, `BigDecimal` 8, `boolean` 7, `Boolean` 4, `Long[]` 4, `int` 3, `LocalDateTime` 2, `Map` 2, `Set` 2, `String[]` 1, `Integer[]` 1, plus ~10 nested object types (`SysDept dept`, `List<SysRole> roles` on SysUser, `GenTableColumn` lists on GenTable, monitor `Cpu/Mem/Jvm/Sys`), 1 enum (`ClientType`).

**Date serialization rules:** a `Date`/`LocalDateTime` field serializes as `"yyyy-MM-dd HH:mm:ss"` when the field (or inherited BaseEntity field) carries `@JsonFormat`; as `"yyyy-MM-dd"` for the 6 day-precision fields; otherwise **as epoch millis**. Unformatted epoch-millis fields in HTTP-reachable classes: `SysUser.loginDate` (no `@JsonFormat` — list rows return a number), `SysJobLog.startTime/stopTime`, `DataResult.ts`, and `Protocol.createTime/updateTime` — which **shadow** the BaseEntity fields with unannotated redeclarations (`Protocol.java:37`). Global config touches only timezone (`ApplicationConfig.java:25` sets JVM default); there is **no** global date format.

**Nulls and empty collections are serialized** (no global NON_NULL): a null String renders `"key": null`, empty list as `[]`. The only omissions are the annotated ones above (`params` map omitted when empty via NON_EMPTY, RouterVo/TreeSelect omit empty/`null`, Product omits `null` mqtt fields).

**Property renaming:** JSON property names equal camelCase field names everywhere except `GB28181Device` (SIP hooks) and the two WRITE_ONLY page fields.

## 4. Pagination and sorting

**PageHelper path (42 `startPage()` call sites):** `BaseController.startPage()` → `PageUtils.startPage()` (`PageUtils.java:20-27`): reads query params `pageNum` (default 1), `pageSize` (default **10**), `orderByColumn`, `isAsc`, `reasonable` via `TableSupport.buildPageRequest()` (`TableSupport.java:44-48`); builds `orderBy = SqlUtil.escapeOrderBySql(pageDomain.getOrderBy())` where `getOrderBy()` = `StringUtils.toUnderScoreCase(orderByColumn) + " " + isAsc` (`PageDomain.java:46-53`) — camelCase sort column converted to snake_case here; then `PageHelper.startPage(pageNum, pageSize, orderBy).setReasonable(reasonable)`.

- `reasonable`: **not** set in application.yml; but `PageDomain.reasonable` field defaults to `true` and `getReasonable()` returns TRUE when the request param is absent (`PageDomain.java:34,165-172`) — so out-of-range pageNum clamps to the last page by default, overriding PageHelper's built-in false.
- `supportMethodsArguments: true`, `params: count=countSql`, `helperDialect: mysql` (`application.yml:113-116`).
- Injection guard: `SqlUtil.escapeOrderBySql` (`SqlUtil.java:31-42`) throws unless the value matches `[a-zA-Z0-9_ ,.]+` (`SQL_PATTERN`, line 21) and length ≤ 500; allows multiple comma-separated columns. `isAsc` normalizes `ascending`/`descending` → `asc`/`desc` (`PageDomain.java:148-163,89`).
- Response build: `getDataTable(list)` wraps `rows=list`, `total=new PageInfo(list).getTotal()` → `TableDataInfo{total:long, rows:List, code:int(200), msg:"查询成功"}` — `BaseController.java:87-95`, `TableDataInfo.java`. `msg` comes from `MessageUtils.message("query.success")` → i18n bundle (`messages.properties:113` `query.success=查询成功`), so the value **changes with Accept-Language** (`messages_en_US.properties` exists).
- `startOrderBy()` (BaseController.java:65-73) is a second, rarer path using `PageHelper.orderBy(...)`.

**MyBatis-Plus path:** 3 `baseMapper.selectPage(new Page<>(pageNum, pageSize), wrapper)` calls (`SysClientServiceImpl.java:69`, `AppPreferencesServiceImpl.java:42`, `AppLanguageServiceImpl.java:50`) where pageNum/pageSize come from the request-bound entity (BaseEntity defaults: 1 / `Integer.MAX_VALUE` = "all rows"). `MybatisPlusConfig` registers `AutoPaginationInnerInterceptor` with `setOverflow(true)` (reasonable-hike) and a `SqlFilterArgumentResolver` that resolves a controller `Page` parameter from **`current`, `size`, `ascs`, `descs`** GET params with keyword-blocklist injection filter (`SqlFilterArgumentResolver.java:56-75`). `PageDomain.build()` (PageDomain.java:58-70) also produces MP `Page` with `OrderItem`s for PageDomain-based queries. Responses: `TableDataInfo.build(IPage)` or `AjaxResult(code,msg,data,total)`.

## 5. Data scope

`@DataScope` on exactly 5 methods: `SysUserServiceImpl.java:74,97,110` (`deptAlias="d", userAlias="u"`), `SysRoleServiceImpl.java:55` (`deptAlias="d"`), `SysDeptServiceImpl.java:47` (`deptAlias="d"`).

End to end for `GET /system/user/list`:
1. `SysUserController.list` (`SysUserController.java:56-63`) calls `startPage()` then `userService.selectUserList(user)`.
2. `selectUserList` is annotated `@DataScope(deptAlias="d", userAlias="u")` (`SysUserServiceImpl.java:74`); the `DataScopeAspect.doBefore` (`DataScopeAspect.java:59-64`) first **clears** `params.dataScope` (anti-injection, line 175-183), then for the non-admin current user iterates `user.getRoles()`: a role counts only if enabled (`status` normal), its permissions contain the annotation's `permission()` or the PermissionContextHolder permission, and each `dataScope` value is handled once (conditions dedupe, line 106-113).
3. Generated fragments (exact `StringUtils.format` templates, `DataScopeAspect.java:114-159`):
   - `"1"` (all data): resets `sqlString` to empty and `break`s — no filter.
   - `"2"` (custom): ` OR d.dept_id IN ( SELECT dept_id FROM sys_role_dept WHERE role_id = {roleId} ) ` — or `role_id in ({ids joined by ","})` when >1 custom roles (line 125-130).
   - `"3"` (dept): ` OR d.dept_id = {user.deptId} `.
   - `"4"` (dept+children): ` OR d.dept_id IN ( SELECT dept_id FROM sys_dept WHERE dept_id = {deptId} or find_in_set( {deptId} , ancestors ) )`.
   - `"5"` (self): with userAlias ` OR u.user_id = {userId} `, else ` OR d.dept_id = 0 `.
   - No matching role at all → ` OR d.dept_id = 0 ` (line 156-159).
4. Final value stored: `params.dataScope = " AND (" + sqlString.substring(4) + ")"` (line 167) — i.e. leading ` OR ` trimmed, wrapped as one `AND (...)`.
5. Mapper XML splices it raw: `SysUserMapper.xml:89` `<if test="deptId != null and deptId != 0">...find_in_set(#{deptId}, ancestors)...</if>` then bare `<!-- 数据范围过滤 --> ${params.dataScope}`. Same in `SysUserMapper.xml:106,124` (allocated/unallocated lists), `SysRoleMapper.xml:55`, `SysDeptMapper.xml:46`.
6. Admin (`userId == 1`, `SysUser.isAdmin`) skips the aspect entirely (`DataScopeAspect.java:74`).

## 6. Transactions, caching, datasources, batch

- **`@Transactional` ×46**, almost all `rollbackFor = Exception.class` (one bare `@Transactional`, `SysDictTypeServiceImpl.java:199`). Concentrations: `SceneServiceImpl` ×4, `ScriptServiceImpl` ×4, `SysJobServiceImpl` ×4, `GroupServiceImpl` ×2 — all multi-table write sequences (scene→sceneDevice→script, job→quartz, role→roleMenu/roleDept, user→userRole/userPost). Python port needs the same all-or-nothing boundaries.
- **Spring cache annotations: 0** (`@Cacheable/@CachePut/@CacheEvict` unused). Caching is hand-rolled Redis via `RedisCache` (dict data in `DictUtils`, config in `SysConfigServiceImpl`, login tokens, captcha) — behavior lives outside the data layer but keys matter for parity of effects, not responses.
- **`@DS` ×7**: `@DS("taos")` (`TdengineLogServiceImpl.java:29`), `@DS("influx")` (`InfluxLogService.java:38`), `@DS("iotdb")` (`IotDbLogService.java:24`), dynamic `@DS("#genTable.dataName")`/`@DS("#dataName")` (`GenTableServiceImpl.java:106,169,285` — datasource chosen per-request from a method argument), `@DS("")` (`GenTableMapper.java:87`). yml registers `master` (MySQL, `application-dev.yml:18-32`) and `taos` (TAOS-RS, `:33-40`, `enabled: false`); `slave` commented out. influx/iotdb datasources are code-registered. The three TSDB services issue no SQL when disabled — they branch to the taos implementation by config (`DataCenterServiceImpl` picks the active one).
- **Batch inserts:** MySQL shape is multi-row `INSERT ... VALUES <foreach separator=",">` — e.g. `EventLogMapper.xml:102-109` `insertBatch`, `FunctionLogMapper.xml:102-109`, `ThingsModelMapper.xml:344` `insertBatchThingsModel`, `GenTableColumnMapper.xml:127` `batchInsert` (with `COALESCE(#{item.isPk},'1')` defaults), `SysUserRoleMapper`/`SysUserPostMapper` `batchUserRole`-style, `SceneDeviceMapper.xml:116` `insertSceneDeviceList`. TDengine shape differs: N separate `insert into ${database}.device_${serialNumber} using device_log tags (...) values (...)` statements joined with `separator=" "` (`TDDeviceLogMapper.xml:80-89`). MP `Db.saveBatch` (via `BaseMapperX.insertBatch`, JDBC batch of 1000) backs `DeviceServiceImpl:361`/`EventLogServiceImpl:66`-style list writes where the mapper extends BaseMapperX.

## 7. Worked example: SysUser list/get/add

- **Controller** `fastbee-admin/.../system/SysUserController.java`:
  - `list` (`:56-63`): `@PreAuthorize("@ss.hasPermi('system:user:list')")`, `@GetMapping("/list")`, query-string binds to `SysUser` (no `@RequestBody`, no validation on GET), `startPage()` → `userService.selectUserList(user)` → `getDataTable(list)`.
  - `getInfo` (`:97-150`): `@GetMapping({"/", "/{userId}"})`, builds an `AjaxResult` and `put`s `data` (SysUser), `postIds`, `roleIds`, `roles` (filtered for non-admin), `posts`; visitor role → `AjaxResult.error(403, "游客无权限访问用户信息！")`.
  - `add` (`:155-177`): `@Validated @RequestBody SysUser` (SysUser declares **no** constraint annotations, so validation is a no-op), uniqueness checks in service, `setCreateBy(getUsername())`, `encryptPassword`, `toAjax(rows)`.
- **Service** `SysUserServiceImpl.selectUserList` (`:74-85`): `@DataScope(deptAlias="d", userAlias="u")`; non-admin forces `user.setDeptId(currentDeptId); user.setUserId(currentUserId)` before querying (tenant self-scope) — admin gets the plain list.
- **Mapper XML** `SysUserMapper.xml:63-90`: explicit column list `select u.user_id, ... d.dept_name, d.leader from sys_user u left join sys_dept d on u.dept_id = d.dept_id where u.del_flag = '0'`, `<if>` filters: `userId != null and userId != 0`, `userName like concat('%', #{userName}, '%')`, `status`, `phonenumber like`, `date_format(u.create_time,'%Y%m%d') >= date_format(#{params.beginTime},'%Y%m%d')`, dept subtree `find_in_set(#{deptId}, ancestors)`, then `${params.dataScope}`.
- **JSON produced:**
  - list: `{"total": <long>, "rows": [ ... ], "code": 200, "msg": "查询成功"}`; row keys: `userId, deptId, userName, nickName, email, avatar, phonenumber, sex, status, delFlag, loginIp, loginDate` (**epoch-millis number** — no `@JsonFormat` on `SysUser.loginDate`), `createBy, createTime ("yyyy-MM-dd HH:mm:ss"), updateBy, updateTime, remark, dept{deptId, parentId(null), deptName, ancestors(null), orderNum(null), leader, status, createBy(null)...}` (only `dept_name`/`leader`/`dept_status` were selected; nulls serialize), `language, timeZone, searchValue(omitted @JsonIgnore), params(omitted when empty), pageNum, pageSize, roleId, roles([]), roleIds(null), postIds(null)`.
  - get: same keys under `data` plus `roles[...]` (role objects with `roleId, roleName, roleKey, roleSort, dataScope, status` + BaseEntity fields), top-level `postIds`, `roleIds`, `roles`, `posts`; key order is HashMap order (`AjaxResult extends HashMap`) — insertion-ordered-ish but not guaranteed byte-stable.

## 8. Streaming / non-JSON endpoints

- **Excel export** — Apache POI, streaming **SXSSFWorkbook** (.xlsx) behind `ExcelUtil` (`fastbee-common/.../utils/poi/ExcelUtil.java`; `exportExcel(response,...)` sets `Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet` at `:534`). **32** `exportExcel(response, ...)` call sites and **9** `importTemplateExcel` sites across controllers (users, roles, depts, dicts, configs, posts, notices, oper/login logs, products, devices, things models, scenes, news...). Columns come from `@Excel` annotations (475 occurrences: `name`, `sort`, `width`, `cellType`, `dateFormat`, `readConverterExp`, `targetAttr`, `type=IMPORT/EXPORT/ALL`) and `@Excels` (1, nested-object columns on `SysUser.dept`). Value→label conversion uses `readConverterExp` maps like `"0=男,1=女,2=未知"` (`SysUser.java`) — **87 `readConverterExp` usages**; the `dictType` code path in ExcelUtil (`:446-457`) exists but **no `@Excel(dictType=...)` annotation is used anywhere**, so dictionary-table lookups are not needed for export parity; dict labels are however language-aware (`getDictLabel_zh_CN/_en_US`, `DictUtils.java:125-129`, driven by `SecurityUtils.getLanguage()`).
- **File download:** `CommonController.fileDownload` (`fastbee-admin/.../common/CommonController.java:51-76`) and `resourceDownload` (`:146-171`) — `application/octet-stream` + `Content-Disposition` attachment, bytes from local disk (`RuoYiConfig` profile/download path).
- **File upload:** `CommonController.uploadFile` (`:82-103`) / `uploads` (`:109-141`) return JSON `{code,msg,url,fileName,newFileName,originalFilename}` (multi variants joined with `","`); avatar upload `SysProfileController.avatar` (`:155-173`) takes `@RequestParam("avatarfile")`; `ToolController:416` and `SysTranslateController:43` accept MultipartFile.
- **Images:** `CaptchaController.getCode` (`:50-95`) does **not** return raw bytes — it renders kaptcha to JPEG in memory (`ImageIO.write(image,"jpg",os)`) and returns JSON `{code, msg, uuid, img:<base64>}`.
- **Zip:** `ToolController` batch code generation streams `fastbee.zip` via `ZipOutputStream` (`fastbee-open-api/.../ToolController.java:488-510`, header `Content-Disposition: attachment; filename="fastbee.zip"`).
- **SSE / text/event-stream / WebSocket-as-HTTP:** none (`SseEmitter`/`StreamingResponseBody`/`text/event-stream` = 0 matches). Real-time traffic is MQTT/websocket outside the HTTP API.
- Media hooks (`ZmlHookController`, 13 endpoints) declare `produces = "application/json;charset=UTF-8"` — plain JSON, but the explicit charset is part of the Content-Type header.

## 9. SQL dialect features to keep identical

- `NOW()` ×6 (e.g. `DeviceMapper.xml:596` `d.update_time = now()`); `current_timestamp` literal in `insertUser` (`SysUserMapper.xml:177`); TDengine bare `now` keyword (`TDDeviceLogMapper.xml:66`).
- `date_format(col,'%Y%m%d')` / `'%y%m%d'` range comparisons ×40 — two format variants for the same begin/end idiom (`GenTableMapper.xml:71` uses `%y%m%d`, `SysUserMapper.xml:80` uses `%Y%m%d`) — must be reproduced per-statement, not normalized.
- `find_in_set` ×3 (dept subtree, `SysDeptMapper.xml:78,82`; `SysUserMapper.xml:86`), `concat('%', #{x}, '%')` LIKE ×88, `concat` total ×96, `ifnull` ×4, `coalesce` ×15, `case when` ×15, `count(distinct concat(a,'|',b))` device/tenant counting (`DeviceMapper.xml:300,310`), subquery-in-select scalar columns (`DeviceMapper.xml:296-316`), `HAVING count(identifier) > 1` (`ProductMapper.xml:212`), `select distinct` ×15, `IN (subquery)` ×7.
- `ON DUPLICATE KEY UPDATE` ×1 — `SysTranslateMapper.xml:27` (upsert into per-product `${tableName}`).
- `LIMIT` ×17: literal `limit 1` uniqueness checks (`SysUserMapper.xml:138`), `limit #{total}` (`DeviceLogMapper.xml:51`), TDengine `limit #{page.pageSize} offset #{page.pageNum}` (`IotDbLogMapper.xml:156`).
- Backticks ×10 (reserved-word columns): `` s.`enable` `` (`SceneDeviceMapper.xml:44`), `` `query` `` (`SysMenuMapper.xml:31`).
- `information_schema.tables` + `table_schema = (select database())` metadata queries (`GenTableMapper.xml:79-112`) — run against the dynamic `@DS` datasource, so they execute on arbitrary tenant MySQL DBs.
- `TRUNCATE TABLE` ×3 (`SysJobLogMapper.xml:68`, `SysLogininforMapper.xml:54`).
- TDengine: `create database if not exists ${database} vgroups 4` (`TDDeviceLogMapper.xml:36`), `create STABLE if not exists ${database}.device_log (...) TAGS(serial_number BINARY(50))` (`:43-58`), child-table write `insert into ${database}.device_${serialNumber} using device_log tags(...) values(...)` (`:60-76`), `DROP TABLE IF EXISTS` (`:80`).
- IoTDB: dotted `root.ln.device_log.*` column paths in resultMaps, `create database ${database}`, `count databases ${database}` (`IotDbLogMapper.xml:43-47`), `INSERT INTO root.ln.device_log (...)` with `<trim suffixOverrides=",">`.
- **Absent:** `FOUND_ROWS`/`SQL_CALC_FOUND_ROWS` (0), stored procedures (`CALL` 0), `JSON_*` functions (0), `REPLACE INTO` (0), `INSERT IGNORE` (0), `FOR UPDATE` (0), window functions (0).
- CDATA escapes ×6 for `&&`/`<>` (`GenTableColumnMapper.xml:43`, `GenTableMapper.xml:110`, `SipDeviceChannelMapper.xml:290-293`) — XML-escaping semantics matter to the transpiler.

## 10. Tooling-design numbers and gotchas

**Numbers.**
- 499 XML statements vs ~27 wrapper-built predicates (22 eq + 3 between + 1 in + 1 like) + 3 MP `selectPage` calls ≈ **94% XML / 6% wrapper** → the transpiler's core must execute MyBatis XML semantics (dynamic-SQL evaluation), not emulate wrappers; the wrapper subset is small enough to hand-map (6 mappers, 3 services, 4 wrapper methods, 1 conditional-overload pattern).
- Tag variety is tiny: 20 distinct XML tags do all the work (`if`, `where`, `trim`, `set`, `foreach`, `include/sql`, `resultMap/result/id/association/collection`, `choose/when/otherwise`). 4 OGNL shapes cover 98.5% of the 2563 tests; 46 `${}` sites in 5 mappers are the entire raw-substitution surface; 2 composite resultMaps.
- PageHelper drives 42 list endpoints vs 3 MP-page endpoints.
- Serialization annotations: 42 `@JsonFormat` + 8 `@JsonInclude` + 9 `@JsonProperty` + 5 `@JsonIgnore` — all per-field and enumerable; zero global ObjectMapper customization beyond timezone.

**Serialization gotchas most likely to break byte-level comparison (Python port must reproduce each):**
1. **Date duality:** `@JsonFormat` fields → `"yyyy-MM-dd HH:mm:ss"` (or `"yyyy-MM-dd"` ×6), unannotated `Date` fields → epoch-millis numbers. `SysUser.loginDate` in list rows is a number while `createTime` in the same row is a string; `Protocol` shadows BaseEntity's formatted `createTime` with an unformatted one.
2. **Timezone:** only `DeviceLog.java:34` pins `GMT+8`; everything else uses the JVM default timezone for both `@JsonFormat` output and `Date` millis — the port must fix a timezone (UTC+8 sensible given `serverTimezone=GMT%2B8` in the JDBC URL) and the same default in the test environment.
3. **Nulls are emitted** (`"key": null`) everywhere except the annotated NON_NULL/NON_EMPTY spots; `params` map disappears when empty (NON_EMPTY on BaseEntity.params); RouterVo/TreeSelect drop empty collections (routes endpoint!); Product drops null mqtt fields.
4. **`AjaxResult extends HashMap`** — key order in `{code,msg,data,...}` responses is hash order, not insertion or alphabetical; byte-comparison must either sort keys or snapshot real responses as fixtures.
5. **i18n `msg`:** `"查询成功"` vs English by Accept-Language (`messages_en_US.properties`); error messages interpolate `MessageUtils.message(...)` keys.
6. **WRITE_ONLY pageNum/pageSize** on `PageEntity` responses (keys absent) but accepted on input.
7. `GB28181Device` renames (only renamed JSON keys in the repo; SIP hook payloads).
8. `BigDecimal`/`double` mixing (latitude/longitude are `BigDecimal` ×8 vs `double` ×12 elsewhere — number formatting differences).
9. Excel export is POI-SXSSF xlsx with `readConverterExp` label maps and language-aware dict labels — byte parity only matters if the benchmark checks it; column order follows `@Excel(sort)` declaration order.
10. TableDataInfo declares `total` (long), `rows`, `code` (int 200), `msg` in that order; `code` is `int` here but `Integer` in some AjaxResult paths (`AjaxResult.CODE_TAG` boxed) — irrelevant for JSON, decisive for typed response models.
