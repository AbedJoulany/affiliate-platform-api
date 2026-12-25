#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C HOME=/nonexistent

readonly PROJECT='affiliate-home'
readonly CLOSED='/var/lib/affiliate-direct-deployment/closed.override.yml'
readonly STATE='/var/lib/affiliate-recurring-preparation'
readonly DEPLOY_STATE='/var/lib/affiliate-direct-deployment'
readonly TOKEN='/var/lib/affiliate-final-deployment/automation-owner-token'
readonly WORKSPACE='e6b163f0-6ebc-47a7-88d6-1a210d082001'
readonly DESTINATION='4d9eba7b-a846-42fd-a595-1a9d3dde2a0e'
readonly LATCH='product-a:automation:execution-enabled'
readonly RUN_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"
readonly LOG="$STATE/recurring-$RUN_ID.log"
readonly PREP="$STATE/recurring-preparation.override.yml"
readonly RB="$STATE/rollback.override.yml"

test -r "$DEPLOY_STATE/release" && test -r "$DEPLOY_STATE/image-id" && test -r "$DEPLOY_STATE/expected-revision" || {
  printf '%s\n' 'deployment state is missing; run the protected deployment first' >&2
  exit 1
}
readonly CANDIDATE="$(cat "$DEPLOY_STATE/release")"
readonly IMAGE="affiliate-platform-backend:$CANDIDATE"
readonly IMAGE_ID="$(cat "$DEPLOY_STATE/image-id")"
readonly EXPECTED_REVISION="$(cat "$DEPLOY_STATE/expected-revision")"
readonly DEPLOY="/var/lib/affiliate-direct-deployment/source-$CANDIDATE"
[[ "$CANDIDATE" =~ ^[0-9a-f]{40}$ ]] && [[ "$IMAGE_ID" =~ ^sha256:[0-9a-f]{64}$ ]] && [[ "$EXPECTED_REVISION" =~ ^[0-9]+$ ]] || exit 1

DOCKER=(/usr/bin/docker --host=unix:///run/docker.sock)
COMPOSE=()
API='' WORKER='' BEAT='' DB='' REDIS='' STORAGE=''
DEPLOY_STARTED=0 ROLLBACK_DONE=0

log(){ printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" >> "$LOG"; }
die(){ log "failure=$*"; exit 1; }
checkpoint(){ printf 'candidate=%s\nrun=%s\n' "$IMAGE" "$RUN_ID" | install -o root -g root -m 0600 /dev/stdin "$STATE/checkpoint-$1"; log "checkpoint=$1"; }
docker(){ "${DOCKER[@]}" "$@"; }
compose(){ "${COMPOSE[@]}" "$@"; }
service_id(){ local n="$1" ids; ids=$(docker ps -q --no-trunc --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=$n"); test "$(printf '%s\n' "$ids" | sed '/^$/d' | wc -l)" = 1 || die "service identity $n"; printf '%s\n' "$ids"; }
load_services(){ API=$(service_id api); WORKER=$(service_id celery-worker); BEAT=$(service_id celery-beat); DB=$(service_id db); REDIS=$(service_id redis); service_id frontend >/dev/null; }
setup_compose(){ COMPOSE=(/usr/bin/docker --host=unix:///run/docker.sock compose --project-name "$PROJECT" --project-directory "$DEPLOY" --profile automation --env-file "$DEPLOY/.env" -f "$DEPLOY/docker-compose.supervised.yml" -f "$DEPLOY/docker-compose.automation.yml" -f "$CLOSED"); }
setup_recurring_compose(){ setup_compose; COMPOSE+=( -f "$PREP" ); }
require_paths(){ test -d "$DEPLOY" && test -f "$DEPLOY/.env" && test -f "$DEPLOY/docker-compose.supervised.yml" && test -f "$DEPLOY/docker-compose.automation.yml" && test -f "$CLOSED"; test ! -L "$CLOSED"; }
assert_closed(){ local c k v; for c in "$API" "$WORKER" "$BEAT"; do for k in AUTOMATION_EXECUTION_ENABLED AUTOMATION_WORKSPACE_ACTIVATION_ENABLED AUTOMATION_EMERGENCY_STOP; do v=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$c" | awk -F= -v k="$k" '$1==k{print $2}'); case "$k:$v" in AUTOMATION_EXECUTION_ENABLED:false|AUTOMATION_WORKSPACE_ACTIVATION_ENABLED:false|AUTOMATION_EMERGENCY_STOP:true);; *) die "closed gate mismatch";; esac; done; done; }
assert_latch(){ test "$(docker exec "$REDIS" redis-cli --raw -n 0 EXISTS "$LATCH" | tr -d '[:space:]')" = 0; }
assert_revision(){ test "$(docker exec "$DB" sh -ceu 'psql -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select version_num from public.alembic_version"' | tr -d '[:space:]')" = "$EXPECTED_REVISION"; }
assert_images(){ for c in "$API" "$WORKER" "$BEAT"; do test "$(docker inspect -f '{{.Config.Image}}' "$c")" = "$IMAGE"; test "$(docker inspect -f '{{.Image}}' "$c")" = "$IMAGE_ID"; done; }
assert_topology(){ local names; names=$(docker ps --filter "label=com.docker.compose.project=$PROJECT" --format '{{.Names}}' | sort); test "$names" = "$(printf '%s\n' "$PROJECT-api-1" "$PROJECT-celery-beat-1" "$PROJECT-celery-worker-1" "$PROJECT-db-1" "$PROJECT-frontend-1" "$PROJECT-redis-1" | sort)"; test "$(docker ps -q --filter "label=com.docker.compose.service=celery-worker" --filter status=running | wc -l | tr -d ' ')" = 1; test "$(docker ps -q --filter "label=com.docker.compose.service=celery-beat" --filter status=running | wc -l | tr -d ' ')" = 1; docker inspect "$WORKER" --format '{{json .Config.Cmd}}' | grep -F -- '--concurrency=1' >/dev/null; }
assert_storage(){ local now; now=$(for c in "$DB" "$REDIS"; do docker inspect -f '{{range .Mounts}}{{.Type}}|{{.Name}}|{{.Destination}}{{"\n"}}{{end}}' "$c"; done | sort); test -n "$now"; test -z "$STORAGE" || test "$now" = "$STORAGE"; STORAGE="$now"; }
assert_runtime(){ curl --noproxy '*' --fail --silent --show-error --max-time 10 http://127.0.0.1:8000/health >/dev/null; curl --noproxy '*' --fail --silent --show-error --max-time 10 http://127.0.0.1:8000/ready >/dev/null; docker exec "$WORKER" celery -A app.worker.celery_app inspect ping --timeout=5 >/dev/null; }
assert_heartbeat(){ curl --noproxy '*' --fail --silent --show-error --max-time 10 http://127.0.0.1:8000/worker/health | /usr/bin/python3 -c 'import json,sys; x=json.load(sys.stdin); assert x.get("status")=="healthy" and float(x.get("age_seconds",9999))<=30'; }
assert_operator(){ test -s "$TOKEN" && test "$(stat -c '%u:%a' "$TOKEN")" = 0:600; TOKEN_FILE="$TOKEN" WORKSPACE_ID="$WORKSPACE" /usr/bin/python3 - <<'PY'
import json, os, pathlib, urllib.request
base='http://127.0.0.1:8000/api/v1'; w=os.environ['WORKSPACE_ID']; t=pathlib.Path(os.environ['TOKEN_FILE']).read_text().strip()
def get(p):
    r=urllib.request.Request(base+p,headers={'Authorization':'Bearer '+t,'X-Workspace-Id':w})
    with urllib.request.urlopen(r,timeout=20) as h: return json.load(h)
def require(condition, name):
    if not condition:
        raise SystemExit('OPERATOR_STATE_FAIL: ' + name)
c=get('/automation/config')
require(c.get('workspace_id') == w, 'config_workspace_mismatch')
require(c.get('enabled') is False, 'config_enabled_not_false')
require(c.get('activation_state') == 'inactive', 'config_activation_not_inactive')
require(c.get('execution_available') is False, 'config_execution_available')
bad={'claimed','running','needs_operator_review','reserved','submitted','uncertain','queued','scheduled','publishing'}
for p in ('/automation/runs?limit=100','/automation/ai-reservations?limit=100','/queues?limit=100'):
    x=get(p); rows=x if isinstance(x,list) else x.get('items',[])
    unsafe=[str(i.get('status','')).lower() for i in rows if str(i.get('status','')).lower() in bad]
    require(not unsafe, p.strip('/').replace('/','_') + '_unsafe_status')
require(not get('/automation/telegram-attempts/unresolved'), 'unresolved_telegram_attempts')
PY
}
write_override(){ install -o root -g root -m 0600 /dev/stdin "$PREP" <<YAML
services:
  api:
    image: $IMAGE
    build: !reset null
    environment: &recurring
      AUTOMATION_EXECUTION_ENABLED: "false"
      AUTOMATION_WORKSPACE_ACTIVATION_ENABLED: "false"
      AUTOMATION_EMERGENCY_STOP: "true"
      AUTOMATION_BOUNDED_MODE_ENABLED: "true"
      AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED: "true"
      AUTOMATION_BOUNDED_WORKSPACE_ID: "$WORKSPACE"
      AUTOMATION_BOUNDED_DESTINATION_ID: "$DESTINATION"
      AUTOMATION_BOUNDED_RECOVERY_WINDOW_MINUTES: "120"
      AUTOMATION_BOUNDED_EXECUTION_TIMEOUT_SECONDS: "900"
      AUTOMATION_BOUNDED_DISCOVERY_MAX_REQUESTS: "1"
      AUTOMATION_BOUNDED_DISCOVERY_PAGE_SIZE: "20"
      AUTOMATION_AI_BUDGET_ENABLED: "true"
      AUTOMATION_AI_WORKSPACE_DAILY_REQUEST_LIMIT: "1"
      AUTOMATION_AI_GLOBAL_DAILY_REQUEST_LIMIT: "1"
      AUTOMATION_AI_WORKSPACE_DAILY_TOKEN_LIMIT: "1049088"
      AUTOMATION_AI_GLOBAL_DAILY_TOKEN_LIMIT: "1049088"
      AI_MAX_ATTEMPTS: "1"
      ALIEXPRESS_MAX_RETRIES: "0"
      TELEGRAM_MAX_RETRIES: "0"
  celery-worker: {image: $IMAGE, build: !reset null, environment: *recurring}
  celery-beat: {image: $IMAGE, build: !reset null, environment: *recurring}
YAML
}
assert_recurring(){ local r; r=$(compose config --format json); RENDERED="$r" IMAGE="$IMAGE" /usr/bin/python3 - <<'PY'
import json, os
    x=json.loads(os.environ['RENDERED']); s=x['services']
    def require(condition, name):
        if not condition:
            raise SystemExit('COMPOSE_VALIDATION_FAIL: ' + name)
e={'AUTOMATION_EXECUTION_ENABLED':'false','AUTOMATION_WORKSPACE_ACTIVATION_ENABLED':'false','AUTOMATION_EMERGENCY_STOP':'true','AUTOMATION_BOUNDED_MODE_ENABLED':'true','AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED':'true','AUTOMATION_BOUNDED_WORKSPACE_ID':'e6b163f0-6ebc-47a7-88d6-1a210d082001','AUTOMATION_BOUNDED_DESTINATION_ID':'4d9eba7b-a846-42fd-a595-1a9d3dde2a0e','AUTOMATION_BOUNDED_RECOVERY_WINDOW_MINUTES':'120','AUTOMATION_BOUNDED_EXECUTION_TIMEOUT_SECONDS':'900','AUTOMATION_BOUNDED_DISCOVERY_MAX_REQUESTS':'1','AUTOMATION_BOUNDED_DISCOVERY_PAGE_SIZE':'20','AUTOMATION_AI_BUDGET_ENABLED':'true','AUTOMATION_AI_WORKSPACE_DAILY_REQUEST_LIMIT':'1','AUTOMATION_AI_GLOBAL_DAILY_REQUEST_LIMIT':'1','AUTOMATION_AI_WORKSPACE_DAILY_TOKEN_LIMIT':'1049088','AUTOMATION_AI_GLOBAL_DAILY_TOKEN_LIMIT':'1049088','AI_MAX_ATTEMPTS':'1','ALIEXPRESS_MAX_RETRIES':'0','TELEGRAM_MAX_RETRIES':'0'}
    for n in ('api','celery-worker','celery-beat'):
        require(s[n].get('image') == os.environ['IMAGE'], n + '_image_mismatch')
        require(not s[n].get('build'), n + '_build_present')
        for k, v in e.items():
            require(s[n].get('environment',{}).get(k) == v, n + '_setting_' + k)
PY
}
assert_recurring_runtime(){
  local c
  for c in "$API" "$WORKER" "$BEAT"; do
    docker exec "$c" /usr/bin/python3 - <<'PY'
from app.core.config import get_settings
s=get_settings()
expected={
 'automation_execution_enabled':False,'automation_workspace_activation_enabled':False,'automation_emergency_stop':True,
 'automation_bounded_mode_enabled':True,'automation_bounded_recurring_mode_enabled':True,
 'automation_bounded_workspace_id':'e6b163f0-6ebc-47a7-88d6-1a210d082001','automation_bounded_destination_id':'4d9eba7b-a846-42fd-a595-1a9d3dde2a0e',
 'automation_bounded_recovery_window_minutes':120,'automation_bounded_execution_timeout_seconds':900,
 'automation_bounded_discovery_max_requests':1,'automation_bounded_discovery_page_size':20,
 'automation_ai_budget_enabled':True,'automation_ai_workspace_daily_request_limit':1,'automation_ai_global_daily_request_limit':1,
 'automation_ai_workspace_daily_token_limit':1049088,'automation_ai_global_daily_token_limit':1049088,
 'ai_max_attempts':1,'aliexpress_max_retries':0,'telegram_max_retries':0}
for key,value in expected.items():
    actual = getattr(s, key, None)
    if str(actual) != str(value):
        raise SystemExit('RUNTIME_SETTINGS_FAIL: ' + key)
PY
  done
}
capture_rollback(){ : > "$STATE/rollback-images.tsv"; for pair in "api:$API" "celery-worker:$WORKER" "celery-beat:$BEAT"; do role=${pair%%:*}; cid=${pair#*:}; old=$(docker inspect -f '{{.Image}}' "$cid"); docker image inspect "$old" >/dev/null; tag="affiliate-recurring-rollback:$role-$RUN_ID"; docker tag "$old" "$tag"; printf '%s %s %s\n' "$role" "$tag" "$old" >> "$STATE/rollback-images.tsv"; done; chmod 0600 "$STATE/rollback-images.tsv"; checkpoint rollback-captured; }
rollback(){ test -s "$STATE/rollback-images.tsv"; local a b c; a=$(awk '$1=="api"{print $2}' "$STATE/rollback-images.tsv"); b=$(awk '$1=="celery-worker"{print $2}' "$STATE/rollback-images.tsv"); c=$(awk '$1=="celery-beat"{print $2}' "$STATE/rollback-images.tsv"); install -o root -g root -m 0600 /dev/stdin "$RB" <<YAML
services:
  api: {image: $a, build: !reset null, environment: &closed {AUTOMATION_EXECUTION_ENABLED: "false", AUTOMATION_WORKSPACE_ACTIVATION_ENABLED: "false", AUTOMATION_EMERGENCY_STOP: "true", AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED: "false", AUTOMATION_AI_BUDGET_ENABLED: "false"}}
  celery-worker: {image: $b, build: !reset null, environment: *closed}
  celery-beat: {image: $c, build: !reset null, environment: *closed}
YAML
local rb=(/usr/bin/docker --host=unix:///run/docker.sock compose --project-name "$PROJECT" --project-directory "$DEPLOY" --profile automation --env-file "$DEPLOY/.env" -f "$DEPLOY/docker-compose.supervised.yml" -f "$DEPLOY/docker-compose.automation.yml" -f "$CLOSED" -f "$RB"); "${rb[@]}" stop celery-beat celery-worker >/dev/null; "${rb[@]}" up -d --no-deps --no-build --pull never --force-recreate api >/dev/null; "${rb[@]}" up -d --no-deps --no-build --pull never --force-recreate celery-worker >/dev/null; "${rb[@]}" up -d --no-deps --no-build --pull never --force-recreate celery-beat >/dev/null; load_services; assert_closed; assert_latch; assert_revision; assert_topology; test "$(docker inspect -f '{{.Config.Image}}' "$API")" = "$a"; test "$(docker inspect -f '{{.Config.Image}}' "$WORKER")" = "$b"; test "$(docker inspect -f '{{.Config.Image}}' "$BEAT")" = "$c"; ROLLBACK_DONE=1; checkpoint rollback-complete; }
on_error(){ local rc=$?; log "failure_exit=$rc"; if ((DEPLOY_STARTED==1 && ROLLBACK_DONE==0)); then rollback || log 'rollback=failed_manual_review_required'; fi; exit "$rc"; }
trap on_error ERR INT TERM HUP

test "$(id -u)" = 0 || die 'root required'
test "$(hostname -s)" = affiliate-server || die 'unexpected host'
mkdir -p "$STATE"; chmod 0700 "$STATE"; install -o root -g root -m 0600 /dev/null "$LOG"; exec 9>"$STATE/maintenance.lock"; flock -n 9 || die 'maintenance lock held'
require_paths; setup_compose; load_services; assert_closed; assert_latch; assert_revision; assert_topology; assert_images; assert_storage; assert_runtime; assert_heartbeat; assert_operator; compose config --quiet >/dev/null
case "${1-}" in
  --verify) test -f "$PREP"; setup_recurring_compose; assert_recurring; assert_recurring_runtime; checkpoint verify-complete; log 'operation=verify_recurring result=pass';;
  --rollback) rollback;;
  '') closed_sha=$(sha256sum "$CLOSED"); install -d -o root -g root -m 0700 "$STATE/backups"; for f in "$DEPLOY/docker-compose.supervised.yml" "$DEPLOY/docker-compose.automation.yml" "$CLOSED"; do install -o root -g root -m 0600 "$f" "$STATE/backups/${f##*/}"; done; test "$(sha256sum "$CLOSED")" = "$closed_sha"; test ! -e "$PREP"; write_override; test -f "$PREP"; setup_recurring_compose; assert_recurring; capture_rollback; DEPLOY_STARTED=1; compose stop celery-beat >/dev/null; compose up -d --no-deps --no-build --pull never --force-recreate api >/dev/null; load_services; assert_runtime; assert_images; compose up -d --no-deps --no-build --pull never --force-recreate celery-worker >/dev/null; load_services; assert_runtime; compose up -d --no-deps --no-build --pull never --force-recreate celery-beat >/dev/null; load_services; assert_heartbeat; assert_closed; assert_latch; assert_revision; assert_topology; assert_images; assert_storage; assert_runtime; assert_heartbeat; assert_operator; assert_recurring; assert_recurring_runtime; checkpoint complete; log 'operation=prepare_recurring result=pass execution_disabled=true';;
  *) die 'unsupported fixed mode';;
esac

