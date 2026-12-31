---
name: verify-fastbee
description: "Drive the FastBee Python replica (fastapi/) the way a user does — HTTP API, embedded MQTT broker, MySQL and Redis side effects — and capture proof artifacts. Use for /verify-fastbee, \"prove this endpoint/fix works\", or before claiming any fastapi/ port, fix, or feature is done."
---

# Verify the FastBee Python replica

The verification target is the Python/FastAPI replica in `fastapi/` — a 1:1 port of the Java backend in `springboot/` (the Java side serves only as the conformance oracle; see SKILL notes below). Primary surface: the HTTP API (route truth: `fastapi/docs/inventory/endpoints.json`). Second surface: the embedded MQTT broker every instance starts (`fastbee/app/mqtt/`, TCP + WebSocket `/mqtt`). The Vue UI in `vue/` is not driven here — it only calls the API this skill exercises. All commands run from `fastapi/` unless stated otherwise.

## Launch

**Never double-drive an instance you did not start.** This host runs several FastBee instances side by side (dev instance, conformance candidate on 8090, oracle on 8091, other sessions' clean rooms). Before anything, check who owns a port: `sudo -n ss -tlnp '( sport = :8090 )'` then `ls -l /proc/<pid>/cwd`. An instance whose cwd is another worktree or that another session started is off limits — use a clean room instead. Also true for an instance already running with cwd in *this* fastapi/ but a dead pidfile: leave it, take a clean room.

Prerequisites: `uv` (Python 3.12), containers `fastbee-mysql` (localhost:3308, root/fastbee) and `fastbee-redis` (localhost:6380, no password), and the seed snapshot `fastapi/snapshots/seed.sql.gz` (not in git; `uv run tools/dbkit.py` documents how to make one from the dev database).

**Canonical candidate** (port 8090, db `fastbee_candidate`, Redis index 1, broker listen 1886/8086, upload dir `.run/candidate-upload`, log `.run/candidate.log`):

```bash
uv run tools/dbkit.py restore --target fastbee_candidate --from snapshots/seed.sql.gz
bash tools/candidate.sh start && bash tools/candidate.sh wait
```

The restore is needed even though an instance is already running: a fresh seed makes side effects attributable. `dbkit.py restore` loads the seed **and** `fastbee/db/python_only_schema.sql` on every path (the seed does not contain the python-only tables) and self-heals a stale restore marker.

**Clean room** (own port/db/Redis index; use when 8090 is taken or for isolation) — `tools/cleanroom.sh` encodes the guardrails: lowercase-only db names, reserved broker ranges, occupied ports, an already-running room, and a non-empty Redis index (override the last with `CLEAN_ALLOW_NONEMPTY_REDIS=1`):

```bash
CLEAN_HTTP_PORT=8093 CLEAN_DB=fastbee_verify CLEAN_REDIS_INDEX=4 \
CLEAN_BROKER_PORT=1888 CLEAN_WS_PORT=8094 bash tools/cleanroom.sh start
bash tools/cleanroom.sh wait
```

The example values were free as of writing; a second room overrides all five variables (`start` fails loudly on collisions, so a wrong pick costs nothing). Notes that survive the encoding: `--server.broker.port=1885` etc. are the **configured** values endpoints answer with (they must match the oracle's answers); the `CLEAN_BROKER_PORT`/`CLEAN_WS_PORT` vars set where the listeners actually bind — a replica-only configuration surface. Tokens come from `tools/harness_tokens.env` (broker passwords, callback/webhook tokens; not in git). SIP stays off unless driving the SIP journey (`tools/sip_journey.py`, which enables it itself).

Teardown is in Cleanup below. For a short check on an already-running instance you are sure is yours (pidfile alive, cwd here): skip launch, run Doctor, then restore the DB before driving anything with side effects.

## Doctor

Run first whenever anything looks off; again after any failed drive. All read-only:

```bash
bash tools/cleanroom.sh doctor   # pid alive, 3 listeners, /captchaImage 200, login→getInfo roundtrip ("doctor: 200 admin")
```

The captcha answer is read from the instance's Redis index under `captcha_codes:{uuid}` — that is how the harness itself logs in (`tools/conformance.py:login`, importable: `sys.path.insert(0, "tools"); import conformance`; seed credentials `admin` / `Admin@12345` — see the auth feature for the `admin123` trap).

## Drive

**HTTP**: any HTTP client with `Authorization: Bearer <token>`. Route truth is `docs/inventory/endpoints.json` — the Java-parity routes and the python-only ones (`module: fastbee-port/python-only`) alike. Do not invent routes; grep the inventory. **Proxy**: this host exports `HTTP_PROXY`/`ALL_PROXY=socks5h://127.0.0.1:10808` — curl honors `no_proxy` for localhost, but Python httpx dies at construction (`socksio` not installed); pass `trust_env=False` to every `httpx.Client(...)`.

**MQTT** (paho-mqtt, plain TCP): the recipe below is lifted from `tools/broker_journey.py` — read it for edge cases. Device auth: pick a product with `status=2` (published) and `vertificate_method` set from `iot_product`; its device's `serial_number` from `iot_device`; clientId `S&{sn}&{product_id}&1` (simple auth) or `E&{sn}&{product_id}&1` with an AES-encrypted `password&expiryMs` using the product's `mqtt_secret` (encrypted auth); username = product's `mqtt_account`, password = product's `mqtt_password`. Base topic `/{product_id}/{sn}`; uplink `POST {base}/property/post` with payload `[{"id":"temperature","value":"30.5"},{"id":"humidity","value":"60"}]` (array of `{id, value}`, id = things-model identifier); downlink: subscribe `{base}/function/get`. Platform clients: `fastbee-server` / `FASTBEE_MQTT_SERVER_PASSWORD` (from `tools/harness_tokens.env`); web/phone clients username `web` with a login JWT as password and a **clientId starting with `web`** — the prefix picks the auth branch, any other clientId is routed to device auth (`S&sn&productId&userId` format) and refused. Subscribe only after the CONNACK: a SUBSCRIBE sent before it is silently lost.

**Database**: everything runs inside the MySQL container — `uv run tools/dbkit.py diff --a db1 --b db2` for row-level diffs, or `docker exec fastbee-mysql mysql -uroot -pfastbee <db> -e "<sql>"` for one-off reads. Don't guess column names — `DESCRIBE <table>` first (a drive once died on an invented `topic` column in `iot_event_log`). **Redis**: `docker exec fastbee-redis redis-cli -n <index> ...` or a Python client on port 6380.

**Exhaustive comparison harnesses exist** (`tools/conformance.py` layers anonymous/authed/edge/write, plus the journeys `broker/app/tool/sip/script/job/gen_journey.py`) — use them when the task is parity with the Java oracle. They restore both databases, need both instances fresh, and the dual-side journeys refuse to run otherwise; for verifying one change on one instance, drive directly instead.

## Evidence

Capture to `fastapi/.run/verify-evidence/<date>-<slug>/` (git-ignored via `fastapi/.gitignore`; survives teardown): raw response bodies, MQTT frames received, SQL before/after (`dbkit.py diff` output or query dumps), Redis key dumps, the log excerpt. Proof standards: drive the real user path — the Vue UI calls these HTTP endpoints, real devices speak MQTT to this broker; no internal setters or test-only backdoors. Capture the action **and** the resulting state; verify side effects where they land (DB rows via dbkit, `TSLV:{product_id}_{SN-UPPER}` in Redis, `device:online:list`, the log file) alongside what the response claims.

## Cleanup

```bash
bash tools/cleanroom.sh stop   # kills by pidfile, drops the db, flushes the index, removes scratch
```

Cleanup removes the instance and its scratch state, never the evidence — `fastapi/.run/verify-evidence/` stays. Kill only what you started — `pkill`/`pgrep` patterns self-match and hit other sessions' instances on this shared host. `tools/candidate.sh stop` is the equivalent for the canonical instance it started. If a failed iteration strands a port, find its pid via `ss -tlnp`, check `/proc/<pid>/cwd`, and only kill it if it is yours.

## Helpers

- `tools/cleanroom.sh start|wait|doctor|stop|status` — isolated instance lifecycle; env-overridable (`CLEAN_HTTP_PORT CLEAN_DB CLEAN_REDIS_INDEX CLEAN_BROKER_PORT CLEAN_WS_PORT`).
- `tools/candidate.sh start|stop|status|wait|restart` — canonical instance lifecycle (pidfile `.run/candidate.pid`).
- `uv run tools/dbkit.py clone|snapshot|restore|diff` — DB ops inside the container; canonical dumps; restore = seed rows + the python-only schema; never targets the dev database `fastbee`.
- `tools/conformance.py` (importable) — `login(client, redis_db, redis_port)`, `harness_redis(index)`; `TEST_USER/TEST_PASSWORD` = admin/Admin@12345.
- `docs/inventory/endpoints.json` — route/method/security ground truth; `docs/inventory/summary.md` — human overview.
- `tools/harness_tokens.env` — MQTT server password, callback/webhook tokens (source it before launching).
