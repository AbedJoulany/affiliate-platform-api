# Affiliate Platform API — Server & Operations Guide

Document version: 1.3
Date: 2026-12-29
Scope: Product A MVP operations

This guide is the operational reference for the existing MVP. It records only
procedures supported by the implementation or accepted operational evidence.
Where a procedure is not established, it is explicitly marked unverified or
blocked.

Related status: [Project Overview & Current Status](PROJECT_STATUS.md).

Evidence boundary: this guide describes supported procedures and accepted
historical evidence. It does not establish current Ubuntu health. Production
access, deployment, migrations, live provider calls, and automation activation
remain explicit owner-approval actions.

## A. Operational overview

Keep these actions separate:

1. Starting the Ubuntu server boots affiliate-server.
2. Starting application services runs the Frontend, API, PostgreSQL, Redis,
   Celery Worker, and Celery Beat.
3. Enabling automated marketing execution opens a separate fail-closed
   authorization boundary.

The website, database, Worker, and Beat may remain running while automated
execution is disabled. A saved policy or healthy Worker/Beat does not authorize
discovery, AI generation, queueing, or publishing.

## B. Production environment

The accepted server is the headless Ubuntu 24.04 LTS host affiliate-server.
Application services are loopback-bound and accessed through SSH tunneling.

- Current integration source baseline: `5ba5cd66692e421b20a2cf6d6bb1a5f8f2c330f1`.
  The current development candidate is
  `63cca7de5ef769857ebffa21af9385413451923c`. Neither is a production
  deployment claim. The last accepted production deployment remains
  `50abd93408c4ba040f2485991eab4c9eaadf49be`.
- Development checkout: /home/abedallahj/projects/affiliate-platform-api-dev-v1.0.0.
- Development reference: v1.0.0-mvp at
  e3b8bcdf36aef4d94f5446be161851a0198520c5.
- Production Compose project: affiliate-home.
- Database baseline: Alembic revision 027.

The deployment procedure requires a root-owned clean release checkout under
`/var/lib/affiliate-releases/<full-commit-sha>` and a root-owned `0600`
environment file under `/var/lib/affiliate-release-config/<full-commit-sha>.env`.
It archives the exact commit into an immutable deployment stage under
`/var/lib/affiliate-direct-deployment/source-<candidate>`. Do not treat any
stage as an editable checkout.

Compose configurations:

- docker-compose.yml is development-only. It exposes broad host ports and the
  API command includes an implicit migration; do not use it for routine
  production startup.
- docker-compose.supervised.yml runs loopback-bound Frontend, API, PostgreSQL,
  and Redis. Its migration profile is an explicit release action.
- docker-compose.automation.yml adds exactly one Worker at concurrency 1 and
  one Beat, with no host ports and no migration command.

The accepted production composition uses the supervised and automation files
plus a deployment-created closed-gates override.

| Service | Compose name | Local address or role |
| --- | --- | --- |
| Frontend | frontend | 127.0.0.1:3000 |
| API | api | 127.0.0.1:8000 |
| PostgreSQL | db | 127.0.0.1:5432 |
| Redis | redis | 127.0.0.1:6379 |
| Celery Worker | celery-worker | internal Compose service |
| Celery Beat | celery-beat | internal Compose service |

API health endpoints are /health, /ready, and /worker/health. API routes use
the /api/v1 base; API documentation is /docs.

Production configuration is supplied through protected server-side .env and
credential files. The accepted deployment references
/home/abedallahj/.config/affiliate-maintenance/admin.env and systemd
LoadCredential for separate administrator alerts. Never copy these files,
credentials, or tokens into Git, the frontend, or this guide.

Routine operators need the owner's approved SSH key and regular account.
Root/sudo access is restricted to owner-approved deployment and systemd
procedures; this guide creates no new privilege.

## C. Accessing the website

The accepted production UI uses a two-port SSH tunnel. The frontend bundle has
the build-time API URL `http://127.0.0.1:8000/api/v1`; changing the container's
runtime environment does not change that already-built browser bundle.

Use the owner's existing SSH configuration with:

    ssh -4 -N \
      -L 13000:127.0.0.1:3000 \
      -L 8000:127.0.0.1:8000 \
      abedallahj@affiliate-server.local

Open `http://127.0.0.1:13000` in the browser. The origin must use
`127.0.0.1:13000` exactly: `localhost:13000` and other forwarded frontend
ports are not in the accepted production CORS origin set.

The tunnel requirements are:

1. Connect to affiliate-server.
2. Forward remote 127.0.0.1:3000 to local port 13000.
3. Forward remote 127.0.0.1:8000 to local port 8000.
4. Open the forwarded frontend address in a local browser.
5. Log in through the normal login page.
6. Select the intended workspace. Workspace-scoped requests use the
   X-Workspace-Id header.
7. Open /automation/settings for policy and activation-state controls, or
   /automation/operations for runs, reservations, budgets, audit, and safe
   operator actions.

The API must allow the exact browser origin `http://127.0.0.1:13000` through
its restricted CORS configuration. Do not broaden CORS or publish either
loopback service. If a permanent non-tunnel UI is required, rebuild the
frontend with a browser-reachable `NEXT_PUBLIC_API_URL` and obtain separate
owner approval for the corresponding CORS origin and deployment.

### C.1 Windows development and canonical Docker workflow

Windows development uses VS Code, Codex, Git, the local Python/Node toolchains,
and GitHub Actions. Docker Desktop and WSL2 are not required or part of this
workflow. Do not use production data or provider credentials in a development
checkout.

The supported Windows UI launcher is
`tools/affiliate-platform-tunnel.ps1`:

    powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\affiliate-platform-tunnel.ps1
    powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\affiliate-platform-tunnel.ps1 -Close
    powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\affiliate-platform-tunnel.ps1 -InstallShortcut

It uses the existing SSH authentication configuration, preserves host-key
verification, forwards only loopback ports 13000 and 8000, reuses a verified
matching tunnel, refuses port conflicts without stopping unrelated processes,
checks `/login` and `/health`, and opens the approved origin. It stores only a
local process identifier; it never stores credentials or requests sudo.

For local Docker development, use the supervised core layer rather than the
root development compose file:

    cp .env.example .env
    docker compose -f docker-compose.supervised.yml up -d --build db redis
    docker compose -f docker-compose.supervised.yml up -d --build api frontend
    curl --fail --silent http://127.0.0.1:8000/health
    curl --fail --silent http://127.0.0.1:8000/ready
    docker compose -f docker-compose.supervised.yml logs --tail=200 api frontend

The root `docker-compose.yml` is development-only, mounts source code, and
contains an implicit migration; it is not a production or release procedure.
The `migration` profile is a separately authorized action:

    docker compose -f docker-compose.supervised.yml --profile migration run --rm migrate

Worker and Beat remain a separate, explicit automation layer and must not be
started by core infrastructure commands:

    docker compose -f docker-compose.supervised.yml \
      -f docker-compose.automation.yml --profile automation up -d celery-worker celery-beat

Use `docker compose ... stop` for a supervised stop. Never use `down -v`,
volume deletion, broad image pruning, or database drops as routine maintenance.

The future release workflow is: scoped Windows branch, lightweight local
checks, Linux CI, reviewed merge, immutable release candidate, protected
release staging, verified backup and rollback references, separately approved
deployment/migration, then health and closed-state verification. Persistent
PostgreSQL and Redis volumes are preserved. An application-image rollback does
not roll back a database schema; recovery uses the existing verified backup and
owner-approved isolated restore sequence.

The production-installed deployment tool must be reconciled with the merged
source correction before the next authorized deployment. D2 does not modify
that installed tool or perform any production operation.

## D. Starting and stopping application services

The expected dependency order is:

PostgreSQL and Redis → API → Frontend → Worker → Beat

Exactly one Worker at concurrency 1 and exactly one Beat are required. A process
without a fresh Worker heartbeat is not operationally ready.

Read-only checks, using the confirmed production Compose paths:

    docker compose -p affiliate-home -f /confirmed/path/docker-compose.supervised.yml -f /confirmed/path/docker-compose.automation.yml --profile automation ps
    curl --noproxy '*' -fsS http://127.0.0.1:8000/health
    curl --noproxy '*' -fsS http://127.0.0.1:8000/ready
    curl --noproxy '*' -fsS http://127.0.0.1:8000/worker/health
    curl --noproxy '*' -fsS http://127.0.0.1:3000/

The Compose path is intentionally a placeholder because the accepted
production checkout path is not recorded. Do not point this command at the
development checkout.

The repository's supervised-profile startup sequence is state-changing and
does not activate automation:

    docker compose -f docker-compose.supervised.yml up -d db redis
    docker compose -f docker-compose.supervised.yml up -d api frontend

The migration profile is omitted from routine startup. Run migrations only as
a separately approved release action after a verified backup.

The optional Worker/Beat layer is also state-changing:

    docker compose -f docker-compose.supervised.yml -f docker-compose.automation.yml --profile automation up -d celery-worker celery-beat

This starts processes only; it does not authorize publishing. The exact
systemd unit for automatic post-reboot Compose startup is not in the
repository, so automatic post-reboot startup is UNVERIFIED.

For an approved supervised stop, stop Beat and Worker first:

    docker compose -f docker-compose.supervised.yml -f docker-compose.automation.yml stop celery-beat celery-worker
    docker compose -f docker-compose.supervised.yml stop api frontend
    docker compose -f docker-compose.supervised.yml stop db redis

Do not use down -v, volume deletion, broad image pruning, or database drops as
a routine stop.

## E. Starting automation manually

The website provides:

- /automation/settings: policy, destination, discovery, schedule, content, and
  the saved enabled preference.
- Register activation and Register stop actions. They call
  POST /api/v1/automation/activation/enable and
  POST /api/v1/automation/activation/disable.
- /automation/operations: runs, AI reservations, budget summaries, audit
  events, and narrowly scoped reservation actions.

The activation endpoint requires an administrator or workspace owner, the
current policy revision, an enabled saved policy, a ready destination, and a
ready AI budget. It records durable workspace activation. It does not write
the Redis execution latch.

The server gate additionally requires:

- AUTOMATION_EXECUTION_ENABLED=true.
- AUTOMATION_EMERGENCY_STOP=false.
- AUTOMATION_WORKSPACE_ACTIVATION_ENABLED=true, because
  WORKSPACE_ACTIVATION_IMPLEMENTED remains false in source.
- Explicit AI request/token budget limits with budget enforcement enabled.
- Redis key product-a:automation:execution-enabled containing enabled.
- Bounded settings matching the approved one-workspace, one-destination,
  one-request, page-size-20, 120-minute recovery boundary.

Changing environment values requires approved container recreation; editing
.env alone does not change already-running containers. The repository has no
verified regular-user command for writing the Redis latch or enabling the
production override.

Current manual automation startup is BLOCKED/PENDING verification. The accepted
closed state is:

    AUTOMATION_EXECUTION_ENABLED=false
    AUTOMATION_WORKSPACE_ACTIVATION_ENABLED=false
    AUTOMATION_EMERGENCY_STOP=true
    AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED=false

The safe current procedure is to keep services running, verify the saved policy
and destination, confirm execution_available is false, and do not set the
latch, change server flags, or recreate containers. Website-only activation is
PARTIAL: it records policy intent and durable activation, but cannot open the
global gate or Redis latch. Recurring execution is not operationally accepted.

### E.1 D3.5A pilot-scoped execution contract

The D3.5A source candidate separates process availability from execution
authorization. A continuously running Worker and exactly one continuously
running Beat are compatible with a closed pilot; neither process being healthy
authorizes provider work. In pilot mode Beat contains only the Worker heartbeat
and the due-pilot dispatcher. Generic discovery refresh and generic queue
publishing tasks are not scheduled, and direct invocations of those task
entrypoints fail closed.

Arming a pilot creates one internal Redis fence whose value is an exact,
JSON-encoded scope: pilot, workspace, policy and revision, Telegram destination,
window, eligibility/cost-authorization hash, and bounded limits. The persisted
pilot, policy, destination, host safety ceiling, and this exact fence are all
checked before discovery, AI, queue, and publication boundaries. Redis is not
the durable source of truth and a missing, stale, malformed, or inaccessible
fence stops execution.

The application lifecycle endpoints are the normal control plane: configure,
validate, arm, cancel, emergency-stop, and expired closeout. Cancellation,
emergency stop, terminal failure, capacity closeout, and expiry revoke the
pilot fence before the durable closeout is committed; failed revocation fails
closed. An expired fence cannot be resurrected by a stale worker. No recurring
sudo, environment edit, container restart, or host-level gate rewrite is part
of the application lifecycle.

This is `IMPLEMENTED` in the development candidate and requires the existing
host safety settings, migration `030`, isolated PostgreSQL/Redis/Celery
integration evidence, and owner-approved production deployment before it is
usable in production. Production remains unchanged and closed until those
gates are separately accepted.

## F. Stopping automation manually

The stop boundaries are:

1. Disable the saved policy enabled preference in /automation/settings.
2. Use Register stop, which calls the workspace activation disable endpoint.
3. Close server-side execution flags through the approved server procedure.
4. Remove or close the Redis latch
   product-a:automation:execution-enabled.
5. Set AUTOMATION_EMERGENCY_STOP=true through approved server configuration.

Website-only deactivation is PARTIAL. It can disable workspace activation but
cannot control global flags, emergency stop, or the Redis latch.

An absent or unreadable latch is fail-closed. Emergency stop and latch checks
prevent new automated submissions at the next boundary; they do not cancel an
in-flight AliExpress, Gemini, or Telegram request. They cannot reverse an
already submitted Telegram publication. An uncertain Telegram attempt remains
blocked for explicit operator inspection and must not be automatically
released or replayed.

## G. Daily automation policy

The approved single-slot policy is:

- One workspace and one Telegram destination.
- One daily slot at 18:00 in Asia/Jerusalem.
- One AliExpress discovery request and maximum 20 discovered products.
- One selected product.
- One Gemini generation attempt with Arabic content.
- Maximum one Telegram publication per daily cycle.
- Seven-day duplicate prevention.
- 120-minute missed-run recovery window.
- Zero automatic external retries and no uncertain-outcome replay.
- One Worker at concurrency 1 and one Beat.
- Target incremental financial cost: $0.

The owner controls the operating period manually. Application request/token
limits are admission controls, not provider billing guarantees or a USD cap.
The pilot lifecycle is explicit: configure/update while inactive, validate,
arm, cancel, emergency-stop, and close out after expiry. Arming still requires
the existing host controls and positive Redis latch; the UI cannot change
either one. The normal daily policy remains separate from this fixed pilot
contract.

## H. Routine monitoring

Daily checklist:

1. Verify the SSH tunnel and frontend response.
2. Check /health, /ready, and /worker/health.
3. Confirm exactly one Worker and one Beat at the expected concurrency.
4. Confirm the intended workspace policy and destination.
5. Review /automation/operations for runs, budget summary, reservations, and
   audit events.
6. Review Queue status and provider-specific publication attempts.
7. Inspect unresolved Telegram attempts before any action; never retry an
   ambiguous attempt automatically.
8. Check monitor and backup timer state and administrator alerts.
9. Keep execution closed unless a separately approved supervised run exists.

The operations page supports these read-only API resources:

    GET /api/v1/automation/runs
    GET /api/v1/automation/runs/{run_id}
    GET /api/v1/automation/ai-reservations
    GET /api/v1/automation/ai-reservations/{reservation_id}
    GET /api/v1/automation/ai-budget/summary
    GET /api/v1/automation/audit-events
    GET /api/v1/automation/telegram-attempts/unresolved
    POST /api/v1/automation/pilot
    POST /api/v1/automation/pilot/validate
    POST /api/v1/automation/pilot/arm
    POST /api/v1/automation/pilot/cancel
    POST /api/v1/automation/pilot/emergency-stop
    POST /api/v1/automation/pilot/closeout

They require authentication and the correct X-Workspace-Id.

The accepted Ubuntu monitor checks service health, backup age, disk, memory,
CPU, and available temperature sensors. The separate administrator alert path
uses a private Telegram destination, not the marketing publisher. A completely
offline host cannot be detected by the local monitor. These observations are
historical, not a current production check.

## I. Troubleshooting

| Symptom | Safe response |
| --- | --- |
| Website unavailable | Check the tunnel and frontend address, then API /health. |
| API unavailable | Check /health, Compose status, and API logs. Do not run migrations as a shortcut. |
| Database or Redis unavailable | Check /ready. Restore infrastructure only through the approved service procedure; do not write the latch during recovery. |
| Worker heartbeat missing | Check /worker/health, exactly one Worker, exactly one Beat, and logs. Never start a second scheduler. |
| Scheduled run missing | Check policy, destination, activation, server flags, emergency stop, recurring settings, latch, and Worker/Beat health. Preserve evidence; do not replay provider calls. |
| Gates block work | This is expected while the accepted closed state is active. |
| AI budget exhausted | Review reservations and budget summary. Do not raise limits or release uncertain reservations without approval. |
| AliExpress or Gemini failure | Preserve durable run/reservation evidence. Do not bypass the bounded zero-retry policy. |
| Telegram failure | Inspect the publish attempt. An ambiguous started attempt must not be automatically retried. |
| Duplicate rejection | Preserve the seven-day duplicate record; do not delete history to force a resend. |
| Reboot or power interruption | Verify service and heartbeat readiness. Treat partial or uncertain provider outcomes as requiring review. |

Do not delete runs, reservations, queue items, attempts, or audit records during
troubleshooting.

## J. Backup and recovery

The accepted Ubuntu deployment includes systemd backup service/timer artifacts.
Historical evidence records daily timer success and a successful isolated
PostgreSQL restore rehearsal. Release backups use PostgreSQL custom format,
pg_restore --list, and SHA-256 verification.

The release backup created by the accepted deployment script is
/var/lib/affiliate-direct-deployment/pre-<candidate>.dump with a companion
.sha256 file. This does not establish the separate daily timer's directory or
retention. Those details are UNVERIFIED. Supervised deployment guidance
recommends retaining pre/post-release dumps locally for at least seven days.
Encrypted off-disk backup and recovery-key custody remain deferred.

Read-only checks:

    systemctl is-enabled affiliate-monitor.timer affiliate-backup.timer
    systemctl is-active affiliate-monitor.timer affiliate-backup.timer

Production restore is state-changing and requires owner approval:

1. Stop new automation and verify the latch is absent or closed.
2. Preserve database, queue, attempt, run, reservation, and audit evidence.
3. Verify the custom archive with SHA-256 and pg_restore --list.
4. Restore first into a fresh network-isolated disposable PostgreSQL instance.
5. Verify Alembic revision 027, indexes, foreign keys, workspace integrity,
   attempt history, and affiliate URL hashes.
6. Obtain explicit approval before replacing production data.
7. After restore, verify /health, /ready, queue state, and unresolved attempts.
   Never restore an execution-enabled Redis latch.

Redis may be recreated, but it is not the durable application source of truth.
Restore can lose changes after the backup; it is not an automatic replay path.

## K. Operational security

- Use SSH key authentication and loopback-bound application services.
- Keep provider credentials, database passwords, JWT secrets, Facebook tokens,
  and alert credentials in protected server files only.
- Preserve authorization, workspace isolation, and X-Workspace-Id handling.
- Preserve the Execution Gate, Workspace Activation, Emergency Stop, Redis
  latch, AI budgets, idempotency, leases, fencing, duplicate prevention,
  audit history, and uncertain-outcome retention.
- Keep production and development checkouts, images, databases, and credentials
  separate.
- Do not add sudoers rules, privileged helpers, public ports, or service
  accounts as a routine fix.
- Do not run docker compose down -v, volume deletion, broad image pruning,
  database drops, migration downgrades, or Git reset/checkout against accepted
  evidence.

## L. Quick reference

No command in this section was executed for this documentation task.

Read-only:

    docker compose -p affiliate-home -f /confirmed/path/docker-compose.supervised.yml -f /confirmed/path/docker-compose.automation.yml --profile automation ps
    curl --noproxy '*' -fsS http://127.0.0.1:8000/health
    curl --noproxy '*' -fsS http://127.0.0.1:8000/ready
    curl --noproxy '*' -fsS http://127.0.0.1:8000/worker/health
    curl --noproxy '*' -fsS http://127.0.0.1:3000/
    systemctl is-enabled affiliate-monitor.timer affiliate-backup.timer
    systemctl is-active affiliate-monitor.timer affiliate-backup.timer

State-changing; owner approval required:

    docker compose -f docker-compose.supervised.yml up -d db redis
    docker compose -f docker-compose.supervised.yml up -d api frontend
    docker compose -f docker-compose.supervised.yml -f docker-compose.automation.yml --profile automation up -d celery-worker celery-beat
    docker compose -f docker-compose.supervised.yml -f docker-compose.automation.yml stop celery-beat celery-worker
    docker compose -f docker-compose.supervised.yml stop api frontend db redis

The protected deployment command is the single release entry point. It requires
one owner-authenticated invocation per approved release and prepares a closed
baseline: execution and workspace activation disabled, emergency stop enabled,
and the Redis execution latch absent. It never opens H12 activation.

Owner-authenticated deployment command:

    sudo /usr/local/sbin/affiliate-final-deployment.sh \
      --release <full-commit-sha> \
      --current-revision <current-alembic-revision> \
      --target-revision <target-alembic-revision>

The command verifies the immutable root-owned release checkout and protected
configuration, current database revision, closed gates, required API/frontend/
PostgreSQL/Redis services, and optional stopped-or-absent Worker/Beat. It then
creates a PostgreSQL custom-format backup, validates its manifest and isolated
restore, preserves rollback image tags, builds the approved API and frontend
images, applies the requested Alembic target, and verifies API/frontend
readiness, the target revision, closed gates, and absent Redis latch.

Worker and Beat are not started by default. A supervised owner decision may
explicitly add `--start-automation-services`; the command still requires both
containers and keeps all execution gates closed. No provider, AI, or publishing
call is made by deployment.

On failure, application images may be restored automatically while the database
is left at its observed schema state. The command never performs a destructive
downgrade or overwrites production data. Backup restore, migration recovery, or
database replacement requires a separate explicit owner authorization. Logs
contain sanitized phase/result evidence and never contain credentials.

## M. Known limitations and pending verification

- Website-only activation: PARTIAL.
- Website-only deactivation: PARTIAL.
- Exact server-side H12 activation remains owner-controlled and is not part of
  deployment preparation.
- In-flight execution cancellation: unsupported; stop boundaries affect later
  checks and cannot reverse submitted Telegram publications.
- Recurring execution: source/configuration exists, but live operation is not
  operationally accepted.
- Current live state: not refreshed; this guide does not access production.
- Provider quota, billing, and zero-cost guarantees: unverified.
- Daily backup directory/retention, encrypted off-disk backup, and
  recovery-key custody: unverified or deferred.
- Exact SSH tunnel command: verified by authenticated UI acceptance on
  2026-12-29; see section C.

## Evidence and implementation inspected

- docker-compose.yml
- docker-compose.supervised.yml
- docker-compose.automation.yml
- ops/direct-final-deployment.sh
- ops/deploy-worker-beat.sh
- ops/affiliate-admin-alert.service and ops/affiliate-admin-alert.timer
- app/core/config.py, app/main.py, health services, automation routes,
  policy, activation, and execution-gate services
- Frontend automation settings, operations, workspace, and API client
- tools/affiliate-platform-tunnel.ps1
- [Supervised local deployment](11-supervised-local-deployment.md)
- [Closed deployment evidence](2026-12-19-closed-deployment.md)
- [H11 activation readiness](2026-12-19-h11-activation-readiness.md)
