#!/usr/bin/env bash
# One owner-authenticated, closed-baseline deployment entry point.
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C HOME=/nonexistent

readonly RELEASE_ROOT=/var/lib/affiliate-releases
readonly CONFIG_ROOT=/var/lib/affiliate-release-config
readonly STATE=/var/lib/affiliate-direct-deployment
readonly PROJECT=affiliate-home
readonly DOCKER=(/usr/bin/docker --host=unix:///run/docker.sock)
readonly LOG="$STATE/deployment-$(date -u +%Y%m%dT%H%M%SZ).log"

CANDIDATE='' CURRENT_REVISION='' TARGET_REVISION='' START_AUTOMATION=0
RELEASE='' CONFIG_FILE='' STAGE='' COMPOSE=()
DB='' REDIS='' API='' FRONTEND='' WORKER='' BEAT=''
BACKUP='' DEPLOY_STARTED=0 MIGRATION_APPLIED=0 PHASE=preflight

usage() {
  printf 'usage: %s --release <40-hex-commit> --current-revision <revision> --target-revision <revision> [--start-automation-services]\n' "$0" >&2
  exit 2
}
log() { printf '%s %s\n' "$(date -u +%FT%TZ)" "$*" | tee -a "$LOG"; }
die() { log "result=BLOCKED reason=$*"; exit 1; }

while (($#)); do
  case "$1" in
    --release) (($# >= 2)) || usage; CANDIDATE=$2; shift 2 ;;
    --current-revision) (($# >= 2)) || usage; CURRENT_REVISION=$2; shift 2 ;;
    --target-revision) (($# >= 2)) || usage; TARGET_REVISION=$2; shift 2 ;;
    --start-automation-services) START_AUTOMATION=1; shift ;;
    *) usage ;;
  esac
done
[[ "$CANDIDATE" =~ ^[0-9a-f]{40}$ ]] || usage
[[ "$CURRENT_REVISION" =~ ^[0-9]+$ && "$TARGET_REVISION" =~ ^[0-9]+$ ]] || usage
((10#$TARGET_REVISION > 10#$CURRENT_REVISION)) || die 'target revision must be newer than current revision'

RELEASE="$RELEASE_ROOT/$CANDIDATE"
CONFIG_FILE="$CONFIG_ROOT/$CANDIDATE.env"
STAGE="$STATE/source-$CANDIDATE"

docker() { "${DOCKER[@]}" "$@"; }
compose() { "${COMPOSE[@]}" "$@"; }

running_id() {
  local service=$1 ids
  mapfile -t ids < <(docker ps -q --no-trunc --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=$service")
  (( ${#ids[@]} == 1 )) || die "expected one running $service container"
  printf '%s\n' "${ids[0]}"
}
any_id() {
  local service=$1 ids
  mapfile -t ids < <(docker ps -aq --no-trunc --filter "label=com.docker.compose.project=$PROJECT" --filter "label=com.docker.compose.service=$service")
  (( ${#ids[@]} <= 1 )) || die "multiple $service containers found"
  (( ${#ids[@]} == 1 )) && printf '%s\n' "${ids[0]}"
}
env_value() {
  docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$1" |
    awk -F= -v key="$2" '$1 == key {sub(/^[^=]*=/, ""); print; found=1} END {if (!found) exit 1}'
}
gate() {
  local actual
  actual=$(env_value "$1" "$2" 2>/dev/null || true)
  [[ "$actual" == "$3" ]] || die "$2 is not $3"
}
assert_closed() {
  local container
  for container in "$API" "$WORKER" "$BEAT"; do
    [[ -n "$container" ]] || continue
    gate "$container" AUTOMATION_EXECUTION_ENABLED false
    gate "$container" AUTOMATION_WORKSPACE_ACTIVATION_ENABLED false
    gate "$container" AUTOMATION_EMERGENCY_STOP true
  done
}
assert_latch_absent() {
  local redis_db
  redis_db=$(env_value "$API" REDIS_DB 2>/dev/null || printf '0')
  [[ "$(docker exec "$REDIS" redis-cli --raw -n "$redis_db" EXISTS product-a:automation:execution-enabled | tr -d '[:space:]')" == 0 ]] || die 'Redis execution latch is present'
}
db_query() {
  docker exec "$DB" sh -ceu 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -At -c "$1"' sh "$1"
}
wait_http() {
  local url=$1
  for _ in $(seq 1 60); do
    curl --noproxy '*' -fsS --max-time 5 "$url" >/dev/null && return 0
    sleep 2
  done
  return 1
}
verify_restore() {
  local pg_image pg_uid pg_gid
  pg_image=$(docker inspect -f '{{.Config.Image}}' "$DB")
  pg_uid=$(docker exec "$DB" id -u postgres); pg_gid=$(docker exec "$DB" id -g postgres)
  [[ "$pg_uid" != 0 && "$pg_gid" != 0 ]] || die 'PostgreSQL restore user must be non-root'
  docker run -i --pull=never --rm --network=none --read-only --user "$pg_uid:$pg_gid" \
    --cap-drop=ALL --security-opt=no-new-privileges \
    --tmpfs /tmp:rw,noexec,nosuid,nodev,size=512m \
    --tmpfs /var/lib/postgresql/data:rw,noexec,nosuid,nodev,size=512m,uid="$pg_uid",gid="$pg_gid",mode=0700 \
    -e EXPECTED_REVISION="$CURRENT_REVISION" --entrypoint /bin/sh "$pg_image" -ceu '
      cat >/tmp/backup.dump
      initdb -D /var/lib/postgresql/data -A trust -U restore >/dev/null
      pg_ctl -D /var/lib/postgresql/data -o "-k /tmp" -w start >/dev/null
      createdb -h /tmp -U restore restored
      pg_restore --exit-on-error --no-owner --no-acl -h /tmp -U restore -d restored /tmp/backup.dump >/dev/null
      test "$(psql -At -h /tmp -U restore -d restored -c "select version_num from public.alembic_version")" = "$EXPECTED_REVISION"
    ' < "$BACKUP"
}
rollback_application_images() {
  [[ -s "$STATE/rollback-images.tsv" ]] || { log 'rollback=unavailable image metadata missing'; return 1; }
  local override="$STATE/rollback.override.yml" api_image frontend_image
  api_image=$(awk '$1 == "api" {print $2}' "$STATE/rollback-images.tsv")
  frontend_image=$(awk '$1 == "frontend" {print $2}' "$STATE/rollback-images.tsv")
  cat > "$override" <<EOF
services:
  api: {image: $api_image, build: null, environment: &closed {AUTOMATION_EXECUTION_ENABLED: "false", AUTOMATION_WORKSPACE_ACTIVATION_ENABLED: "false", AUTOMATION_EMERGENCY_STOP: "true"}}
  frontend: {image: $frontend_image, build: null}
EOF
  local rb=("${COMPOSE[@]}" -f "$override")
  "${rb[@]}" stop celery-beat celery-worker >/dev/null 2>&1 || true
  "${rb[@]}" up -d --no-deps --no-build --pull never --force-recreate api frontend >/dev/null
  wait_http http://127.0.0.1:8000/ready || return 1
  log 'rollback=application-images-restored database=unchanged-owner-review-required'
}
on_error() {
  local rc=$?
  log "result=FAIL phase=$PHASE exit=$rc"
  ((DEPLOY_STARTED == 1)) && rollback_application_images || true
  ((MIGRATION_APPLIED == 1)) && log 'database_recovery=owner-authorization-required no-destructive-downgrade-attempted'
  exit "$rc"
}
trap on_error ERR INT TERM HUP

[[ "$(id -u)" == 0 ]] || die 'run through one owner-authenticated sudo invocation'
[[ "$(hostname -s)" == affiliate-server ]] || die 'unexpected host'
mkdir -p "$STATE"; chmod 0700 "$STATE"; install -o root -g root -m 0600 /dev/null "$LOG"
exec 9>"$STATE/deployment.lock"; flock -n 9 || die 'deployment already active'

[[ -d "$RELEASE" && "$(git -C "$RELEASE" rev-parse HEAD)" == "$CANDIDATE" ]] || die 'release commit is not present'
[[ -z "$(git -C "$RELEASE" status --porcelain)" ]] || die 'release checkout is not clean'
[[ "$(stat -c '%u' "$RELEASE")" == 0 ]] || die 'release checkout must be root-owned'
[[ -z "$(find "$RELEASE" -type f -perm /022 -print -quit)" ]] || die 'release contains writable files'
[[ ! -e "$RELEASE/.env" ]] || die 'release contains credentials'
[[ -f "$CONFIG_FILE" && "$(stat -c '%u:%a' "$CONFIG_FILE")" == 0:600 ]] || die 'protected release config missing or unsafe'
rm -rf -- "$STAGE"; mkdir -p "$STAGE"
git -C "$RELEASE" fsck --no-progress --strict >/dev/null
git -C "$RELEASE" archive "$CANDIDATE" | tar -x -C "$STAGE"
chown -R root:root "$STAGE"; chmod -R a-w "$STAGE"
[[ -z "$(find "$STAGE" -type l -print -quit)" ]] || die 'staged source contains symlink'
install -o root -g root -m 0600 "$CONFIG_FILE" "$STAGE/.env"
printf '.env\n' > "$STAGE/.dockerignore"; chmod 0600 "$STAGE/.dockerignore"

COMPOSE=("${DOCKER[@]}" compose --project-name "$PROJECT" --project-directory "$STAGE" --profile automation --profile migration --env-file "$STAGE/.env" -f "$STAGE/docker-compose.supervised.yml" -f "$STAGE/docker-compose.automation.yml")
cat > "$STATE/closed.override.yml" <<EOF
services:
  api: {image: affiliate-platform-backend:$CANDIDATE, build: null, environment: &closed {AUTOMATION_EXECUTION_ENABLED: "false", AUTOMATION_WORKSPACE_ACTIVATION_ENABLED: "false", AUTOMATION_EMERGENCY_STOP: "true", AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED: "true", AUTOMATION_AI_BUDGET_ENABLED: "true", ALIEXPRESS_MAX_RETRIES: "0", AI_MAX_ATTEMPTS: "1", TELEGRAM_MAX_RETRIES: "0"}}
  frontend: {image: affiliate-platform-frontend:$CANDIDATE, build: null}
  migrate: {image: affiliate-platform-backend:$CANDIDATE, build: null}
  celery-worker: {image: affiliate-platform-backend:$CANDIDATE, build: null, environment: *closed}
  celery-beat: {image: affiliate-platform-backend:$CANDIDATE, build: null, environment: *closed}
EOF
COMPOSE+=( -f "$STATE/closed.override.yml" )
for service in api frontend db redis migrate celery-worker celery-beat; do compose config --services | grep -qx "$service" || die "Compose lacks $service"; done
find "$STAGE/alembic/versions" -maxdepth 1 -name "${TARGET_REVISION}_*.py" -print -quit | grep -q . || die 'target migration is not in the approved release'
DB=$(running_id db); REDIS=$(running_id redis); API=$(running_id api); FRONTEND=$(running_id frontend)
WORKER=$(any_id celery-worker || true); BEAT=$(any_id celery-beat || true)
assert_closed; assert_latch_absent
[[ "$(db_query 'select version_num from public.alembic_version')" == "$CURRENT_REVISION" ]] || die 'unexpected current database revision'
log "phase=preflight result=pass current_revision=$CURRENT_REVISION target_revision=$TARGET_REVISION beat_present=$([[ -n "$BEAT" ]] && echo true || echo false) worker_present=$([[ -n "$WORKER" ]] && echo true || echo false)"

PHASE=suspend-services
compose stop celery-beat celery-worker >/dev/null 2>&1 || true
log 'phase=suspend-services result=pass scheduler=stopped'

PHASE=backup; BACKUP="$STATE/pre-$CANDIDATE.dump"
docker exec "$DB" sh -ceu 'pg_dump -Fc --no-owner --no-acl -U "$POSTGRES_USER" -d "$POSTGRES_DB"' > "$BACKUP"
[[ -s "$BACKUP" ]] || die 'backup is empty'; docker exec -i "$DB" pg_restore --list < "$BACKUP" >/dev/null
verify_restore; sha256sum "$BACKUP" > "$BACKUP.sha256"
log 'phase=backup result=pass integrity=verified isolated_restore=verified'

PHASE=preserve-images; : > "$STATE/rollback-images.tsv"
for entry in "api:$API" "frontend:$FRONTEND" "celery-worker:$WORKER" "celery-beat:$BEAT"; do
  role=${entry%%:*}; cid=${entry#*:}; [[ -n "$cid" ]] || continue
  old=$(docker inspect -f '{{.Image}}' "$cid"); docker image inspect "$old" >/dev/null
  tag="affiliate-platform-rollback:$role-$(date -u +%Y%m%dT%H%M%SZ)"; docker tag "$old" "$tag"
  printf '%s %s\n' "$role" "$tag" >> "$STATE/rollback-images.tsv"
done
chmod 0600 "$STATE/rollback-images.tsv"; log 'phase=preserve-images result=pass'

PHASE=build
docker build --pull=false --file "$STAGE/Dockerfile" --tag "affiliate-platform-backend:$CANDIDATE" "$STAGE" >/dev/null
docker build --pull=false --file "$STAGE/frontend/Dockerfile" --tag "affiliate-platform-frontend:$CANDIDATE" --build-arg NEXT_PUBLIC_API_URL=http://127.0.0.1:8000/api/v1 "$STAGE/frontend" >/dev/null
docker image inspect "affiliate-platform-backend:$CANDIDATE" "affiliate-platform-frontend:$CANDIDATE" >/dev/null; log 'phase=build result=pass'

PHASE=migration; MIGRATION_APPLIED=1; compose run --rm --no-deps migrate alembic upgrade "$TARGET_REVISION" >/dev/null
[[ "$(db_query 'select version_num from public.alembic_version')" == "$TARGET_REVISION" ]] || die 'target database revision not reached'
log "phase=migration result=pass target_revision=$TARGET_REVISION"

PHASE=deploy; DEPLOY_STARTED=1
compose stop celery-beat celery-worker >/dev/null 2>&1 || true
compose up -d --no-deps --no-build --pull never --force-recreate api frontend >/dev/null
wait_http http://127.0.0.1:8000/ready || die 'API readiness failed'; wait_http http://127.0.0.1:3000/ || die 'frontend readiness failed'
API=$(running_id api); FRONTEND=$(running_id frontend); WORKER=$(any_id celery-worker || true); BEAT=$(any_id celery-beat || true)
assert_closed; assert_latch_absent
if ((START_AUTOMATION == 1)); then
  [[ -n "$WORKER" && -n "$BEAT" ]] || die 'supervised startup requested but Worker or Beat is absent'
  compose up -d --no-deps --no-build --pull never --force-recreate celery-worker celery-beat >/dev/null
  WORKER=$(running_id celery-worker); BEAT=$(running_id celery-beat); assert_closed; assert_latch_absent
  log 'automation_services=started supervised=true execution_gates=closed'
else
  log 'automation_services=not-started execution_gates=closed'
fi

PHASE=final-verification
[[ "$(db_query 'select version_num from public.alembic_version')" == "$TARGET_REVISION" ]] || die 'final database revision mismatch'
wait_http http://127.0.0.1:8000/health || die 'API health failed'; wait_http http://127.0.0.1:8000/ready || die 'API readiness failed'; wait_http http://127.0.0.1:3000/ || die 'frontend health failed'
assert_closed; assert_latch_absent
printf 'DEPLOYMENT_RESULT=PASS\nRELEASE=%s\nCURRENT_REVISION=%s\nTARGET_REVISION=%s\nAUTOMATION_SERVICES_STARTED=%s\nEXECUTION_GATES=CLOSED\nREDIS_EXECUTION_LATCH=ABSENT\nBACKUP=VERIFIED\n\n' "$CANDIDATE" "$CURRENT_REVISION" "$TARGET_REVISION" "$START_AUTOMATION" | tee -a "$LOG"
