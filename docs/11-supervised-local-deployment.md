# Supervised Local Deployment

> **19 December 2026 · [Closed deployment evidence](2026-12-19-closed-deployment.md)**
> All six services passed on affiliate-server. The deployed backend is
> `50abd93408c4ba040f2485991eab4c9eaadf49be`, schema `027`. The daily policy
> is saved disabled. Emergency stop remains on. No pilot or live activation
> has been approved. The 18 December handoff below is historical.

## Production handoff — 18 December 2026

The verified final deployment is separate from the historical profile below.
Local Codex inspection on affiliate-server confirmed HTTP 200 and expected
semantics on /health, /ready and /worker/health. The earlier sample reported
a 21-second heartbeat. Use ordinary access and zero new sudoers rules.
Keep the [approved policy](PROJECT_STATUS.md) unapplied pending operational
acceptance. This handoff authorizes no deployment, migrations or activation.

The existing backup timer reported successful service completion at 03:00:09
local. The closed H11 record preserves the accepted rollback, backup/restore,
monitor, and administrator-alert evidence. Encrypted off-disk recovery,
recovery-key custody, and provider overage safeguards remain open.

The five-minute monitor uses a dynamic unprivileged systemd user, loopback JSON
checks, timer and last successful backup age, disk, available memory, sampled
CPU utilization and available temperature sensors. H11 accepted its timer
samples and administrator-alert delivery. It retains only numeric metrics and
fixed issue codes. No live marketing cycle followed the maintenance window.

## Accepted deployment artifacts

The accepted deployment scripts are `ops/direct-final-deployment.sh` and
`ops/deploy-worker-beat.sh`. They use explicit no-build/pull-never behavior,
verify image identity and schema `027`, require the closed execution gates and
absent Redis latch, and leave Beat stopped when safe rollback cannot be
established. The retired temporary maintenance broker is not part of the
accepted repository baseline.

## Historical supervised-local profile

> **Evidence boundary (2026-12-17):** This runbook describes the previously
> accepted supervised-local profile. It is not current Ubuntu health evidence.
> The Step 4D audit could not verify `affiliate-server` because SSH host-key
> verification failed. Worker and Beat remain intentionally inactive at the
> accepted supervised boundary; persistent unattended operation requires the
> separate Final Deployment phase documented in [PROJECT_STATUS.md](./PROJECT_STATUS.md).

This profile is for a local, supervised MVP only. It is intentionally separate
from `docker-compose.yml`, which remains the development configuration.

## Topology and safety

The profile starts only the frontend, API, PostgreSQL, and Redis. Host ports are
bound to loopback. Workers, Beat, Flower, and scheduler processes are not part
of this profile. The execution gate remains closed and the Redis execution latch
must remain absent or disabled.

The API image starts normally without `--reload`, source bind mounts, or an
implicit migration. Redis is treated as recoverable infrastructure rather than
the source of truth for durable application records.

## Explicit startup

From the repository root, with a local `.env` that is not committed:

```bash
docker compose -f docker-compose.supervised.yml up -d db redis
docker compose -f docker-compose.supervised.yml --profile migration run --rm migrate
docker compose -f docker-compose.supervised.yml up -d api frontend
```

The migration command is an explicit operator step and must be run only after a
backup has completed. Verify `/health` and `/ready` before supervised use.

## Persistent automation layer (not enabled by this profile)

`docker-compose.automation.yml` is an optional repository-side layer for one
Worker and one Beat. It exposes no host ports, uses concurrency 1, depends on
healthy API/PostgreSQL/Redis services, and keeps the repository execution
defaults fail-closed. The accepted scheduled integration evidence verifies
the Beat-to-Worker path with mocked providers; closed deployment evidence
separately covers the Ubuntu services. It does not run migrations. Start it only after a
separate owner-approved activation boundary, and never run more than one Beat:

```bash
docker compose -f docker-compose.supervised.yml -f docker-compose.automation.yml \
  --profile automation up -d celery-worker celery-beat
```

This layer is preparation only in the final-development phase; it has not been
deployed to Ubuntu. Stopping services does not cancel an in-flight provider call.

Do not start workers or Beat in this profile. A missing or unreadable execution
latch is fail-closed. Stopping the latch prevents new work at execution
boundaries but does not cancel an already-running provider request.

## Backup, restore, and rollback

Before a migration or release, create a PostgreSQL custom-format backup outside
Git and restrict access to the operator account. Retain pre-release and
post-release dumps for at least seven days locally, subject to disk space.
Verify each dump with `pg_restore --list` and rehearse restoration into a fresh
disposable database before relying on it.

Rollback is an application-image rollback plus database restore when schema
compatibility requires it. Do not downgrade a database containing long affiliate
URLs. Restore the last compatible backup instead; changes after that backup may
be lost. After restore, verify `alembic_version`, workspace relationships,
publishing-attempt history, URL hashes, `/health`, and `/ready`.

After a restore, inspect publishing attempts before any future supervised
publishing. Durable attempt history must not be replayed automatically. Ambiguous
or unresolved attempts remain blocked pending operator review.

Redis may be recreated. Do not restore an execution-enabled latch or infer
durable application state from Redis. Verify that the missing latch leaves
automation stopped.

## Shutdown and emergency stop

For a supervised stop, stop any worker and Beat processes first, then stop the
API and supporting services. The emergency stop is boundary-based: it prevents
new automated submissions after the next gate check, but cannot cancel an
in-flight provider call. Review any resulting ambiguous attempt explicitly.

## Limitations

This profile is not a public-production deployment. It does not provide a
reverse proxy, external secret manager, high availability, remote backup
retention, automated alerting, or unattended activation.
