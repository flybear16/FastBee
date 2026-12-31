#!/usr/bin/env bash
# Run the Python backend as the conformance candidate, isolated from the oracle and the
# development instance.
#
# HTTP 8090, database fastbee_candidate, index 1 of the harness Redis (port 6380) and its
# own upload directory.  The conformance harness restores fastbee_candidate from
# snapshots/seed.sql.gz before each layer, exactly as it does for the oracle, and flushes
# that Redis index; nothing here touches the `fastbee` database or the Redis on port 6379.
#
# The oracle's JVM takes the default locale of this machine (zh_CN) for the same reasons
# LC_ALL names below.  The configured broker ports are the oracle's too, so that an endpoint
# answers with the same port; the candidate's own broker and websocket listeners bind other
# ports (FASTBEE_BROKER_LISTEN_PORT, FASTBEE_BROKER_WS_LISTEN_PORT, FASTBEE_SIP_LISTEN_PORT:
# a configuration surface only the replica has, see docs/plan.md, the runtime phase).
#
# Usage: tools/candidate.sh start|stop|status|wait|restart
#   wait  blocks until the log reports the server is up, or failed.
#   CANDIDATE_SIP_ENABLED=true bash tools/candidate.sh restart   the SIP signaling server too
#                                                                 (UDP FASTBEE_SIP_LISTEN_PORT), for
#                                                                 the SIP journey only
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/.." && pwd)
RUN=$ROOT/.run
PIDFILE=$RUN/candidate.pid
LOG=$RUN/candidate.log
HTTP_PORT=8090
DATABASE=fastbee_candidate
REDIS_PORT=6380
REDIS_INDEX=1
URL="jdbc:mysql://localhost:3308/$DATABASE?useUnicode=true&characterEncoding=utf8&zeroDateTimeBehavior=convertToNull&useSSL=false&serverTimezone=GMT%2B8&allowPublicKeyRetrieval=true"

pid() { [ -f "$PIDFILE" ] && cat "$PIDFILE" 2>/dev/null || true; }

status() {
  local p; p=$(pid)
  if [ -n "$p" ] && kill -0 "$p" 2>/dev/null; then echo "candidate running (pid $p)"
  else echo "candidate stopped"; return 1; fi
}

start() {
  if status; then exit 0; fi
  if ss -tlnH "( sport = :$HTTP_PORT )" | grep -q .; then echo "port $HTTP_PORT is already in use"; exit 1; fi
  mkdir -p "$RUN/candidate-upload"
  # the MQTT server password and the callback and webhook tokens, the same on the oracle
  set -a; . "$ROOT/tools/harness_tokens.env"; set +a
  # the SIP listener binds sip.ip, a LAN address that is not this machine's: with SIP enabled the
  # replica binds 127.0.0.1 instead, the override the oracle script makes too
  SIP_ARGS=(--sip.enabled="${CANDIDATE_SIP_ENABLED:-false}")
  [ "${CANDIDATE_SIP_ENABLED:-false}" = "true" ] && SIP_ARGS+=(--sip.ip=127.0.0.1)
  setsid nohup env LC_ALL=zh_CN.UTF-8 TZ=Asia/Shanghai \
    FASTBEE_BROKER_LISTEN_PORT=${FASTBEE_BROKER_LISTEN_PORT:-1886} \
    FASTBEE_BROKER_WS_LISTEN_PORT=${FASTBEE_BROKER_WS_LISTEN_PORT:-8086} \
    FASTBEE_SIP_LISTEN_PORT=${FASTBEE_SIP_LISTEN_PORT:-5062} \
    uv run --project "$ROOT" fastbee-server \
    --server.port=$HTTP_PORT \
    --spring.datasource.dynamic.datasource.master.url="$URL" \
    --spring.datasource.dynamic.datasource.master.username=root \
    --spring.datasource.dynamic.datasource.master.password=fastbee \
    --spring.redis.port=$REDIS_PORT \
    --spring.redis.database=$REDIS_INDEX \
    --server.broker.port=1885 \
    --server.broker.websocket-port=8084 \
    "${SIP_ARGS[@]}" \
    --fastbee.profile="$RUN/candidate-upload" \
    >"$LOG" 2>&1 &
  echo $! >"$PIDFILE"
  echo "candidate starting (pid $(pid)), log $LOG"
}

stop() {
  local p; p=$(pid)
  if [ -n "$p" ] && kill -0 "$p" 2>/dev/null; then
    pkill -TERM -P "$p" 2>/dev/null || true
    kill -TERM "$p" 2>/dev/null || true
    local n=0
    while kill -0 "$p" 2>/dev/null && [ $n -lt 15 ]; do sleep 1; n=$((n + 1)); done
    kill -0 "$p" 2>/dev/null && kill -9 "$p" && echo "candidate did not exit, killed"
    echo "candidate stopped"
  else
    echo "candidate stopped"
  fi
  rm -f "$PIDFILE"
}

wait_ready() {
  local n=0
  until grep -qE "Application startup complete|Traceback|already in use" "$LOG" 2>/dev/null || [ $n -ge 60 ]; do
    sleep 1; n=$((n + 1))
  done
  grep -oE "Application startup complete|already in use" "$LOG" | tail -1
  grep -q "Application startup complete" "$LOG" || return 1
  # listening is not ready: /captchaImage must answer (proves DB + Redis, writes one
  # captcha key into the harness Redis index, flushed by the next restore anyway)
  n=0
  until [ "$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' "http://localhost:$HTTP_PORT/captchaImage")" = 200 ] || [ $n -ge 15 ]; do
    sleep 1; n=$((n + 1))
  done
  [ "$(curl -s --noproxy '*' -o /dev/null -w '%{http_code}' "http://localhost:$HTTP_PORT/captchaImage")" = 200 ]
}

case "${1:-status}" in
  start) start ;;
  stop) stop ;;
  restart) stop; start; wait_ready ;;
  status) status ;;
  wait) wait_ready ;;
  *) echo "usage: $0 start|stop|restart|status|wait"; exit 2 ;;
esac
