# 认证与会话

登录是所有 authed 驱动的前置；本域坏了，其余一切验证无从谈起。

## Sub-features

- 图形验证码：`GET /captchaImage`（匿名），返回 `uuid` + base64 图片；答案同时写进实例 Redis 的 `captcha_codes:{uuid}`（约 600s 过期）。
- 登录：`POST /login`，body `{username, password, code, uuid}`；成功返回顶层 `token`，失败 `code != 200`。
- 会话信息：`GET /getInfo`（用户、角色、权限）、`GET /getRouters`（前端菜单路由），都带 `Authorization: Bearer <token>`。
- 登出：`POST /logout`；登出后旧 token 再访问被拒。
- 登录审计：每次登录写 `sys_logininfor` 行、token 缓存进 Redis（`login_tokens:` 前缀，`GET /monitor/cache/getKeys/login_tokens:` 可查）。

## How to get to it (user POV)

用户打开 Vue 前端 → 登录页渲染验证码图片（`/captchaImage`）→ 输入账号密码和验证码 → 登录后所有请求带 Bearer token；token 失效时被踢回登录页。手机 APP（fastbee-app）走同一套 `/login`。

## Driving it with HTTP + Redis

完整配方见 SKILL.md 的 Doctor（可直接抄的 python 片段）。手动单步：

```bash
cap=$(curl -s http://localhost:8093/captchaImage)
uuid=$(echo "$cap" | python3 -c 'import sys,json;print(json.load(sys.stdin)["uuid"])')
code=$(docker exec fastbee-redis redis-cli -n 4 get "captcha_codes:$uuid")   # -n = 实例的 Redis index
tok=$(curl -s http://localhost:8093/login -H 'Content-Type: application/json' \
  -d "{\"username\":\"admin\",\"password\":\"Admin@12345\",\"code\":\"$code\",\"uuid\":\"$uuid\"}" \
  | python3 -c 'import sys,json;print(json.load(sys.stdin)["token"])')
curl -s http://localhost:8093/getInfo -H "Authorization: Bearer $tok" | head -c 200
```

证据：保存验证码 JSON、登录响应、`/getInfo` 的 `code` 与 `userName`、`login_tokens:` 键的存在、登出后同一 token 的 401。

## Gotchas

- 种子密码是 `Admin@12345`；用 `admin123` 会触发强制改密流程，拿到的是改密提示不是 token。
- 验证码答案必须从**该实例自己的 Redis index** 读（干净房示例是 4，candidate 是 1）——读错 index 会拿到别人的码或空值。
- 驱动 `/login` 会写 `sys_logininfor` 行：对照/写层比对前要先登录几次再录基线，否则日志行数对不上（`tools/conformance.py` 的 `login_log_rows` 就是为此）。
- 验证码会过期（约 600s）；拿旧 uuid 的码重放登录必失败，属预期行为不是回归。
