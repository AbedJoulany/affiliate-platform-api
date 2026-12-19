#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C HOME=/nonexistent

CANDIDATE=50abd93408c4ba040f2485991eab4c9eaadf49be
EXPECTED_IMAGE=sha256:64ae1712ac50d37a06b745b91403ccdf3ee831304f54b162ab9498b91fec8a92
STATE=/var/lib/affiliate-direct-deployment
STAGE="$STATE/source-$CANDIDATE"
DOCKER=(/usr/bin/docker --host=unix:///run/docker.sock)
COMPOSE=("${DOCKER[@]}" compose --project-name affiliate-home --project-directory "$STAGE" --profile automation -f "$STAGE/docker-compose.supervised.yml" -f "$STAGE/docker-compose.automation.yml" -f "$STATE/closed.override.yml")
MUTATING=0
ROLLBACK_ATTEMPTED=0
PHASE=preflight

cid(){ mapfile -t a < <("${COMPOSE[@]}" ps -q "$1"); test "${#a[@]}" = 1; printf '%s\n' "${a[0]}"; }
cid_any(){ mapfile -t a < <("${COMPOSE[@]}" ps -aq "$1"); test "${#a[@]}" = 1; printf '%s\n' "${a[0]}"; }
image(){ "${DOCKER[@]}" inspect -f '{{.Image}}' "$1"; }
envv(){ "${DOCKER[@]}" inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$1" | awk -F= -v k="$2" '$1==k{sub(/^[^=]*=/,"");print;f=1} END{if(!f)exit 1}'; }
# Beat schedules the heartbeat. Probe the Worker directly until Beat starts.
wait_worker_ping() {
  local worker=$1
  for _ in {1..10}; do
    if timeout 12 "${DOCKER[@]}" exec "$worker" celery -A app.worker.celery_app inspect ping --timeout=2 2>/dev/null | grep -F pong >/dev/null; then
      return 0
    fi
    sleep 2
  done
  return 1
}
wait_pipeline() {
  local started=$1
  for _ in {1..40}; do
    if curl --noproxy '*' -fs --max-time 3 http://127.0.0.1:8000/worker/health |
      python3 -c 'import datetime, json, sys
d = json.load(sys.stdin)
stamp = datetime.datetime.fromisoformat(d["last_heartbeat_at"])
sys.exit(0 if d["status"] == "healthy" and stamp.timestamp() >= int(sys.argv[1]) else 1)' "$started" 2>/dev/null; then
      return 0
    fi
    sleep 3
  done
  return 1
}
storage(){ for s in db redis; do "${DOCKER[@]}" inspect -f '{{range .Mounts}}{{.Type}}|{{.Name}}|{{.Destination}}{{"\n"}}{{end}}' "$(cid "$s")"; done | sort; }
health(){ curl --noproxy '*' -fsS --max-time 10 "$1" >/dev/null; }

rollback(){
  local worker_tag worker_id
  worker_tag=$(awk '$1=="celery-worker"{print $2}' "$STATE/rollback-images.tsv")
  worker_id=$(awk '$1=="celery-worker"{print $3}' "$STATE/rollback-images.tsv")
  test -n "$worker_tag" && test -n "$worker_id"
  test "$(${DOCKER[@]} image inspect -f '{{.Id}}' "$worker_tag")" = "$worker_id"
  cat > "$STATE/worker-rollback.override.yml" <<EOF
services:
  celery-worker:
    image: $worker_tag
    build: null
    environment: &closed {AUTOMATION_EXECUTION_ENABLED: "false", AUTOMATION_WORKSPACE_ACTIVATION_ENABLED: "false", AUTOMATION_EMERGENCY_STOP: "true", AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED: "false", AUTOMATION_AI_BUDGET_ENABLED: "false"}
  celery-beat: {image: $worker_tag, build: null, environment: *closed}
EOF
  local -a rb=("${COMPOSE[@]}" -f "$STATE/worker-rollback.override.yml")
  "${rb[@]}" stop celery-beat
  "${rb[@]}" up -d --no-deps --no-build --pull never --force-recreate celery-worker
  test "$(image "$(cid celery-worker)")" = "$worker_id"
  test "$(envv "$(cid celery-worker)" AUTOMATION_EXECUTION_ENABLED)" = false
  test "$(envv "$(cid celery-worker)" AUTOMATION_WORKSPACE_ACTIVATION_ENABLED)" = false
  test "$(envv "$(cid celery-worker)" AUTOMATION_EMERGENCY_STOP)" = true
  test -z "$("${COMPOSE[@]}" ps -q celery-beat)"
}
on_error(){
  rc=$?
  printf 'AUTOMATION_SERVICES_DEPLOYMENT=FAIL phase=%s exit=%s command=%s\n' "$PHASE" "$rc" "$BASH_COMMAND" >&2
  if [ "$MUTATING" = 1 ] && [ "$ROLLBACK_ATTEMPTED" = 0 ]; then
    ROLLBACK_ATTEMPTED=1
    rollback || {
      "${COMPOSE[@]}" stop celery-beat
      test -z "$("${COMPOSE[@]}" ps -q celery-beat)" || printf 'SAFE_STATE=BEAT_NOT_STOPPED\n' >&2
      exit 70
    }
  fi
  exit "$rc"
}
trap on_error ERR INT TERM

test "$(id -u)" = 0
for f in "$STAGE/docker-compose.supervised.yml" "$STAGE/docker-compose.automation.yml" "$STATE/closed.override.yml" "$STATE/rollback-images.tsv" "$STATE/storage-before.tsv"; do test -f "$f"; done
candidate_id=$("${DOCKER[@]}" image inspect -f '{{.Id}}' "affiliate-platform-backend:$CANDIDATE")
test "$candidate_id" = "$EXPECTED_IMAGE"
test "$(storage)" = "$(cat "$STATE/storage-before.tsv")"

API=$(cid api); DB=$(cid db); REDIS=$(cid redis); WORKER=$(cid celery-worker); BEAT=$(cid_any celery-beat)
for c in "$API" "$WORKER" "$BEAT"; do
  test "$(envv "$c" AUTOMATION_EXECUTION_ENABLED)" = false
  test "$(envv "$c" AUTOMATION_WORKSPACE_ACTIVATION_ENABLED)" = false
  test "$(envv "$c" AUTOMATION_EMERGENCY_STOP)" = true
done
test "$(envv "$API" REDIS_HOST)" = redis
test "$(envv "$API" CELERY_BROKER_URL)" = redis://redis:6379/0
redis_db=$(envv "$API" REDIS_DB 2>/dev/null || echo 0)
test "$(image "$BEAT")" = "$EXPECTED_IMAGE"
test "$("${DOCKER[@]}" exec "$REDIS" redis-cli --raw -n "$redis_db" EXISTS product-a:automation:execution-enabled)" = 0
test "$("${DOCKER[@]}" exec "$DB" sh -ceu 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "select version_num from public.alembic_version"')" = 027

"${COMPOSE[@]}" config --format json | python3 -c 'import json,sys; c=json.load(sys.stdin); s=c["services"]; e={"AUTOMATION_EXECUTION_ENABLED":"false","AUTOMATION_WORKSPACE_ACTIVATION_ENABLED":"false","AUTOMATION_EMERGENCY_STOP":"true","AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED":"false","AUTOMATION_AI_BUDGET_ENABLED":"false","AUTOMATION_BOUNDED_MODE_ENABLED":"true","AUTOMATION_BOUNDED_DISCOVERY_MAX_REQUESTS":"1","AUTOMATION_BOUNDED_DISCOVERY_PAGE_SIZE":"20","AUTOMATION_BOUNDED_RECOVERY_WINDOW_MINUTES":"120","ALIEXPRESS_MAX_RETRIES":"0","AI_MAX_ATTEMPTS":"1","TELEGRAM_MAX_RETRIES":"0"}; assert all(s[n].get("image")=="affiliate-platform-backend:50abd93408c4ba040f2485991eab4c9eaadf49be" and all(s[n].get("environment",{}).get(k)==v for k,v in e.items()) for n in ("api","celery-worker","celery-beat")); assert c.get("volumes")'

MUTATING=1
PHASE=stop-beat
if [ -n "$("${COMPOSE[@]}" ps -q celery-beat)" ]; then "${COMPOSE[@]}" stop celery-beat; fi
test -z "$("${COMPOSE[@]}" ps -q celery-beat)"
PHASE=inspect-worker
for task_state in active reserved scheduled; do
  task_output=$("${DOCKER[@]}" exec "$WORKER" celery -A app.worker.celery_app inspect "$task_state" --timeout=5)
  printf '%s' "$task_output" | grep -q -- '- empty -'
done
heartbeat=$("${DOCKER[@]}" exec "$WORKER" celery -A app.worker.celery_app inspect ping --timeout=5)
printf '%s' "$heartbeat" | grep -q pong
"${DOCKER[@]}" inspect -f '{{join .Config.Cmd " "}}' "$WORKER" | grep -q -- '--concurrency=1'

"${COMPOSE[@]}" stop celery-worker
PHASE=recreate-worker
"${COMPOSE[@]}" up -d --no-deps --no-build --pull never --force-recreate --wait --wait-timeout 120 celery-worker
WORKER=$(cid celery-worker)
test "$(image "$WORKER")" = "$EXPECTED_IMAGE"
test "$(envv "$WORKER" AUTOMATION_EXECUTION_ENABLED)" = false
test "$(envv "$WORKER" AUTOMATION_WORKSPACE_ACTIVATION_ENABLED)" = false
test "$(envv "$WORKER" AUTOMATION_EMERGENCY_STOP)" = true
"${DOCKER[@]}" inspect -f '{{join .Config.Cmd " "}}' "$WORKER" | grep -q -- '--concurrency=1'
wait_worker_ping "$WORKER"
beat_started=$(date +%s)

PHASE=start-existing-beat
"${DOCKER[@]}" start "$BEAT" >/dev/null
for _ in $(seq 1 120); do
  [ "$("${DOCKER[@]}" inspect -f '{{.State.Running}}' "$BEAT")" = true ] && break
  sleep 1
done
PHASE=accept-beat
BEAT=$(cid celery-beat)
test "$(image "$BEAT")" = "$EXPECTED_IMAGE"
test "$(envv "$BEAT" AUTOMATION_EXECUTION_ENABLED)" = false
test "$(envv "$BEAT" AUTOMATION_WORKSPACE_ACTIVATION_ENABLED)" = false
test "$(envv "$BEAT" AUTOMATION_EMERGENCY_STOP)" = true
"${DOCKER[@]}" top "$BEAT" -eo pid,args | grep -Eq '[c]elery.*beat'

health http://127.0.0.1:8000/health
PHASE=final-acceptance
health http://127.0.0.1:8000/ready
wait_pipeline "$beat_started"
health http://127.0.0.1:3000/
test "$("${DOCKER[@]}" inspect -f '{{.State.Health.Status}}' "$(cid db)")" = healthy
test "$("${DOCKER[@]}" inspect -f '{{.State.Health.Status}}' "$(cid redis)")" = healthy
test "$(storage)" = "$(cat "$STATE/storage-before.tsv")"
test "$("${DOCKER[@]}" exec "$(cid db)" sh -ceu 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "select version_num from public.alembic_version"')" = 027
test "$("${DOCKER[@]}" exec "$(cid redis)" redis-cli --raw -n "$redis_db" EXISTS product-a:automation:execution-enabled)" = 0
printf 'AUTOMATION_SERVICES_DEPLOYMENT=PASS\n'
