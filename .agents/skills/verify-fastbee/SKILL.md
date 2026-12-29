---
name: verify-fastbee
description: "Drive the FastBee Python replica (fastapi/) the way a user does — HTTP API, embedded MQTT broker, MySQL and Redis side effects — and capture proof artifacts. Use for /verify-fastbee, \"prove this endpoint/fix works\", or before claiming any fastapi/ port, fix, or feature is done."
---

# Verify the FastBee Python replica

The verification target is the Python/FastAPI replica in `fastapi/` — a 1:1 port of the Java backend in `springboot/` (the Java side serves only as the conformance oracle; see SKILL notes below). Primary surface: the HTTP API (427 deployed endpoints, ground truth in `fastapi/docs/inventory/endpoints.json`). Second surface: the embedded MQTT broker every instance starts (`fastbee/app/mqtt/`, TCP + WebSocket `/mqtt`). The Vue UI in `vue/` is not driven here — it only calls the API this skill exercises. All commands run from `fastapi/` unless stated otherwise.

## Launch

**Never double-drive an instance you did not start.** This host runs several FastBee instances side by side (dev instance, conformance candidate on 8090, oracle on 8091, other sessions' clean rooms). Before anything, check who owns a port: `sudo -n ss -tlnp '( sport = :8090 )'` then `ls -l /proc/<pid>/cwd`. An instance whose cwd is another worktree or that another session started is off limits — use a clean room instead. Also true for an instance already running with cwd in *this* fastapi/ but a dead pidfile: leave it, take a clean room.

Prerequisites: `uv` (Python 3.12), containers `fastbee-mysql` (localhost:3308, root/fastbee) and `fastbee-redis` (localhost:6380, no password), and the seed snapshot `fastapi/snapshots/seed.sql.gz` (not in git; `uv run tools/dbkit.py` documents how to make one from the dev database).

**Canonical candidate** (port 8090, db `fastbee_candidate`, Redis index 1, broker listen 1886/8086, upload dir `.run/candidate-upload`, log `.run/candidate.log`):

```bash
uv run tools/dbkit.py restore --target fastbee_candidate --from snapshots/seed.sql.gz
docker exec -i fastbee-mysql mysql -uroot -pfastbee fastbee_candidate < fastbee/db/python_only_schema.sql
bash tools/candidate.sh start && bash tools/candidate.sh wait
```

The restore is needed even though an instance is already running: a fresh seed makes side effects attributable. The `python_only_schema.sql` step is needed after **every** restore — the seed snapshot does not contain the python-only tables (`iot_firmware`, `iot_alert_log`, `iot_alert_rule`), and conformance/journey runs restore databases again, silently dropping them. Ready = `wait` exits 0 (`Application startup complete` in the log) **and** `/captchaImage` answers 200 — a process that only listens is not ready.

**Clean room** (own port/db/Redis index; use when 8090 is taken or for isolation). Example values — all free as of writing: HTTP 8093, DB `fastbee_verify` (lowercase only — the MySQL container's collation handling breaks on mixed-case names), Redis index 4 — check emptiness first (`docker exec fastbee-redis redis-cli -n <i> dbsize`; 0/1 belong to the oracle/candidate harness and 2–3 carried keys on this host at write time), broker listen 1888/8094 (avoid 1884–1886, 8083–8089 and whatever `ss` shows), upload dir `.run/verify-upload`:

```bash
uv run tools/dbkit.py restore --target fastbee_verify --from snapshots/seed.sql.gz
docker exec -i fastbee-mysql mysql -uroot -pfastbee fastbee_verify < fastbee/db/python_only_schema.sql
mkdir -p .run/verify-upload
set -a; . tools/harness_tokens.env; set +a
setsid nohup env LC_ALL=zh_CN.UTF-8 TZ=Asia/Shanghai \
  FASTBEE_BROKER_LISTEN_PORT=1888 FASTBEE_BROKER_WS_LISTEN_PORT=8094 \
  uv run --project "$PWD" fastbee-server \
  --server.port=8093 \
  --spring.datasource.dynamic.datasource.master.url="jdbc:mysql://localhost:3308/fastbee_verify?useUnicode=true&characterEncoding=utf8&zeroDateTimeBehavior=convertToNull&useSSL=false&serverTimezone=GMT%2B8&allowPublicKeyRetrieval=true" \
  --spring.datasource.dynamic.datasource.master.username=root \
  --spring.datasource.dynamic.datasource.master.password=fastbee \
  --spring.redis.port=6380 --spring.redis.database=4 \
  --server.broker.port=1885 --server.broker.websocket-port=8084 \
  --sip.enabled=false \
  --fastbee.profile="$PWD/.run/verify-upload" \
  >.run/verify-8093.log 2>&1 &
echo $! > .run/verify-8093.pid
until grep -qE "Application startup complete|Traceback|already in use" .run/verify-8093.log || [ $SECONDS -ge 60 ]; do sleep 1; done
grep -oE "Application startup complete|Traceback|already in use" .run/verify-8093.log | tail -1
```

Notes: `--server.broker.port=1885` etc. are the **configured** values endpoints answer with (they must match the oracle's answers); the env vars set where the listeners actually bind — a replica-only configuration surface. Tokens come from `tools/harness_tokens.env` (broker passwords, callback/webhook tokens; not in git). SIP stays off unless driving the SIP journey (`tools/sip_journey.py`, which enables it itself).

Teardown is in Cleanup below. For a short check on an already-running instance you are sure is yours (pidfile alive, cwd here): skip launch, run Doctor, then restore the DB before driving anything with side effects.

## Doctor

Run first whenever anything looks off; again after any failed drive. All read-only:

```bash
p=$(cat .run/verify-8093.pid) && kill -0 "$p" && echo "process alive"
ss -tlnH '( sport = :8093 or sport = :1888 or sport = :8094 )' | wc -l   # expect 3
curl -s -o /dev/null -w '%{http_code}\n' http://localhost:8093/captchaImage   # expect 200
```

Then the auth roundtrip (proves DB + Redis + session cache, not just the listener):

```bash
uv run python - <<'PY'
import httpx, json, redis
base, rdb = "http://localhost:8093", 4          # base + the instance's Redis index
c = httpx.Client(base_url=base, timeout=10, trust_env=False)
cap = c.get("/captchaImage").json()
answer = json.loads(redis.Redis(port=6380, db=rdb).get(f"captcha_codes:{cap['uuid']}"))
tok = c.post("/login", json={"username": "admin", "password": "Admin@12345",
                            "code": answer, "uuid": cap["uuid"]}).json()["token"]
info = c.get("/getInfo", headers={"Authorization": f"Bearer {tok}"}).json()
print("doctor:", info.get("code"), info["user"]["userName"])   # expect: doctor: 200 admin
PY
```

Seed credentials: `admin` / `Admin@12345` (the seed's own password; `admin123` triggers the forced-password-change flow and breaks the session). The captcha answer is read from the instance's Redis index under `captcha_codes:{uuid}` — that is how the harness itself logs in (`tools/conformance.py:login`, importable: `sys.path.insert(0, "tools"); import conformance`).

## Drive

**HTTP**: any HTTP client with `Authorization: Bearer <token>`. Route truth is `docs/inventory/endpoints.json` — 443 entries: 427 Java-parity routes (all deployed, including the 30 fastbee-http ones since its activation) plus 16 python-only (`module: fastbee-port/python-only`). Do not invent routes; grep the inventory. **Proxy**: this host exports `HTTP_PROXY`/`ALL_PROXY=socks5h://127.0.0.1:10808` — curl honors `no_proxy` for localhost, but Python httpx dies at construction (`socksio` not installed); pass `trust_env=False` to every `httpx.Client(...)`.

**MQTT** (paho-mqtt, plain TCP): the recipe below is lifted from `tools/broker_journey.py` — read it for edge cases. Device auth: pick a product with `status=2` (published) and `vertificate_method` set from `iot_product`; its device's `serial_number` from `iot_device`; clientId `S&{sn}&{product_id}&1` (simple auth) or `E&{sn}&{product_id}&1` with an AES-encrypted `password&expiryMs` using the product's `mqtt_secret` (encrypted auth); username = product's `mqtt_account`, password = product's `mqtt_password`. Base topic `/{product_id}/{sn}`; uplink `POST {base}/property/post` with payload `[{"id":"temperature","value":"30.5"},{"id":"humidity","value":"60"}]` (array of `{id, value}`, id = things-model identifier); downlink: subscribe `{base}/function/get`. Platform clients: `fastbee-server` / `FASTBEE_MQTT_SERVER_PASSWORD` (from `tools/harness_tokens.env`) and web clients username `web` with a login JWT as password.

**Database**: everything runs inside the MySQL container — `uv run tools/dbkit.py diff --a db1 --b db2` for row-level diffs, or `docker exec fastbee-mysql mysql -uroot -pfastbee <db> -e "<sql>"` for one-off reads. Don't guess column names — `DESCRIBE <table>` first (a drive once died on an invented `topic` column in `iot_event_log`). **Redis**: `docker exec fastbee-redis redis-cli -n <index> ...` or a Python client on port 6380.

**Exhaustive comparison harnesses exist** (`tools/conformance.py` layers anonymous/authed/edge/write, plus the journeys `broker/app/tool/sip/script/job/gen_journey.py`) — use them when the task is parity with the Java oracle. They restore both databases, need both instances fresh, and the dual-side journeys refuse to run otherwise; for verifying one change on one instance, drive directly instead.

## Evidence

Capture to `fastapi/.run/verify-evidence/<date>-<slug>/` (git-ignored via `fastapi/.gitignore`; survives teardown): raw response bodies, MQTT frames received, SQL before/after (`dbkit.py diff` output or query dumps), Redis key dumps, the log excerpt. Proof standards: drive the real user path — the Vue UI calls these HTTP endpoints, real devices speak MQTT to this broker; no internal setters or test-only backdoors. Capture the action **and** the resulting state; verify side effects where they land (DB rows via dbkit, `TSLV:{product_id}_{SN-UPPER}` in Redis, `device:online:list`, the log file) alongside what the response claims.

## Cleanup

Kill only what you started, by pidfile — never by name (`pkill`/`pgrep` patterns self-match and hit other sessions' instances on this shared host):

```bash
p=$(cat .run/verify-8093.pid)
pkill -TERM -P "$p" 2>/dev/null; kill -TERM "$p"
n=0; while kill -0 "$p" 2>/dev/null && [ $n -lt 15 ]; do sleep 1; n=$((n+1)); done
kill -0 "$p" 2>/dev/null && kill -9 "$p"
docker exec fastbee-mysql mysql -uroot -pfastbee -e "DROP DATABASE IF EXISTS fastbee_verify"
docker exec fastbee-redis redis-cli -n 4 flushdb
rm -f .run/verify-8093.pid && rm -rf .run/verify-upload
ss -tlnH '( sport = :8093 or sport = :1888 or sport = :8094 )' | wc -l   # expect 0
```

Cleanup removes the instance and its scratch state, never the evidence — `fastapi/.run/verify-evidence/` stays. `tools/candidate.sh stop` is the equivalent for the canonical instance it started. If a failed iteration strands a port, find its pid via `ss -tlnp`, check `/proc/<pid>/cwd`, and only kill it if it is yours.

## Helpers

- `tools/candidate.sh start|stop|status|wait|restart` — canonical instance lifecycle (pidfile `.run/candidate.pid`).
- `uv run tools/dbkit.py clone|snapshot|restore|diff` — DB ops inside the container; canonical dumps; never targets the dev database `fastbee`.
- `tools/conformance.py` (importable) — `login(client, redis_db, redis_port)`, `harness_redis(index)`; `TEST_USER/TEST_PASSWORD` = admin/Admin@12345.
- `docs/inventory/endpoints.json` — route/method/security ground truth; `docs/inventory/summary.md` — human overview.
- `tools/harness_tokens.env` — MQTT server password, callback/webhook tokens (source it before launching).
