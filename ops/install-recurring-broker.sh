#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C HOME=/nonexistent

REPO=/home/abedallahj/projects/affiliate-platform-api
BROKER_SRC=$REPO/ops/affiliate_maintenance_broker.py
RECURRING_SRC=$REPO/ops/affiliate-recurring-preparation.sh
BROKER_DST=/usr/local/lib/affiliate-maintenance-broker.py
RECURRING_DST=/usr/local/sbin/affiliate-recurring-preparation.sh
STATE=/var/lib/affiliate-recurring-preparation
TOKEN=/var/lib/affiliate-final-deployment/automation-owner-token
SOCKET=/run/affiliate-maintenance/broker.sock
BROKER_HASH=c248491a839336e1615ddd6b93b410785d4493aa0c8809d1b57e05ceef8de542
RECURRING_HASH=60ef26e55fd2b29180fe8ea6985cde04eefa5b3de298df4b61eb159e2fcdf7ea

canon_exec() {
  resolved=$(readlink -e "$1")
  test -f "$resolved" && test ! -L "$resolved"
  test "$(stat -c '%u' "$resolved")" = 0
  mode=$(stat -c '%a' "$resolved")
  (( (8#$mode & 8#0022) == 0 ))
  printf '%s\n' "$resolved"
}

PYTHON=$(canon_exec /usr/bin/python3)
INSTALL=$(canon_exec /usr/bin/install)
SHA256=$(canon_exec /usr/bin/sha256sum)
RUNUSER=$(canon_exec /usr/sbin/runuser)
SETSID=$(canon_exec /usr/bin/setsid)

step() { printf 'INSTALLER_STEP=%s\n' "$1"; }

step canonical_executables
step host_identity
test "$(id -u)" = 0
test "$(hostname -s)" = affiliate-server
step state_directory
mkdir -p "$STATE"
chmod 0700 "$STATE"

step protected_directories
for d in /usr/local /usr/local/lib /usr/local/sbin /var/lib "$STATE"; do
  test ! -L "$d"
  test "$(stat -c '%u' "$d")" = 0
  mode=$(stat -c '%a' "$d")
  (( (8#$mode & 8#0022) == 0 ))
done

step session_absence
test ! -e "$SOCKET"
test ! -e "$TOKEN"

step process_scan
for p in /proc/[0-9]*; do
  test -r "$p/cmdline" || continue
  pid=$(basename "$p")
  exe=$(readlink -e "$p/exe" 2>/dev/null || true)
  args=$(tr '\0' ' ' < "$p/cmdline" 2>/dev/null || true)
  uid=$(awk '/^Uid:/{print $2}' "$p/status" 2>/dev/null || true)
  start=$(awk '{print $22}' "$p/stat" 2>/dev/null || true)
  expected="$PYTHON /usr/local/lib/affiliate-maintenance-broker.py --serve --peer-uid 1000 --peer-gid 1000 --lifetime 3600"
  if test "$exe" = "$PYTHON" && test "$args" = "$expected"; then
    test "$uid" != 0
    kill -TERM "$pid"
    for n in $(seq 1 20); do
      test ! -e "/proc/$pid/stat" && break
      now=$(awk '{print $22}' "/proc/$pid/stat" 2>/dev/null || true)
      test "$now" != "$start" && break
      sleep .25
    done
    test ! -e "/proc/$pid/stat" || test "$(awk '{print $22}' "/proc/$pid/stat" 2>/dev/null || true)" != "$start"
  fi
done

step transaction_directory
TXN=$(mktemp -d "$STATE/.install-transaction.XXXXXX")
chmod 0700 "$TXN"
BROKER_PID=
SESSION_SOCKET=0
SESSION_TOKEN=0
MUTATION_STARTED=0
ROLLBACK_VERIFIED=0
INTERRUPTED=0
SUCCESS=0
PRESERVE_RECOVERY=0
CLEANUP_STARTED=0
HAD_BROKER=0
HAD_RECURRING=0

step preserve_installed_artifacts
if test -e "$BROKER_DST"; then
  test "$(stat -c '%u:%a' "$BROKER_DST")" = 0:755
  HAD_BROKER=1
  "$INSTALL" -o root -g root -m 0755 "$BROKER_DST" "$TXN/broker.previous"
  test -e "$STATE/previous-maintenance-broker.py" || "$INSTALL" -o root -g root -m 0600 "$BROKER_DST" "$STATE/previous-maintenance-broker.py"
fi

if test -e "$RECURRING_DST"; then
  test "$(stat -c '%u:%a' "$RECURRING_DST")" = 0:755
  HAD_RECURRING=1
  "$INSTALL" -o root -g root -m 0755 "$RECURRING_DST" "$TXN/recurring.previous"
  test -e "$STATE/previous-recurring-preparation.sh" || "$INSTALL" -o root -g root -m 0600 "$RECURRING_DST" "$STATE/previous-recurring-preparation.sh"
fi

stage_file() {
  "$PYTHON" - "$1" "$2" "$3" <<'PY'
import hashlib, os, stat, sys
source, target, expected = sys.argv[1:]
fd = os.open(source, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
try:
    info = os.fstat(fd)
    if not stat.S_ISREG(info.st_mode):
        raise SystemExit("source is not regular")
    data = bytearray()
    while True:
        chunk = os.read(fd, 1048576)
        if not chunk:
            break
        data.extend(chunk)
finally:
    os.close(fd)
if hashlib.sha256(data).hexdigest() != expected:
    raise SystemExit("source hash mismatch")
out = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o755)
try:
    os.fchmod(out, 0o755)
    os.fchown(out, 0, 0)
    view = memoryview(data)
    while view:
        count = os.write(out, view)
        view = view[count:]
finally:
    os.close(out)
with open(target, "rb") as stream:
    if hashlib.sha256(stream.read()).hexdigest() != expected:
        raise SystemExit("staged hash mismatch")
PY
}

restore_installation() {
  if test "$HAD_BROKER" = 1; then
    "$INSTALL" -o root -g root -m 0755 "$TXN/broker.previous" "$BROKER_DST"
  else
    rm -f "$BROKER_DST"
  fi
  if test "$HAD_RECURRING" = 1; then
    "$INSTALL" -o root -g root -m 0755 "$TXN/recurring.previous" "$RECURRING_DST"
  else
    rm -f "$RECURRING_DST"
  fi
}

broker_call() {
  operation=$1
  result=$TXN/$operation.json
  rc=0
  "$SETSID" "$RUNUSER" -u abedallahj -- env HOME=/home/abedallahj "$PYTHON" "$REPO/ops/request_affiliate_maintenance.py" "$operation" >"$result" 2>/dev/null || rc=$?
  if test -s "$result"; then
    "$PYTHON" - "$operation" "$result" "$rc" <<'PY'
import json, sys
operation, path, rc = sys.argv[1:]
try:
    with open(path, encoding="utf-8") as stream:
        result = json.load(stream)
except Exception:
    print(f"INSTALLER_BROKER_OPERATION={operation} STATE=NO_RESULT CODE=CLIENT_{rc}")
    raise SystemExit(1)
state = result.get("state", "DIRECT")
code = result.get("code", "OK" if result.get("ok") is True else "FAILED")
evidence = result.get("evidence") if isinstance(result.get("evidence"), dict) else {}
fields = " ".join(f"{key.upper()}={evidence.get(key, 'NA')}" for key in ("failed_phase", "script_exit_code", "error_code", "last_successful_checkpoint", "retry_eligibility"))
print(f"INSTALLER_BROKER_OPERATION={operation} STATE={state} CODE={code} {fields}")
if operation in {"diagnostics", "verify_artifacts"}:
    ok = result.get("ok") is True
else:
    ok = result.get("ok") is True and state == "completed" and code == "completed"
raise SystemExit(0 if ok else 1)
PY
  else
    echo "INSTALLER_BROKER_OPERATION=$operation STATE=NO_RESULT CODE=CLIENT_$rc"
    return 1
  fi
}

rollback_production() {
  test "$MUTATION_STARTED" = 1 || return 0
  test "$ROLLBACK_VERIFIED" = 0 || return 0
  step rollback_recurring
  if broker_call rollback_recurring; then
    ROLLBACK_VERIFIED=1
    return 0
  fi
  PRESERVE_RECOVERY=1
  return 1
}

cleanup() {
  test "$CLEANUP_STARTED" = 0 || return 0
  CLEANUP_STARTED=1
  failed=0
  if test -n "$BROKER_PID"; then
    kill -TERM "$BROKER_PID" 2>/dev/null || true
    wait "$BROKER_PID" 2>/dev/null || true
  fi
  if test "$SESSION_SOCKET" = 1 && test -e "$SOCKET"; then rm -f "$SOCKET"; fi
  test ! -e "$SOCKET" || failed=1
  if test "$SESSION_TOKEN" = 1 && test -e "$TOKEN"; then rm -f "$TOKEN"; fi
  test ! -e "$TOKEN" || failed=1
  test "$INTERRUPTED" = 0 || failed=1
  if test "$SUCCESS" != 1 || test "$failed" = 1; then restore_installation; fi
  if test "$PRESERVE_RECOVERY" = 0 && test "$failed" = 0; then
    rm -f "$TXN"/*.json "$TXN"/*.staged "$TXN"/*.previous
    rmdir "$TXN" 2>/dev/null || true
  fi
  test "$failed" = 0
}

on_signal() { INTERRUPTED=1; }

on_exit() {
  rc=$?
  trap - EXIT INT TERM HUP
  step cleanup
  if test "$MUTATION_STARTED" = 1 && test "$ROLLBACK_VERIFIED" = 0; then
    rollback_production || rc=1
  fi
  cleanup || rc=1
  exit "$rc"
}

trap on_exit EXIT
trap on_signal INT TERM HUP

step artifact_stage
stage_file "$BROKER_SRC" "$TXN/broker.staged" "$BROKER_HASH"
stage_file "$RECURRING_SRC" "$TXN/recurring.staged" "$RECURRING_HASH"
step artifact_install
"$INSTALL" -o root -g root -m 0755 "$TXN/broker.staged" "$BROKER_DST"
"$INSTALL" -o root -g root -m 0755 "$TXN/recurring.staged" "$RECURRING_DST"
test "$("$SHA256" "$BROKER_DST" | awk '{print $1}')" = "$BROKER_HASH"
test "$("$SHA256" "$RECURRING_DST" | awk '{print $1}')" = "$RECURRING_HASH"

step broker_start
"$PYTHON" "$BROKER_DST" --serve --peer-uid 1000 --peer-gid 1000 --lifetime 3600 &
BROKER_PID=$!
for n in $(seq 1 20); do
  test -S "$SOCKET" && break
  sleep 1
done
test -S "$SOCKET"
SESSION_SOCKET=1

step diagnostics
broker_call diagnostics
step artifact_verify
broker_call verify_artifacts

test "$INTERRUPTED" = 0
MUTATION_STARTED=1
SESSION_TOKEN=1

step prepare_recurring
broker_call prepare_recurring
test "$INTERRUPTED" = 0
step verify_recurring
broker_call verify_recurring
test "$INTERRUPTED" = 0

SUCCESS=1
trap - EXIT INT TERM HUP
cleanup
echo O1_5A_RECURRING_PREPARATION=PASS

