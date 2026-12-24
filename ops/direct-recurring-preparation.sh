#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
export PATH=/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C HOME=/nonexistent

readonly SCRIPT=/usr/local/sbin/affiliate-recurring-preparation.sh
readonly SCRIPT_HASH=60ef26e55fd2b29180fe8ea6985cde04eefa5b3de298df4b61eb159e2fcdf7ea
readonly TOKEN=/var/lib/affiliate-final-deployment/automation-owner-token
readonly ADMIN_ENV=/home/abedallahj/.config/affiliate-maintenance/admin.env
readonly STATE=/var/lib/affiliate-recurring-preparation
TOKEN_CREATED=0
PREPARED=0
VERIFIED=0
ROLLBACK_VERIFIED=0
INTERRUPTED=0

canon_exec() {
  resolved=$(readlink -e "$1")
  test -f "$resolved" && test ! -L "$resolved"
  test "$(stat -c '%u' "$resolved")" = 0
  mode=$(stat -c '%a' "$resolved")
  (( (8#$mode & 8#0022) == 0 ))
  printf '%s\n' "$resolved"
}

PYTHON=$(canon_exec /usr/bin/python3)
BASH=$(canon_exec /bin/bash)

step() { printf 'DIRECT_INSTALLER_STEP=%s\n' "$1"; }

make_token() {
  test -f "$ADMIN_ENV" && test ! -L "$ADMIN_ENV"
  test "$(stat -c '%u:%a' "$ADMIN_ENV")" = "1000:600"
  test ! -e "$TOKEN"
  "$PYTHON" - "$ADMIN_ENV" "$TOKEN" <<'PY'
import json, os, pathlib, shlex, stat, sys, urllib.parse, urllib.request
env_path, token_path = sys.argv[1:]
values = {}
for line in pathlib.Path(env_path).read_text().splitlines():
    if "=" in line and not line.lstrip().startswith("#"):
        key, value = line.split("=", 1)
        if key in {"ADMIN_EMAIL", "ADMIN_PASSWORD"}:
            values[key] = shlex.split(value, comments=False, posix=True)[0]
if set(values) != {"ADMIN_EMAIL", "ADMIN_PASSWORD"}:
    raise SystemExit("authentication source invalid")
body = urllib.parse.urlencode({
    "username": values["ADMIN_EMAIL"],
    "password": values["ADMIN_PASSWORD"],
}).encode()
request = urllib.request.Request(
    "http://127.0.0.1:8000/api/v1/auth/login",
    data=body,
    headers={"Content-Type": "application/x-www-form-urlencoded"},
)
with urllib.request.urlopen(request, timeout=20) as response:
    token = json.load(response).get("access_token")
if not isinstance(token, str) or not token:
    raise SystemExit("authentication failed")
fd = os.open(token_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
try:
    os.fchown(fd, 0, 0)
    os.write(fd, token.encode())
finally:
    os.close(fd)
PY
  TOKEN_CREATED=1
}

rollback() {
  test "$PREPARED" = 1 || return 0
  test "$ROLLBACK_VERIFIED" = 0 || return 0
  step rollback_recurring
  if "$BASH" "$SCRIPT" --rollback; then
    ROLLBACK_VERIFIED=1
    return 0
  fi
  return 1
}

cleanup() {
  if test "$TOKEN_CREATED" = 1 && test -e "$TOKEN"; then
    test "$(stat -c '%u:%a' "$TOKEN")" = "0:600"
    rm -f "$TOKEN"
  fi
  test ! -e "$TOKEN"
}

on_signal() {
  INTERRUPTED=1
}

on_exit() {
  rc=$?
  trap - EXIT INT TERM HUP
  if test "$PREPARED" = 1 && test "$ROLLBACK_VERIFIED" = 0; then
    if rollback; then
      echo DIRECT_PRODUCTION_ROLLBACK=PASS
    else
      echo DIRECT_PRODUCTION_ROLLBACK=FAILED
      echo DIRECT_RECOVERY_EVIDENCE=PRESERVED
      rc=1
    fi
  fi
  cleanup || rc=1
  exit "$rc"
}

trap on_exit EXIT
trap on_signal INT TERM HUP

test "$(id -u)" = 0
test "$(hostname -s)" = affiliate-server
test -f "$SCRIPT" && test ! -L "$SCRIPT"
test "$(stat -c '%u:%a' "$SCRIPT")" = "0:755"
test "$(sha256sum "$SCRIPT" | awk '{print $1}')" = "$SCRIPT_HASH"
test ! -e "$TOKEN"

step authenticate
make_token
step prepare_recurring
"$BASH" "$SCRIPT"
PREPARED=1
test "$INTERRUPTED" = 0

step verify_recurring
"$BASH" "$SCRIPT" --verify
VERIFIED=1
test "$INTERRUPTED" = 0

step complete
cleanup
trap - EXIT INT TERM HUP
echo DIRECT_RECURRING_PREPARATION=PASS

