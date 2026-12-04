# Phase 11.2B Validation Record

**Status:** Connected non-live workflow evidence recorded; live-provider checks
remain not run.

**Commit:** `5b3dd99bfa7fb7a202cf5679102546ef5fe61e79`<br>
**CI run:** [47378344808](https://github.com/AbedJoulany/affiliate-platform-api/actions/runs/47378344808)<br>
**Date (UTC):** 2026-12-04<br>
**Reviewer:** Not assigned

| Checkpoint | Layer | Evidence | Status | Notes |
| --- | --- | --- | --- | --- |
| Disposable PostgreSQL/Redis operations environment | Integrated CI | Operations-integrated job; isolated ports 5433/6380 | Pass | Seed, migration, scenario, and cleanup completed |
| Operations browser/API/database scenario | Integrated CI | Operations-integrated job | Pass | Existing real operations scenario; not the complete discovery pipeline |
| Discovery → recommendation → mocked AI → Queue → mocked publishing → Dashboard | PostgreSQL integration | `test_postgres_connected_discovery_to_queue_to_dashboard_flow` | Pass | Product identity, canonical affiliate URL, queued/published continuity, budget summary, attempt uniqueness, and cross-workspace Dashboard isolation asserted |
| Affiliate URL integrity | Existing backend tests | Existing automation content/Queue coverage | Not re-executed in this run | No new evidence added by this run |
| Workspace authorization and isolation | Existing backend/PostgreSQL tests | Existing CI selections | Not re-executed in this run | Reused accepted evidence |
| AI budget and uncertain reservations | PostgreSQL CI | 48 tests passed | Pass | Existing PostgreSQL selection |
| Duplicate and ambiguous publishing protection | Existing backend/PostgreSQL tests | Existing CI selections | Not re-executed in this run | No provider calls made |
| Dashboard consistency | Existing integrated operations evidence | Operations-integrated job | Pass | Existing durable-record read scenario |
| Cleanup and test-data isolation | Integrated CI | Seed/cleanup steps completed | Pass | No application database used |
| Live AliExpress validation | Live provider | No credentials supplied | Not run | Requires separate approval |
| Live AI validation | Live provider | No credentials supplied | Not run | Requires separate approval |
| Live Telegram validation | Live provider | No credentials supplied | Not run | Unresolved attempts remain blocked |
| Live Facebook validation | Live provider | No credentials supplied | Not run | Requires separate approval |
| Backup/restore rehearsal | Operations | Not scheduled | Not run | Requires assigned owner and disposable target |

## CI results

- Backend: passed; `560 passed, 48 skipped`.
- Backend PostgreSQL: passed; `49 passed, 16 warnings`.
- Frontend: passed; `56` test files and `264` tests.
- Standard E2E: passed; `19` tests.
- Operations-integrated: passed; existing integrated scenario completed.
- Ruff, frontend typecheck/lint/build: passed.

Warnings were non-blocking CI/runtime advisories; no warning was treated as
evidence of live-provider success.

## Safety and cost record

- Application execution gate: closed.
- `WORKSPACE_ACTIVATION_IMPLEMENTED`: `False`.
- Live providers, publishing, scheduler activation, and unattended workers:
  not run.
- Application database migration: not run.
- Incremental cost: `$0`; no paid infrastructure or provider usage.
- Reviewer approval: unsigned.
- Approval date: pending.
