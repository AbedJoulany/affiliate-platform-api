#!/usr/bin/env bash
# Direct owner-assisted deployment. The retired maintenance broker is not used.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C HOME=/nonexistent
RELEASE_ROOT=/var/lib/affiliate-releases
CONFIG_ROOT=/var/lib/affiliate-release-config
CANDIDATE=''
EXPECTED_REVISION=''
STATE=/var/lib/affiliate-direct-deployment
RELEASE=''
PROJECT=affiliate-home
DOCKER=(/usr/bin/docker --host=unix:///run/docker.sock)
LOG="$STATE/deployment-$(date -u +%Y%m%dT%H%M%SZ).log"
COMPOSE=()
RB=()
DEPLOYED=0
ROLLBACK_OK=0
die(){ printf '%s BLOCKED: %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$LOG"; if ((DEPLOYED)); then rollback || log 'rollback=failed-beat-left-stopped-owner-review-required'; fi; exit 1; }
log(){ printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$LOG"; }
usage(){ printf 'usage: %s --release <40-hex-commit> --expected-revision <alembic-revision>\n' "$0" >&2; exit 2; }
while (($#)); do
  case "$1" in
    --release) (($# >= 2)) || usage; CANDIDATE=$2; shift 2 ;;
    --expected-revision) (($# >= 2)) || usage; EXPECTED_REVISION=$2; shift 2 ;;
    *) usage ;;
  esac
done
[[ "$CANDIDATE" =~ ^[0-9a-f]{40}$ ]] || usage
[[ "$EXPECTED_REVISION" =~ ^[0-9]+$ ]] || usage
RELEASE="$RELEASE_ROOT/$CANDIDATE"
CONFIG_FILE="$CONFIG_ROOT/$CANDIDATE.env"
sid(){ mapfile -t x < <("${DOCKER[@]}" ps -q --no-trunc --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=$1"); test "${#x[@]}" = 1 || die "service identity $1"; echo "${x[0]}"; }
sid_any(){ mapfile -t x < <("${DOCKER[@]}" ps -aq --no-trunc --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=$1"); test "${#x[@]}" = 1 || die "service container identity $1"; echo "${x[0]}"; }
envv(){ "${DOCKER[@]}" inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$1" | awk -F= -v k="$2" '$1==k{sub(/^[^=]*=/,"" );print;f=1} END{if(!f)exit 1}'; }
gate(){ test "$(envv "$1" "$2" 2>/dev/null || true)" = "$3" || die "$2 is not explicitly $3 on legacy runtime"; }
wait_http(){ for _ in $(seq 1 60); do curl --noproxy '*' -fsS --max-time 5 "$1" >/dev/null && return; sleep 2; done; die "health timeout $1"; }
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
storage(){ for c in "$DB" "$REDIS"; do "${DOCKER[@]}" inspect -f '{{range .Mounts}}{{.Type}}|{{.Name}}|{{.Destination}}{{"\n"}}{{end}}' "$c"; done | sort; }
dbq(){ "${DOCKER[@]}" exec "$DB" sh -ceu 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "$1"' sh "$1"; }
api(){ METHOD=$1 API_PATH=$2 API_BODY=${3-} API_WORKSPACE_ID=${WORKSPACE_ID-} /usr/bin/python3 - <<'PY'
import json,os,shlex,urllib.error,urllib.parse,urllib.request
from pathlib import Path
v={}
for line in Path('/home/abedallahj/.config/affiliate-maintenance/admin.env').read_text().splitlines():
    if line.strip() and not line.lstrip().startswith('#'):
        k,_,x=line.partition('=')
        if k in {'ADMIN_EMAIL','ADMIN_PASSWORD'}: v[k]=shlex.split(x)[0]
if set(v)!={'ADMIN_EMAIL','ADMIN_PASSWORD'}: raise SystemExit('admin.env incomplete')
q=urllib.parse.urlencode({'username':v['ADMIN_EMAIL'],'password':v['ADMIN_PASSWORD']}).encode()
def open_safe(req):
    try:
        return urllib.request.urlopen(req,timeout=20)
    except urllib.error.HTTPError as e:
        path=urllib.parse.urlsplit(req.full_url).path
        raise SystemExit(f'HTTP_ERROR method={req.method} path={path} status={e.code}')
r=urllib.request.Request('http://127.0.0.1:8000/api/v1/auth/login',data=q,headers={'Content-Type':'application/x-www-form-urlencoded'},method='POST')
with open_safe(r) as h: token=json.load(h)['access_token']
b=os.environ.get('API_BODY',''); headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'}
if os.environ.get('API_WORKSPACE_ID'): headers['X-Workspace-Id']=os.environ['API_WORKSPACE_ID']
r=urllib.request.Request('http://127.0.0.1:8000/api/v1'+os.environ['API_PATH'],data=b.encode() if b else None,headers=headers,method=os.environ['METHOD'])
with open_safe(r) as h: print(h.read().decode())
PY
}
rollback(){
  local bad=0
  "${COMPOSE[@]}" stop celery-beat >/dev/null 2>&1 || bad=1
  "${COMPOSE[@]}" stop celery-worker >/dev/null 2>&1 || bad=1
  ((bad==0)) || { log 'rollback=stop-failed-beat-left-stopped-owner-review-required'; return 1; }
  cat > "$STATE/rollback.override.yml" <<EOF
services:
  api: {image: $(awk '$1=="api"{print $2}' "$STATE/rollback-images.tsv"), build: null, environment: &closed {AUTOMATION_EXECUTION_ENABLED: "false", AUTOMATION_WORKSPACE_ACTIVATION_ENABLED: "false", AUTOMATION_EMERGENCY_STOP: "true", AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED: "true", AUTOMATION_AI_BUDGET_ENABLED: "true"}}
  celery-worker: {image: $(awk '$1=="celery-worker"{print $2}' "$STATE/rollback-images.tsv"), build: null, environment: *closed}
  celery-beat: {image: $(awk '$1=="celery-beat"{print $2}' "$STATE/rollback-images.tsv"), build: null, environment: *closed}
EOF
  RB=("${COMPOSE[@]}" -f "$STATE/rollback.override.yml")
  "${RB[@]}" up -d --no-deps --no-build --pull never --force-recreate api >/dev/null || return 1
  "${RB[@]}" up -d --no-deps --no-build --pull never --force-recreate celery-worker >/dev/null || return 1
  test "$("${DOCKER[@]}" inspect -f '{{.Image}}' "$(sid api)")" = "$(awk '$1=="api"{print $3}' "$STATE/rollback-images.tsv")" || return 1
  test "$("${DOCKER[@]}" inspect -f '{{.Image}}' "$(sid celery-worker)")" = "$(awk '$1=="celery-worker"{print $3}' "$STATE/rollback-images.tsv")" || return 1
  ROLLBACK_OK=1; log 'rollback=verified-api-worker;beat-stopped'
}
on_error(){ r=$?; if ((DEPLOYED)); then rollback || log 'rollback=failed-beat-left-stopped-owner-review-required'; fi; log "failure_exit=$r"; exit "$r"; }
trap on_error ERR INT TERM
test "$(id -u)" = 0 || die 'run through one owner sudo invocation'
test "$(hostname -s)" = affiliate-server || die 'unexpected host'
mkdir -p "$STATE"; chmod 0700 "$STATE"; install -o root -g root -m 0600 /dev/null "$LOG"; exec 9>"$STATE/deployment.lock"; flock -n 9 || die 'deployment already active'
log 'phase=legacy-safety begin'; API=$(sid api); DB=$(sid db); REDIS=$(sid redis); WORKER=$(sid celery-worker); BEAT=$(sid_any celery-beat); sid frontend >/dev/null
gate "$API" AUTOMATION_EXECUTION_ENABLED false; gate "$API" AUTOMATION_WORKSPACE_ACTIVATION_ENABLED false; gate "$API" AUTOMATION_EMERGENCY_STOP true
gate "$WORKER" AUTOMATION_EXECUTION_ENABLED false; gate "$WORKER" AUTOMATION_WORKSPACE_ACTIVATION_ENABLED false; gate "$WORKER" AUTOMATION_EMERGENCY_STOP true
gate "$BEAT" AUTOMATION_EXECUTION_ENABLED false; gate "$BEAT" AUTOMATION_WORKSPACE_ACTIVATION_ENABLED false; gate "$BEAT" AUTOMATION_EMERGENCY_STOP true
test "$("${DOCKER[@]}" exec "$DB" sh -ceu 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "select version_num from public.alembic_version"')" = "$EXPECTED_REVISION" || die "database revision is not $EXPECTED_REVISION"
test "$("${DOCKER[@]}" exec "$REDIS" sh -ceu 'test "$(redis-cli --raw EXISTS product-a:automation:execution-enabled)" = 0' && echo absent)" = absent || die 'Redis latch exists'
BEFORE=$(storage); printf '%s\n' "$BEFORE" > "$STATE/storage-before.tsv"; test -r /home/abedallahj/.config/affiliate-maintenance/admin.env || die 'admin.env unavailable'
: > "$STATE/rollback-images.tsv"
for role in api celery-worker celery-beat; do if [[ "$role" = celery-beat ]]; then cid=$(sid_any "$role"); else cid=$(sid "$role"); fi; old=$("${DOCKER[@]}" inspect -f '{{.Image}}' "$cid"); "${DOCKER[@]}" image inspect "$old" >/dev/null || die "rollback image unavailable $role"; tag=affiliate-platform-rollback:$role-$(date -u +%Y%m%dT%H%M%SZ); "${DOCKER[@]}" tag "$old" "$tag"; printf '%s %s %s\n' "$role" "$tag" "$old" >> "$STATE/rollback-images.tsv"; done
log 'phase=retire-broker begin'; test ! -e /run/affiliate-maintenance/operation.lock || { exec 8>/run/affiliate-maintenance/operation.lock; flock -n 8 || die 'legacy operation active'; }; install -d -o root -g root -m 0700 "$STATE/legacy-artifacts"; for f in /usr/local/lib/affiliate-maintenance-broker.py /usr/local/sbin/affiliate-final-maintenance.sh /var/log/affiliate-maintenance-broker.log; do test -e "$f" && cp -p "$f" "$STATE/legacy-artifacts/" || true; done; mapfile -t p < <(pgrep -f '/usr/local/lib/affiliate-maintenance-broker.py' || true); for i in "${p[@]}"; do kill -TERM "$i" || true; done; sleep 2; pgrep -f '/usr/local/lib/affiliate-maintenance-broker.py' >/dev/null && die 'legacy broker did not stop'
log 'phase=prepare begin'; test -d "$RELEASE" && test "$(git -C "$RELEASE" rev-parse HEAD)" = "$CANDIDATE" && test -z "$(git -C "$RELEASE" status --porcelain)" || die 'release is not clean'; test "$(stat -c '%u' "$RELEASE")" = 0 || die 'release must be root-owned'; test -z "$(find "$RELEASE" -type f -perm /022 -print -quit)" || die 'release contains writable files'; test ! -e "$RELEASE/.env" || die 'release contains credentials'; test -f "$CONFIG_FILE" && test "$(stat -c '%u:%a' "$CONFIG_FILE")" = 0:600 || die 'protected release config is missing or unsafe'; STAGE="$STATE/source-$CANDIDATE"; rm -rf -- "$STAGE"; mkdir -p "$STAGE"; git -C "$RELEASE" fsck --no-progress --strict >/dev/null; git -C "$RELEASE" archive "$CANDIDATE" | tar -x -C "$STAGE"; chown -R root:root "$STAGE"; chmod -R a-w "$STAGE"; test -z "$(find "$STAGE" -type l -print -quit)" || die 'staged source contains symlink'; install -o root -g root -m 0600 "$CONFIG_FILE" "$STAGE/.env"; printf '.env\n' > "$STAGE/.dockerignore"; chmod 0600 "$STAGE/.dockerignore"
COMPOSE=("${DOCKER[@]}" compose --project-name "$PROJECT" --project-directory "$STAGE" --profile automation --env-file "$STAGE/.env" -f "$STAGE/docker-compose.supervised.yml" -f "$STAGE/docker-compose.automation.yml"); S=$("${COMPOSE[@]}" config --services); for n in api celery-worker celery-beat db redis frontend; do grep -qx "$n" <<<"$S" || die "Compose lacks $n"; done
cat > "$STATE/closed.override.yml" <<EOF
services:
  api: {image: affiliate-platform-backend:$CANDIDATE, build: null, environment: &closed {AUTOMATION_EXECUTION_ENABLED: "false", AUTOMATION_WORKSPACE_ACTIVATION_ENABLED: "false", AUTOMATION_EMERGENCY_STOP: "true", AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED: "true", AUTOMATION_AI_BUDGET_ENABLED: "true", AUTOMATION_BOUNDED_MODE_ENABLED: "true", AUTOMATION_BOUNDED_DISCOVERY_MAX_REQUESTS: "1", AUTOMATION_BOUNDED_DISCOVERY_PAGE_SIZE: "20", AUTOMATION_BOUNDED_RECOVERY_WINDOW_MINUTES: "120", ALIEXPRESS_MAX_RETRIES: "0", AI_MAX_ATTEMPTS: "1", TELEGRAM_MAX_RETRIES: "0"}}
  celery-worker: {image: affiliate-platform-backend:$CANDIDATE, build: null, environment: *closed}
  celery-beat: {image: affiliate-platform-backend:$CANDIDATE, build: null, environment: *closed}
EOF
COMPOSE+=( -f "$STATE/closed.override.yml" ); "${COMPOSE[@]}" config --quiet; log 'phase=backup begin'; BACKUP="$STATE/pre-$CANDIDATE.dump"; "${DOCKER[@]}" exec "$DB" sh -ceu 'pg_dump -Fc --no-owner --no-acl -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$BACKUP"; test -s "$BACKUP"; "${DOCKER[@]}" exec -i "$DB" pg_restore --list < "$BACKUP" >/dev/null; PG_IMAGE=$("${DOCKER[@]}" inspect -f '{{.Config.Image}}' "$DB"); PG_UID=$("${DOCKER[@]}" exec "$DB" id -u postgres); PG_GID=$("${DOCKER[@]}" exec "$DB" id -g postgres); test "$PG_UID" != 0 && test "$PG_GID" != 0; "${DOCKER[@]}" run -i --pull=never --rm --network=none --read-only --user "$PG_UID:$PG_GID" --cap-drop=ALL --security-opt=no-new-privileges --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m --tmpfs /var/lib/postgresql/data:rw,noexec,nosuid,nodev,size=512m,uid="$PG_UID",gid="$PG_GID",mode=0700 -e EXPECTED_REVISION="$EXPECTED_REVISION" --entrypoint /bin/sh "$PG_IMAGE" -ceu 'cat >/tmp/b; initdb -D /var/lib/postgresql/data -A trust -U restore >/dev/null; pg_ctl -D /var/lib/postgresql/data -o "-k /tmp" -w start >/dev/null; createdb -h /tmp -U restore restored; pg_restore --exit-on-error --no-owner --no-acl -h /tmp -U restore -d restored /tmp/b >/dev/null; test "$(psql -At -h /tmp -U restore -d restored -c "select version_num from public.alembic_version")" = "$EXPECTED_REVISION"' < "$BACKUP"; log 'backup=isolated-restore-verified'
PG_IMAGE_ID=$("${DOCKER[@]}" inspect -f '{{.Image}}' "$DB"); test "$("${DOCKER[@]}" image inspect -f '{{.Id}}' "$PG_IMAGE")" = "$PG_IMAGE_ID" || die 'PostgreSQL restore image identity changed'; printf '%s\n' "$PG_IMAGE_ID" > "$STATE/postgres-image-id"; sha256sum "$BACKUP" > "$BACKUP.sha256"
log 'phase=build begin'; IMAGE=affiliate-platform-backend:$CANDIDATE; "${DOCKER[@]}" image inspect python:3.12-slim >/dev/null || die 'required backend base image unavailable locally'; "${DOCKER[@]}" build --pull=false --file "$STAGE/Dockerfile" --tag "$IMAGE" "$STAGE" >/dev/null; IMAGE_ID=$("${DOCKER[@]}" image inspect -f '{{.Id}}' "$IMAGE"); test -n "$IMAGE_ID"; install -o root -g root -m 0600 /dev/null "$STATE/release"; install -o root -g root -m 0600 /dev/null "$STATE/image-id"; install -o root -g root -m 0600 /dev/null "$STATE/expected-revision"; printf '%s\n' "$CANDIDATE" > "$STATE/release"; printf '%s\n' "$IMAGE_ID" > "$STATE/image-id"; printf '%s\n' "$EXPECTED_REVISION" > "$STATE/expected-revision"; log "candidate=built image_id=$IMAGE_ID source=$CANDIDATE"
log 'phase=workspace begin'; WORKSPACE_ID=$(dbq "select id::text from workspaces where name='Affiliate Platform ubunto'" | sed '/^$/d'); test -n "$WORKSPACE_ID" && test "$(printf '%s\n' "$WORKSPACE_ID" | wc -l)" = 1 || die 'approved workspace identity is not unique'; export WORKSPACE_ID; ME=$(api GET /auth/me); ME="$ME" python3 -c 'import json,os; x=json.loads(os.environ["ME"]); assert x.get("is_active") and x.get("role") in ("admin","ADMIN")' || die 'owner authorization failed'; S=$(api GET /workspace-settings); S="$S" python3 -c 'import json,os; assert json.loads(os.environ["S"]).get("can_edit") is True' || die 'workspace owner authorization failed'; C=$(S="$S" python3 -c 'import json,os; print(json.loads(os.environ["S"]).get("default_telegram_channel_id") or "")'); test -n "$C" || die 'approved default Telegram destination absent'; CH=$(api GET '/channels?limit=200'); CH="$CH" C="$C" python3 -c 'import json,os; a=[x for x in json.loads(os.environ["CH"]).get("items",[]) if x.get("id")==os.environ["C"]]; assert len(a)==1 and a[0].get("is_active") and a[0].get("can_post_messages")'; CURRENT=$(api GET /automation/config); BODY=$(CURRENT="$CURRENT" C="$C" python3 -c 'import json,os; x=json.loads(os.environ["CURRENT"]); print(json.dumps({"expected_revision":x["revision"],"enabled":False,"destination":{"provider":"telegram","channel_id":os.environ["C"]},"discovery":{"products_per_run":1},"schedule":{"frequency":"daily","preferred_time_local":"18:00","posts_per_day":1},"content":{"ai_provider":"gemini","language":"ar","length":"short"}}))'); api PATCH /automation/config "$BODY" >/dev/null; log 'workspace=policy-configured-disabled'
RENDERED=$("${COMPOSE[@]}" config --format json); RENDERED="$RENDERED" CANDIDATE="$CANDIDATE" python3 -c 'import json,os; c=json.loads(os.environ["RENDERED"]); s=c["services"]; e={"AUTOMATION_EXECUTION_ENABLED":"false","AUTOMATION_WORKSPACE_ACTIVATION_ENABLED":"false","AUTOMATION_EMERGENCY_STOP":"true","AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED":"true","AUTOMATION_AI_BUDGET_ENABLED":"true","AUTOMATION_BOUNDED_MODE_ENABLED":"true","AUTOMATION_BOUNDED_DISCOVERY_MAX_REQUESTS":"1","AUTOMATION_BOUNDED_DISCOVERY_PAGE_SIZE":"20","AUTOMATION_BOUNDED_RECOVERY_WINDOW_MINUTES":"120","ALIEXPRESS_MAX_RETRIES":"0","AI_MAX_ATTEMPTS":"1","TELEGRAM_MAX_RETRIES":"0"}; assert all(s[x].get("image")=="affiliate-platform-backend:"+os.environ["CANDIDATE"] and all(s[x].get("environment",{}).get(k)==v for k,v in e.items()) for x in ("api","celery-worker","celery-beat")); assert c.get("volumes")'
log 'phase=deploy begin'; DEPLOYED=1; "${COMPOSE[@]}" stop celery-beat celery-worker >/dev/null; "${COMPOSE[@]}" up -d --no-deps --no-build --pull never --force-recreate api >/dev/null; wait_http http://127.0.0.1:8000/ready; "${COMPOSE[@]}" up -d --no-deps --no-build --pull never --force-recreate celery-worker >/dev/null; wait_worker_ping "$(sid celery-worker)"
beat_started=$(date +%s)
 "${COMPOSE[@]}" up -d --no-deps --no-build --pull never --force-recreate celery-beat >/dev/null; wait_pipeline "$beat_started"; test "$("${DOCKER[@]}" inspect -f '{{.Image}}' "$(sid api)")" = "$IMAGE_ID"; test "$("${DOCKER[@]}" inspect -f '{{.Image}}' "$(sid celery-worker)")" = "$IMAGE_ID"; test "$("${DOCKER[@]}" inspect -f '{{.Image}}' "$(sid celery-beat)")" = "$IMAGE_ID"
log 'phase=monitor begin'; REVIEW=/home/abedallahj/affiliate-readiness; for f in check.py affiliate-monitor.service affiliate-monitor.timer; do test -f "$REVIEW/$f" || die "monitor artifact missing $f"; done; install -d -o root -g root -m 0755 /usr/local/lib/affiliate-monitor; install -o root -g root -m 0644 "$REVIEW/check.py" /usr/local/lib/affiliate-monitor/check.py; install -o root -g root -m 0644 "$REVIEW/affiliate-monitor.service" /etc/systemd/system/affiliate-monitor.service; install -o root -g root -m 0644 "$REVIEW/affiliate-monitor.timer" /etc/systemd/system/affiliate-monitor.timer; systemd-analyze verify --man=no /etc/systemd/system/affiliate-monitor.service /etc/systemd/system/affiliate-monitor.timer; systemctl daemon-reload; systemctl enable --now affiliate-monitor.timer
for pair in 'check.py bed404da7ae6990364c90e34678f5e2ec2666c099e621103fe96115e3c2c1280' 'affiliate-monitor.service 268c6bbed2e5849067c2a7dd4f04d1e7eec7defac8ad887ce63f59aa267c228e' 'affiliate-monitor.timer 0a5f61409ad532676038f16a0b600faa7ee02940190858eed1d9d0fd584c37cf'; do set -- $pair; test "$(sha256sum "$REVIEW/$1" | awk '{print $1}')" = "$2" || die "monitor hash mismatch $1"; done
MONITOR_START=$(date --iso-8601=seconds); systemctl start affiliate-monitor.service; systemctl is-active --quiet affiliate-monitor.timer; sleep 2; journalctl -u affiliate-monitor.service --since "$MONITOR_START" --no-pager | grep -q 'affiliate-monitor ok' || die 'monitor success not observed'
test "$(storage)" = "$BEFORE"; test "$("${DOCKER[@]}" exec "$DB" sh -ceu 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "select version_num from public.alembic_version"')" = "$EXPECTED_REVISION"; wait_http http://127.0.0.1:8000/health; wait_http http://127.0.0.1:8000/ready; wait_pipeline "$beat_started"; wait_http http://127.0.0.1:3000/; test "$(sid celery-worker)" != ""; test "$(sid celery-beat)" != ""; log 'PASS: FINAL OPERATIONAL DEPLOYMENT COMPLETE'
