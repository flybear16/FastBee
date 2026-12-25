#!/usr/bin/env bash
# Run the Java backend as the conformance oracle, isolated from the development instance.
#
# HTTP 8091, database fastbee_oracle, the harness Redis (container fastbee-redis, port 6380,
# index 0), broker 1885, websocket 8084 and its own upload directory.  The harness restores
# fastbee_oracle from snapshots/seed.sql.gz, so nothing here touches the `fastbee` database
# or the Redis on port 6379.
#
# Usage: tools/oracle.sh start|stop|status|wait
#   wait  blocks until the log reports the application started, or failed.
#   ORACLE_SIP_ENABLED=true tools/oracle.sh start   the SIP signaling server too (UDP 5061),
#                                                     for the SIP journey only: the baselines
#                                                     were recorded with it disabled
set -euo pipefail

JAVA=${JAVA_HOME8:-/home/east/jdks/jdk8u504-b01}/bin/java
ROOT=$(cd "$(dirname "$0")/.." && pwd)
JAR=$ROOT/../springboot/fastbee-admin/target/fastbee-admin.jar
RUN=$ROOT/.run
PIDFILE=$RUN/oracle.pid
LOG=$RUN/oracle.log
HTTP_PORT=8091
URL="jdbc:mysql://localhost:3308/fastbee_oracle?useUnicode=true&characterEncoding=utf8&zeroDateTimeBehavior=convertToNull&useSSL=false&serverTimezone=GMT%2B8&allowPublicKeyRetrieval=true"

# setsid re-forks, so the pid the shell reports is not the JVM's: find it by its own command line
pid() { pgrep -f "fastbee-admin.jar.*--server.port=$HTTP_PORT" | head -1; }

status() {
  local p; p=$(pid)
  if [ -n "$p" ] && kill -0 "$p" 2>/dev/null; then echo "oracle running (pid $p)"
  else echo "oracle stopped"; return 1; fi
}

start() {
  if status; then exit 0; fi
  [ -f "$JAR" ] || { echo "missing $JAR; run: cd springboot && JAVA_HOME=$JAVA_HOME8 mvn package -DskipTests"; exit 1; }
  if ss -tlnH "( sport = :$HTTP_PORT )" | grep -q .; then echo "port $HTTP_PORT is already in use"; exit 1; fi
  mkdir -p "$RUN/oracle-upload"
  # the MQTT server password and the callback and webhook tokens, the same on the candidate
  set -a; . "$ROOT/tools/harness_tokens.env"; set +a
  # the SIP listener binds sip.ip, a LAN address that is not this machine's: with SIP enabled the
  # backend binds 127.0.0.1 instead (the candidate makes the same override, so their answers agree)
  SIP_ARGS=(--sip.enabled="${ORACLE_SIP_ENABLED:-false}")
  [ "${ORACLE_SIP_ENABLED:-false}" = "true" ] && SIP_ARGS+=(--sip.ip=127.0.0.1)
  # logback.xml logs to D:/logs, a relative directory on Linux: keep it out of the project root
  (cd "$RUN" && setsid nohup "$JAVA" -Duser.timezone=Asia/Shanghai -Xms512m -Xmx1024m -jar "$JAR" \
    --server.port=$HTTP_PORT \
    --spring.datasource.dynamic.datasource.master.url="$URL" \
    --spring.datasource.dynamic.datasource.master.username=root \
    --spring.datasource.dynamic.datasource.master.password=fastbee \
    --spring.redis.port=6380 \
    --spring.redis.database=0 \
    --server.broker.port=1885 \
    --server.broker.websocket-port=8084 \
    "${SIP_ARGS[@]}" \
    --fastbee.profile="$RUN/oracle-upload" \
    >"$LOG" 2>&1 & echo $! >"$PIDFILE")
  echo "oracle starting (pid $(pid)), log $LOG"
}

stop() {
  local p; p=$(pid)
  if [ -n "$p" ] && kill -0 "$p" 2>/dev/null; then
    kill "$p"
    local n=0
    while kill -0 "$p" 2>/dev/null && [ $n -lt 30 ]; do sleep 1; n=$((n + 1)); done
    kill -0 "$p" 2>/dev/null && kill -9 "$p" && echo "oracle did not exit, killed"
    echo "oracle stopped"
  else
    echo "oracle stopped"
  fi
  rm -f "$PIDFILE"
}

wait_ready() {
  local n=0
  until grep -qE "Started FastBeeApplication|APPLICATION FAILED TO START|Application run failed" "$LOG" 2>/dev/null || [ $n -ge 90 ]; do
    sleep 2; n=$((n + 1))
  done
  grep -oE "Started FastBeeApplication in [0-9.]+ seconds|APPLICATION FAILED TO START|Application run failed" "$LOG" | tail -1
  grep -E "Started FastBeeApplication" "$LOG" >/dev/null
}

case "${1:-status}" in
  start) start ;;
  stop) stop ;;
  status) status ;;
  wait) wait_ready ;;
  *) echo "usage: $0 start|stop|status|wait"; exit 2 ;;
esac
