#!/usr/bin/env bash
# A clean room: an isolated replica instance with its own HTTP port, database, Redis index,
# broker listeners and upload directory — use when the canonical candidate (8090) is taken or
# for isolation.  This encodes the guardrails that used to live as prose in the verify skill:
# lowercase-only database names, reserved broker port ranges, kill by pidfile never by name,
# readiness = the HTTP surface answering (/captchaImage), and restore markers plus the
# python-only schema handled by dbkit itself.
#
# Usage: tools/cleanroom.sh start|wait|doctor|stop
#   Overridable via the environment (these example values were free as of writing):
#     CLEAN_HTTP_PORT=8093 CLEAN_DB=fastbee_verify CLEAN_REDIS_INDEX=4
#     CLEAN_BROKER_PORT=1888 CLEAN_WS_PORT=8094
#   A second room: pick different values for everything; start refuses collisions and the
#   reserved ranges, so a wrong pick fails loudly instead of crossing another instance.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
RUN=$ROOT/.run
HTTP_PORT=${CLEAN_HTTP_PORT:-8093}
DATABASE=${CLEAN_DB:-fastbee_verify}
REDIS_INDEX=${CLEAN_REDIS_INDEX:-4}
BROKER_PORT=${CLEAN_BROKER_PORT:-1888}
WS_PORT=${CLEAN_WS_PORT:-8094}
REDIS_PORT=6380
UPLOAD=$RUN/verify-$HTTP_PORT-upload
PIDFILE=$RUN/verify-$HTTP_PORT.pid
LOG=$RUN/verify-$HTTP_PORT.log
URL="jdbc:mysql://localhost:3308/$DATABASE?useUnicode=true&characterEncoding=utf8&zeroDateTimeBehavior=convertToNull&useSSL=false&serverTimezone=GMT%2B8&allowPublicKeyRetrieval=true"

pid() { [ -f "$PIDFILE" ] && cat "$PIDFILE" 2>/dev/null || true; }

check_config() {
  [[ "$DATABASE" =~ ^[a-z0-9_]+$ ]] || { echo "database name must be lowercase only — the MySQL container's collation handling breaks on mixed-case names"; exit 1; }
  case "$BROKER_PORT" in 1884|1885|1886) echo "broker port $BROKER_PORT is reserved (dev instance, Java dev instance, candidate); pick another"; exit 1;; esac
  case "$WS_PORT" in 8083|8084|8085|8086|8087|8088|8089) echo "ws port $WS_PORT is reserved (the configured/oracle broker range); pick another"; exit 1;; esac
  local busy
  busy=$(ss -tlnH "( sport = :$HTTP_PORT or sport = :$BROKER_PORT or sport = :$WS_PORT )" | wc -l)
  [ "$busy" -eq 0 ] || { echo "some of $HTTP_PORT/$BROKER_PORT/$WS_PORT are already in use — pick free ports (ss -tlnH to look)"; exit 1; }
  local p; p=$(pid)
  if [ -n "$p" ] && kill -0 "$p" 2>/dev/null; then echo "clean room already running (pid $p, pidfile $PIDFILE)"; exit 1; fi
  local keys
  keys=$(docker exec fastbee-redis redis-cli -n "$REDIS_INDEX" dbsize)
  if [ "$keys" -ne 0 ] && [ "${CLEAN_ALLOW_NONEMPTY_REDIS:-0}" != 1 ]; then
    echo "redis index $REDIS_INDEX holds $keys keys — it may belong to another instance; flush it yourself or set CLEAN_ALLOW_NONEMPTY_REDIS=1"
    exit 1
  fi
}

start() {
  check_config
  mkdir -p "$UPLOAD"
  # dbkit restore also applies fastbee/db/python_only_schema.sql (the seed does not contain
  # the python-only tables) and heals a stale restore marker from a dropped database
  (cd "$ROOT" && .venv/bin/python tools/dbkit.py restore --target "$DATABASE" --from snapshots/seed.sql.gz)
  # the MQTT server password and the callback and webhook tokens, the same on the oracle
  set -a; . "$ROOT/tools/harness_tokens.env"; set +a
  setsid nohup env LC_ALL=zh_CN.UTF-8 TZ=Asia/Shanghai \
    FASTBEE_BROKER_LISTEN_PORT=$BROKER_PORT FASTBEE_BROKER_WS_LISTEN_PORT=$WS_PORT \
    uv run --project "$ROOT" fastbee-server \
    --server.port=$HTTP_PORT \
    --spring.datasource.dynamic.datasource.master.url="$URL" \
    --spring.datasource.dynamic.datasource.master.username=root \
    --spring.datasource.dynamic.datasource.master.password=fastbee \
    --spring.redis.port=$REDIS_PORT --spring.redis.database=$REDIS_INDEX \
    --server.broker.port=1885 --server.broker.websocket-port=8084 \
    --sip.enabled=false \
    --fastbee.profile="$UPLOAD" \
    >"$LOG" 2>&1 &
  echo $! >"$PIDFILE"
  echo "clean room starting (pid $(pid)), http $HTTP_PORT, broker $BROKER_PORT/$WS_PORT, db $DATABASE, redis $REDIS_INDEX, log $LOG"
}

wait_ready() {
  local n=0
  until grep -qE "Application startup complete|Traceback|already in use" "$LOG" 2>/dev/null || [ $n -ge 60 ]; do
    sleep 1; n=$((n + 1))
  done
  grep -oE "Application startup complete|already in use" "$LOG" | tail -1
  grep -q "Application startup complete" "$LOG" || return 1
  # listening is not ready: /captchaImage must answer (proves DB + Redis)
  n=0
  until [ "$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' "http://localhost:$HTTP_PORT/captchaImage")" = 200 ] || [ $n -ge 15 ]; do
    sleep 1; n=$((n + 1))
  done
  [ "$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' "http://localhost:$HTTP_PORT/captchaImage")" = 200 ]
}

doctor() {
  local p; p=$(pid)
  if [ -n "$p" ] && kill -0 "$p" 2>/dev/null; then echo "process alive"; else echo "process dead (pidfile $PIDFILE)"; return 1; fi
  local listeners
  listeners=$(ss -tlnH "( sport = :$HTTP_PORT or sport = :$BROKER_PORT or sport = :$WS_PORT )" | wc -l)
  echo "listeners: $listeners (expect 3)"
  local code
  code=$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' "http://localhost:$HTTP_PORT/captchaImage")
  echo "captchaImage: $code (expect 200)"
  # the auth roundtrip proves DB + Redis + session cache, not just the listener;
  # conformance.login encodes the seed credentials (admin / Admin@12345)
  (cd "$ROOT" && CLEAN_HTTP_PORT=$HTTP_PORT CLEAN_REDIS_INDEX=$REDIS_INDEX REDIS_PORT=$REDIS_PORT \
    .venv/bin/python - <<'PY'
import os, sys
sys.path.insert(0, "tools")
import httpx, conformance
base = f"http://localhost:{os.environ['CLEAN_HTTP_PORT']}"
c = httpx.Client(base_url=base, timeout=10, trust_env=False)  # trust_env=False: the host exports a SOCKS proxy
tok = conformance.login(c, int(os.environ["CLEAN_REDIS_INDEX"]), int(os.environ["REDIS_PORT"]))
info = c.get("/getInfo", headers={"Authorization": f"Bearer {tok}"}).json()
print("doctor:", info.get("code"), info["user"]["userName"])   # expect: doctor: 200 admin
PY
  )
}

stop() {
  local p; p=$(pid)
  if [ -n "$p" ] && kill -0 "$p" 2>/dev/null; then
    # by pidfile only — pkill/pgrep patterns self-match and hit other sessions' instances
    pkill -TERM -P "$p" 2>/dev/null || true
    kill -TERM "$p" 2>/dev/null || true
    local n=0
    while kill -0 "$p" 2>/dev/null && [ $n -lt 15 ]; do sleep 1; n=$((n + 1)); done
    kill -0 "$p" 2>/dev/null && kill -9 "$p" && echo "clean room did not exit, killed"
    echo "clean room stopped"
  else
    echo "clean room stopped"
  fi
  rm -f "$PIDFILE"
  docker exec fastbee-mysql mysql -uroot -pfastbee -e "DROP DATABASE IF EXISTS \`$DATABASE\`" 2>/dev/null
  docker exec fastbee-redis redis-cli -n "$REDIS_INDEX" flushdb > /dev/null
  rm -rf "$UPLOAD"
  local busy
  busy=$(ss -tlnH "( sport = :$HTTP_PORT or sport = :$BROKER_PORT or sport = :$WS_PORT )" | wc -l)
  echo "listeners left: $busy (expect 0)"
  [ "$busy" -eq 0 ]
}

case "${1:-status}" in
  start) start ;;
  wait) wait_ready ;;
  doctor) doctor ;;
  stop) stop ;;
  status) p=$(pid); if [ -n "$p" ] && kill -0 "$p" 2>/dev/null; then echo "clean room running (pid $p)"; else echo "clean room stopped"; exit 1; fi ;;
  *) echo "usage: $0 start|wait|doctor|stop|status  (env: CLEAN_HTTP_PORT CLEAN_DB CLEAN_REDIS_INDEX CLEAN_BROKER_PORT CLEAN_WS_PORT CLEAN_ALLOW_NONEMPTY_REDIS)"; exit 2 ;;
esac
