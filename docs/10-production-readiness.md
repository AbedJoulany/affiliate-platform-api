# Production Readiness and Release Runbook

**Document Version:** 4.0
**Last Updated:** 2026-12-25

> **Current source note:** the current integration baseline is
> `5ba5cd66692e421b20a2cf6d6bb1a5f8f2c330f1`; the development candidate is
> `63cca7de5ef769857ebffa21af9385413451923c`; and the source Alembic head is
> `028`. The production and historical references below are retained as
> historical evidence unless explicitly marked otherwise.

> **Historical runbook baseline:** PR #62 is merged at `6fd1bb9248214ec98066ffebf397683264132abf`; that record used source migration head `027`. Draft PR #63 contains historical final-development corrections and passed the then-accepted backend, PostgreSQL scheduled integration, frontend, E2E, and operations-integrated CI jobs. Phase 4C deployment evidence is PREVIOUSLY ACCEPTED, but the current Ubuntu host is UNVERIFIED. See [PROJECT_STATUS.md](./PROJECT_STATUS.md) and [12-current-state-and-automation-roadmap.md](./12-current-state-and-automation-roadmap.md) for current authority.

> **Superseding 19 December status:** The current repository baseline is
> `50abd93408c4ba040f2485991eab4c9eaadf49be` (`origin/main`). H11 operational acceptance and closed deployment
> evidence are preserved. Execution remains disabled; the proposed two-day
> intensive pilot is not active.

> **Operational status:** Locked activation checks, bounded publishing, recurring local-date handling, retry configuration, worker-safe async lifecycle, monitoring, administrator alerts, and H11 evidence are accepted in the current repository/deployment record. The 12-hour/eight-publication pilot contract is implemented in source but remains inactive; provider quota/billing safeguards and activation evidence are unverified.

## Current release boundary

The repository defaults remain fail-closed:

```env
AUTOMATION_EXECUTION_ENABLED=false
AUTOMATION_EMERGENCY_STOP=true
AUTOMATION_WORKSPACE_ACTIVATION_ENABLED=false
```

The Redis execution latch must be absent outside an explicitly approved
validation or live boundary. Worker, Beat, and Flower are not part of the
supervised-local default runtime. Do not describe a recorded activation approval
as effective execution availability.

The source includes durable activation APIs and the Draft PR adds atomic
claim-path enforcement for active activation and matching policy revision.
Bounded mode has a scoped automation-owned publishing path and recurring local
date support. Owner review, Ubuntu verification, provider account safeguards,
and live operational evidence remain required before unattended automation.

Previously accepted backup, restore, provider, and supervised deployment
evidence remains historical evidence, not current host verification. The
remaining off-disk backup and host monitoring state is UNVERIFIED.

**Worker lifecycle correction:** CI reproduced a `MissingGreenlet` during the
worker candidate-policy scan. The failure was caused by implicit ORM attribute
refresh across the async worker boundary, not by disabling connection
validation. Candidate scans now use scalar identifiers before the explicit
locked claim load; worker process resources are kept process-local and the
optional worker `NullPool` setting avoids cross-loop pooled-connection reuse.

**2026-11-16 revision (Phase 3C.3 closeout):** PR #15 merged the publishing safety
hardening and regression coverage. Already-published Queue items are rejected inside
the locked claim flow even after the 24-hour idempotency window; non-ambiguous Facebook
failures, including HTTP 429, are terminal for the current attempt and are not
reselected by the scheduler; ambiguous outcomes still require explicit operator
verification before retry. Queue attempt history displays its persisted provider.
These controls reduce duplicate risk but do not claim exactly-once external delivery.

**2026-09-04 revision (CI hardening):** GitHub Actions Ruff step is `ruff check .` on first-party Python (vendored `iop/` excluded). Playwright smoke is job `e2e` (API-mocked; not a required branch-protection check yet). See آ§3, آ§9.5.

**2026-09-04 revision (Phase E Tasks 9â€“11 closeout):** Workspace runtime, image search global scope, click tracking public endpoint, migration `014_add_clicks`, click rate limit, and live-verified Task 11 behavior. See آ§6, آ§9.7.

Release gate supplement to documents 01â€“09. Defines security boundaries, environment configuration, CI/CD, deployment checklists, and architectural requirements.

**2026-08-04 revision:** Phase A.1 is now complete end-to-end (backend Tasks 1â€“9 + frontend data-source swap). Three post-implementation bugs surfaced and were fixed during hardening â€” see آ§10 for details: scheduled publishing (Celery event-loop reuse), queue item deletion (attempt cascade), and Telegram long-message publishing (4096/1024-char limits).

**2026-08-08 revision:** Phase A.2 realtime queue streaming is COMPLETE. آ§9.1 updated to the shipped SSE + Redis EventConsumer/EventBroadcaster architecture, polling fallback, and ops notes. This does **not** claim the entire application is production-ready.

**2026-08-08 revision (Phase B closeout):** Phase B worker/Beat health + Flower observability is COMPLETE. آ§2 Docker services and آ§9.2 updated to the shipped heartbeat, `GET /worker/health`, and optional Flower profile. Automated paging/alerts remain future ops work.

**2026-08-13 revision (Phase D closeout):** Authentication & public-endpoint security COMPLETE. آ§6 / آ§9.6 / آ§10 updated for JWT validation, refresh tokens, route rate limits, and conversion authorization. Design: [planning/phase-d-auth-security-design.md](./planning/phase-d-auth-security-design.md).

**2026-08-14 revision (Form & schema validation closeout):** آ§9.4 updated to the shipped frontend Zod/RHF standardization. UX/input validation only â€” not a security boundary; backend contracts unchanged.

**2026-08-19 revision (Phase E Task 7):** Product remains a global shared catalog; Affiliate remains a global user-owned 1:1 profile. `POST /affiliates/join-campaign` requires `X-Workspace-Id`. See آ§6 tenancy row.

**2026-08-19 revision (Phase E Task 8):** Stage-1 nullable `workspace_id` on campaigns, queue items, and Telegram channels is closed (migration `013`: NOT NULL, `ON DELETE RESTRICT`, fail-closed if NULL rows remain). No automatic bootstrap-workspace backfill.

---

## 1. Required Environment

### Backend

- PostgreSQL 16 and Redis 7 reachable from API and workers
- `JWT_SECRET_KEY` â€” production/non-development secret must not be the repository default and must be at least **32** characters (`JWT_SECRET_MIN_LENGTH`); validation fails fast on Settings construction and does not echo the secret
- `refresh_token_expire_days` â€” refresh token TTL in days (default **7**)
- `CORS_ORIGINS` â€” deployed frontend origins only
- `TELEGRAM_BOT_TOKEN` â€” live bot for permission checks
- `ALIEXPRESS_APP_KEY` / `ALIEXPRESS_APP_SECRET` â€” discovery/import
- `OPENAI_API_KEY` or `GEMINI_API_KEY` â€” AI generation
- `FACEBOOK_TOKEN_ENCRYPTION_KEY` â€” server-only 32-byte URL-safe Base64 key for AES-256-GCM Page-token encryption; padded or unpadded input is accepted; fail closed when missing/invalid
- Celery broker/backend URLs (Redis also backs Phase D route rate-limit counters)

### Frontend

- `NEXT_PUBLIC_API_URL` set at **build time**
- No secrets in client bundle

### Migrations

Run the migration as an explicit operator step before API promotion; do not rely on API startup to migrate automatically. The current source head is migration **029**; the historical long-affiliate-URL change is migration **024**, and migrations `001`â€“`028` remain protected history. No provider tokens are stored in plaintext database columns. Back up first and do not downgrade a database containing long affiliate URLs or pilot records.

See `.env.example` for the baseline variable list. The Facebook encryption key is
documented above and must be supplied separately in the server-only environment;
the pre-existing `.env.example` is intentionally not changed by this documentation
synchronization.

### Phase 5B automation configuration

PR #21 merged migration `020_add_automation_policies` after the verified main
baseline at migration `019`. The new table stores one
workspace-scoped configuration policy with explicit range constraints, nullable
provider destination foreign keys, and revision-based concurrency control. It
does not create automation run history or modify Queue/publishing tables.

`GET/PATCH /api/v1/automation/config` is configuration-only. Members may read;
owners/admins may update. A missing policy returns virtual disabled defaults;
`enabled` is operator intent, not execution authorization. The API always returns
`execution_available: false` in Phase 5B and never invokes discovery, AI, Queue,
Celery, Telegram, or Facebook. The existing Dashboard automation placeholder
remains `not_configured`.

The policy uses the workspace timezone and nullable AI overrides inherit workspace
settings. Telegram readiness uses persisted active/posting-permission state;
Facebook readiness uses persisted active/validated state and does not claim
verified publishing permission. Destination deletion leaves the policy saved but
not ready through `ON DELETE SET NULL`. The feature branch requires migration
upgrade/downgrade and PostgreSQL concurrency verification before release; local
Windows async test limitations must not be treated as passing evidence.

### Phase 5C frontend automation configuration

The Phase 5C frontend page is configuration-only. It calls the existing
workspace-scoped `GET/PATCH /api/v1/automation/config` contract, displays saved
intent separately from `execution_available: false`, and restricts editing to
the permissions reported by the existing workspace settings context. It does
not run discovery, generate AI content, create Queue items, schedule posts,
trigger Celery, or call Telegram/Facebook providers. Nullable AI fields retain
their inheritance meaning, and stale revisions require explicit operator
reload before another save. This phase does not claim live automation or
Phase 6 functionality.

### Phase 6B catalog-first discovery preview

The Phase 6B preview endpoint is `POST /api/v1/automation/discovery/preview`.
It requires authentication and `X-Workspace-Id`, reads the saved policy, and
evaluates at most 1000 active catalog candidates using the existing deterministic
Recommendation Engine. It excludes invalid affiliate URLs and products already
queued/scheduled, recently published in the same workspace, or blocked by an
unresolved ambiguous attempt. It returns `preview_only: true` and
`execution_available: false`.

The endpoint is read-only: it does not refresh AliExpress data, create run or
Queue records, call AI or provider APIs, invoke Celery, or change policy
revisions. The one-row probe reports truncation without claiming global ranking
optimality. Automatic discovery, AI generation, Queue creation, scheduling, and
publishing remain future phases.

### Phase 7B content-generation preview

The authenticated `POST /api/v1/automation/content/preview` endpoint is an
explicit paid-AI preview, separate from unattended execution. It requires a
saved policy revision, workspace authorization, an opaque idempotency key, and
an explicit cost acknowledgment. It re-evaluates Phase 6B selection on the
server, processes at most two products sequentially, validates the current
active product and canonical affiliate URL, and returns stateless per-product
results requiring human review.

Provider errors are sanitized; raw provider response bodies and credentials are
not returned. Redis duplicate protection is short-lived and does not claim
exactly-once generation or billing. The endpoint does not create Queue items,
schedule or publish posts, register Celery automation, persist generated drafts,
or change `execution_available: false`. Phase 8B adds a separate explicit
Queue-preparation operation; it does not alter this preview contract.

### Phase 8B explicit scheduled Queue preparation

`POST /api/v1/automation/queue/prepare` is the first write-capable automation
operation. It requires explicit AI-cost and future-scheduling confirmation and
uses the saved policy revision. It is workspace-member authorized, processes at
most two server-selected products sequentially, and revalidates product status,
history, destination readiness, and the canonical affiliate URL before each
transactional Queue insert. It creates only `SCHEDULED` Queue items through the
existing QueueService; the existing Beat/worker/publisher path remains the only
publishing path.

Scheduling is workspace-timezone aware, persists UTC timestamps, handles DST
gaps/folds deterministically, and counts scheduled/published destination items
against the daily limit. Final allocation uses a PostgreSQL transaction-scoped
advisory lock keyed by workspace/provider/destination, re-reads occupancy, and
inserts the scheduled Queue row before commit. Scheduled rows use
`scheduled_at`; published rows use authoritative `published_at`, including
delayed publications crossing a local midnight. The response keeps
`execution_available: false` and warns that the existing Queue scheduler may
publish due items. At the PR #25 baseline there was no automation Celery task or
durable run table; the Phase 8C.3 branch adds both run tables and a periodic task
that is fail-closed and exits before database access while activation is
unavailable. There is no exactly-once guarantee; the bounded Redis guard and
product-row/history checks provide conservative duplicate protection. Manual Queue creation does
not participate in the automation daily-limit lock and may therefore exceed the
automation quota. CI verification remains the release gate for this feature,
and no live provider calls are part of the automated tests.

### Phase 8C.3 disabled orchestration foundation

PR #26 added migration `021` with one durable daily run identity per
workspace, policy, and local date, plus per-product processing checkpoints.
Generation checkpoints are committed before an AI request. Each successful
product's generated content is committed before the next AI request. If a lease
expires while generation may be in flight, the run requires operator review and
is not automatically regenerated. Persisted generated content can resume
through the existing QueueService without another AI call.

Other expired runs receive a five-minute recovery window after lease expiry;
older incomplete runs are marked missed, preventing an automatic backlog.

Beat registers one global dispatcher. Its global execution flag defaults off;
the emergency stop defaults on, and workspace activation remains unavailable.
The task returns before database access while the execution gates are closed,
and the policy API continues to report `execution_available: false`. No AI,
Queue, or provider action is triggered by this disabled dispatcher.
Migration and PostgreSQL concurrency verification for Phase 8C.3 were completed
through merged CI evidence. No live AI or publishing calls were performed by
Phase 9B.4 automated verification.

### Phase 9B.4 AI usage accounting

Phase 9B.4 adds provider usage parsing and durable PostgreSQL reservations for
internal automation. Admission reserves a conservative supported-model token
bound before a provider call, enforces configured workspace/global request and
token limits, and settles only trusted provider usage. Incomplete usage or an
uncertain outcome retains the reservation as uncertain. The system does not
provide a monetary spending cap, automatic uncertain-outcome reconciliation,
automatic uncertain-request retries, or operator-facing reservation controls.

Budget configuration is disabled or incomplete by default and fails closed.
`WORKSPACE_ACTIVATION_IMPLEMENTED` remains false, the runtime Redis latch is
still required, and the execution gate remains closed. Phase 9B.5.1 provides
workspace-scoped read-only run, reservation, and current-day accounting views
for authorized owners and administrators. Reservation release, uncertain review,
append-only operator audit records are merged in PR #34. The `/automation/operations`
frontend is implemented and merged in Phase 9B.5.3; Phase 9B.5.4 validation
closeout is merged. Phase 11 controlled validation and Phase 12.1C.2 frontend
workflow handoff are also merged. Release remains restricted to provably
pre-submission reservations; uncertain review preserves the reservation and
does not settle, release, retry, or invoke a provider. Successful operator
actions and audit records share one transaction, but audit immutability is
application-level rather than a database-enforced guarantee. The audit table
currently records successful actions only, and composite workspace/reservation
foreign keys reject cross-workspace targets. `RESTRICT` foreign keys preserve
referenced review and audit history by blocking deletion of their workspace,
actor, or reservation targets.

The accepted baseline comparison recorded 552 passed, 4 skipped, 5 failed, and
6 errored tests before Phase 9B.5.1; the feature branch recorded 564 passed,
4 skipped, 5 failed, and 6 errored. All eleven failures/errors reproduced on
the exact baseline, so no new Phase 9B.5.1 regression was identified. GitHub CI
succeeded using separate backend and PostgreSQL jobs, while the broader local
suite remains not fully green. The unresolved nodes are:

- `tests/test_automation_ai_budget_postgres.py::test_migration_022_upgrade_downgrade_is_additive`
- `tests/test_automation_content.py::test_internal_preview_checkpoints_success_before_next_provider_call`
- `tests/test_event_broadcaster.py::test_subscriber_failure_is_isolated`
- `tests/test_event_consumer.py::test_invalid_json_is_skipped_and_consumer_continues`
- `tests/test_event_consumer.py::test_invalid_schema_is_skipped_and_consumer_continues`
- `tests/test_automation_policy_postgres.py::test_postgres_migration_constraints_and_indexes`
- `tests/test_automation_policy_postgres.py::test_postgres_concurrent_first_write_is_singleton`
- `tests/test_automation_policy_postgres.py::test_postgres_concurrent_stale_revision_is_rejected`
- `tests/test_automation_policy_postgres.py::test_postgres_validation_rollback_keeps_revision_and_filters`
- `tests/test_automation_policy_postgres.py::test_postgres_destination_deletion_fails_closed[telegram]`
- `tests/test_automation_policy_postgres.py::test_postgres_destination_deletion_fails_closed[facebook]`

These failures should be remediated before unattended automation activation and
MVP release; no unrelated fixes are included in this documentation closeout.

The Phase 9B.5.3 frontend, PR #36 PostgreSQL accounting-test correction, and
Phase 9B.5.4 validation closeout were merged after that comparison. Phase 9C.1
is rechecking only the eight Phase 9 nodes and the Telegram attempt-expiry
concern; it does not reclassify or silently resolve unrelated historical debt.

Phase 9C.2 corrects the Telegram expiry risk. An unresolved Telegram `started`
attempt remains blocked after the 24-hour idempotency guard expires, and the
check runs while the locked QueueItem claim transaction is held, preventing
concurrent workers from creating another attempt. The durable `started` row is
preserved; it is not automatically marked failed, successful, or safe to retry.
No operator-resolution API exists yet, so an unresolved attempt remains blocked
until a separately approved resolution workflow is provided. Edited content
cannot bypass the unresolved-attempt guard, while the existing successful
content-edit/manual-repost behavior remains unchanged. Facebook publishing is
unchanged.

### Phase 9C.1 targeted historical-debt classification

The eight Phase 9 nodes remain tracked separately from the resolved PR #36
timezone-test correction. The migration-022 node and the six automation-policy
PostgreSQL nodes are not reproduced in the accepted current PostgreSQL CI
selection; the historical root cause is therefore unconfirmed rather than
declared fixed. The AI content checkpoint node passes in the accepted current
backend evidence, but its original failure mechanism was not independently
reproduced in this Windows validation environment. These classifications are
**not reproduced in current accepted evidence; targeted closure remains
pending**. The three broadcaster/consumer nodes remain deferred to Phase 10.

---

## 2. Docker Services

| Service | Port | Purpose |
| --- | --- | --- |
| `api` | 8000 | FastAPI + migrate on start |
| `db` | 5432 | PostgreSQL 16 |
| `redis` | 6379 | Celery broker + A.2/Phase B Redis keys |
| `celery-worker` | â€” | Background tasks |
| `celery-beat` | â€” | Periodic publish + discovery refresh + worker heartbeat |
| `flower` | `127.0.0.1:5555` | Optional Celery task UI (Compose profile `observability` only) |

Startup (default stack): DB/Redis healthy â†’ migrate â†’ Uvicorn â†’ worker/beat connect.

Flower is **not** part of the default stack. Enable with:

```text
docker compose --profile observability up
```

Flower binds **localhost-only** (`127.0.0.1:5555:5555`), uses basic auth via `FLOWER_BASIC_AUTH` (`username:password`), and is not a dependency of `api` / worker / beat.

---

## 3. Automated CI Gate

GitHub Actions (Python 3.12, Node 22):

- Backend: full pytest suite; Ruff on the first-party Python tree (`python -m ruff check .`). The vendored AliExpress IOP SDK under `iop/` is excluded â€” it is third-party Python-2-era code, not a disabled Ruff rule.
- Frontend: typecheck, ESLint, Vitest, production build
- E2E: Playwright smoke job `e2e` (`npm run test:e2e`, Chromium). The job builds the Next.js app and Playwright `webServer` serves `npm run start`, waiting until `GET /login` is reachable. Specs stub FastAPI with Playwright `page.route` (login, workspace tenancy, discovery image search, import, AI generate, queue publish, queue schedule). They do not boot docker compose and do not call Telegram, AliExpress, OpenAI, or Gemini.

Playwright is a CI **job**, not a required GitHub branch-protection check. Promote it to required only after 2â€“3 consecutive green PRs without flake (**TODO**).

Do not release from failing required checks.

---

## 4. Staging Deployment Checklist

1. Build immutable backend + frontend images
2. Apply Alembic migrations
3. Provision staging admin with the trusted operator CLI (not public register):
   `docker compose exec -e BOOTSTRAP_ADMIN_PASSWORD api python -m scripts.bootstrap_admin --email <admin-email> --workspace-name "Default Workspace"`
   Creates one `ADMIN` user, one workspace, and one `OWNER` membership atomically. Safe to re-run; does not promote an existing non-admin account.
4. Configure `FACEBOOK_TOKEN_ENCRYPTION_KEY` in the server-side environment before using Facebook Page connections; never place it in frontend configuration or Git
5. Start PostgreSQL, Redis, API, Celery worker, Celery beat
6. `GET /health` â†’ 200
7. `GET /ready` â†’ 200 (database + redis `up`)
8. `GET /worker/health` â†’ 200 once Beat+worker have refreshed Redis heartbeat (or 503 degraded until then)
9. Optionally start Flower: `docker compose --profile observability up` and open `http://127.0.0.1:5555` with `FLOWER_BASIC_AUTH`
10. Frontend login â†’ dashboard redirect
11. Security headers present; logs contain no secrets or provider tokens

---

## 5. MVP Acceptance Flow (Updated UI)

Execute with staging admin:

1. **Discovery** â€” Run hot/trending/deals/category searches; open score popover; open product inspector drawer; batch import
2. **Products** â€” Verify inventory grid density/columns; open `ProductDetailsDrawer`; admin delete; export CSV
3. **AI Studio** â€” Generate with tone/type/modifiers; compare variants; create queue draft
4. **Channels** â€” Register Telegram channel and verify permission badges; connect a Facebook Page with a manually supplied Page ID/token and verify sanitized metadata only
5. **Queue** â€” Verify KPI cards read backend attempt truth; select Telegram or an active validated Facebook Page; schedule via dialog and confirm Celery Beat publishes at the scheduled time; bulk publish with mixed-provider safeguards; confirm provider message reference and affiliate CTA behavior; on simulated terminal failure verify a durable attempt via `GET /queues/{id}/attempts`; ambiguous Facebook outcomes require operator verification and explicit confirmation before retry; duplicate publish of unchanged content is blocked; delete a queue item with attempts and confirm its history is removed without error
6. **Settings** â€” Readiness shows DB + Redis
7. Expired access JWT triggers one single-flight refresh when a refresh token exists; refresh failure clears session â†’ login

---

## 6. Security Boundaries

| Topic | Rule |
| --- | --- |
| JWT storage | Access + refresh in `sessionStorage`; cookie is presence marker only |
| Access vs refresh | Bearer carries access JWT only; refresh sent as JSON to `/auth/refresh` and `/auth/logout` |
| Session validation | `AuthGuard` â†’ `GET /auth/me` |
| JWT secret (non-dev) | Reject repository default; reject length &lt; 32; fail-fast; no secret in error text |
| Refresh tokens | Opaque; SHA-256 hash in PostgreSQL; rotate; single-use; reuse revocation; logout revoke; migration `009` |
| Rate limiting | Redis fixed-window via FastAPI route dependencies (not middleware); fail-open; policies below |
| Admin operations | Import, delete â€” backend + UI role check |
| Tenancy | Queue/channel/Page HTTP APIs, dashboard queue/channel aggregates, **workspace settings**, and `GET /queues/stream` are **workspace-scoped** via `X-Workspace-Id`. `workspace_settings.workspace_id` is **NOT NULL** with `ON DELETE CASCADE` (migration `016`). `queue_items.workspace_id`, `telegram_channels.workspace_id`, and `facebook_pages.workspace_id` are protected by their migrations (`013`, `018`). Product remains a **global shared catalog** (no `workspace_id`). `PATCH /auth/me` is user-global (no workspace header). Discovery and **`POST /products/search/image`** remain global. Frontend workspace init: `/auth/me` â†’ `default_workspace_id` â†’ `sessionStorage`. |
| Public / unauthenticated | Discovery read, product list |
| `/ready` | Dependency state only (database + redis) â€” no secrets; not Celery liveness |
| `/worker/health` | Celery Beatâ†’worker pipeline heartbeat only â€” no secrets; not task-failure metrics |
| Auth service | No password/credential logging in `app/auth/service.py` or `app/auth/security.py` (verified 2026-07-29) |

**Rate-limit policies (configuration/code constants â€” not a global platform):**

| Route | Limit | Window | Identity |
| --- | --- | --- | --- |
| `POST /auth/login` | 10 | 5 minutes | client IP (`request.client.host`) |
| `POST /auth/refresh` | 20 | 5 minutes | client IP |

429 includes `Retry-After`. No claim of `X-Forwarded-For` / trusted-proxy IP handling.

---

## 7. Non-Functional Checks

- Arabic RTL at mobile/tablet/desktop
- Keyboard focus on drawers, dialogs, tables
- Light/dark theme readability
- Slow network: skeletons, no broken layouts
- Product/queue lists at expected volume (200-item queue fetch limit documented)

---

## 8. Release & Rollback

- Record image digests, migration revision, acceptance owner
- Promote exact staging images â€” no rebuild between stages
- Monitor: API 5xx, Celery failures, queue age, publish success rate
- Rollback: application images first; DB via reviewed Alembic downgrade only

---

## 9. Architectural Requirements

### 9.1 Real-time status streaming (Phase A.2) âœ… COMPLETE

**Problem (historical):** Queue KPIs and row status relied on manual refresh and client publish state for cross-actor updates (Celery / other tabs).

**Shipped architecture (2026-08-08):**

```text
Queue mutation (API or Celery)
  â†’ EventPublisher â†’ Redis Pub/Sub channel `queue-events`
  â†’ EventConsumer (one per API process) â†’ EventBroadcaster
  â†’ Authenticated SSE `GET /api/v1/queues/stream`
  â†’ Frontend fetch-based SSE client â†’ debounced TanStack Query invalidation
  â†’ Authoritative REST refetch â†’ Queue UI
```

**Implemented:**

- SSE endpoint `GET /api/v1/queues/stream` (Bearer JWT via `CurrentUser`; `text/event-stream`; `X-Accel-Buffering: no`; idle heartbeat comment every 30s; per-client queue bound 64)
- Canonical events: `queue.status_changed`, `queue.deleted`, `queue.attempt_started`, `queue.attempt_succeeded`, `queue.attempt_failed` (including provider-specific attempt outcomes) â€” **no** `dashboard.stats_updated`
- Frontend: `useQueueEventStream` / `useQueueRealtimeInvalidation`; invalidate-never-patch; `QueueRealtimeStatusBadge`
- Fallback: TanStack Query `refetchInterval` while SSE unavailable (5s â†’ 30s adaptive); reconnect disables polling and performs authoritative Queue and Dashboard refreshes
- Streaming-safe security headers middleware (pure ASGI; does not buffer SSE bodies)
- Redis publish failure does not roll back committed domain mutations (logged only)

**Ops note (post-A.2):** Verify reverse proxies in front of the API disable response buffering for the stream path (response already sends `X-Accel-Buffering: no`). Optional later: SSE connection cap, heartbeat/settings tuning â€” see design doc آ§18. Does **not** claim the whole application is production-ready.

### 9.2 Background workers & queue execution (Phase B) âœ… COMPLETE

**Phase 4.4 operational freshness:** the Queue SSE stream is shared by the Dashboard and Queue through the authenticated operational layout and is not opened on unrelated pages. Queue events invalidate authoritative workspace Queue and Dashboard snapshots; reconnect refetches because SSE events are not replayed. A bounded 5sâ†’30s TanStack Query fallback is used while the stream is unavailable, and it is disabled after recovery. Dashboard reporting rollover follows the backend `reporting.day_end_utc` boundary and revalidates when a hidden tab returns; it does not assume browser-local midnight or a 24-hour day. This is a freshness signal, not an exactly-once or instantaneous-delivery guarantee.

**Phase 4.5 validation closeout:** merged CI is evidence for the Phase 4.2â€“4.4 implementation and regression suites. A final operator or staging check should confirm, with a non-production workspace, that Dashboard attention links resolve Queue items outside the first page, workspace changes do not retain stale details or events, reporting boundaries match the workspace timezone across DST transitions, and stream interruption falls back to bounded polling. PostgreSQL aggregation behavior and reverse-proxy buffering require their own environment evidence; SQLite fixtures and a green frontend suite do not prove them. No live Telegram/Facebook publishing is required for this Dashboard closeout.

**Staging operator checklist:**

- Sign in with a test workspace and confirm the Dashboard and Queue show only that workspaceâ€™s data.
- Open a known attention item, including one outside the first 200 Queue rows, and confirm the drawer resolves and closes without publishing.
- Change workspace context or sign out while the Dashboard/Queue is open; confirm stale details, SSE events, and fallback polling stop.
- Verify a non-UTC timezone and a DST transition using controlled test data or a clock-safe staging fixture; compare the Dashboard reporting window with the server response.
- Temporarily make the Queue stream unavailable in staging and confirm the UI shows fallback freshness, then returns to live status after reconnection.
- Treat Facebook Page validation and Telegram permission readiness as configuration signals, not proof of a successful live publish.

**Existing Celery business schedules (preâ€“Phase B; unchanged):** Beat + `process_publish_queue` (default 60s), discovery refresh hot/trending (6h), categories (24h).

**Phase A.1 items already delivered (unchanged by Phase B):**

- Terminal Telegram attempts: `error_code=dead_letter` on `queue_publish_attempts`; `QueueItem.status` becomes `failed`
- Publish idempotency: shared claim/guard in `TelegramPublishingService`

**Phase B shipped:**

#### Worker/Beat pipeline heartbeat

- Task: `app.worker.tasks.health.worker_heartbeat` (Beat entry `worker-heartbeat`)
- Redis key: `celery:health:heartbeat` (string UTC ISO timestamp; not Pub/Sub; not `queue-events`)
- Default interval: **30s** (`celery_heartbeat_interval_seconds` â†’ env `CELERY_HEARTBEAT_INTERVAL_SECONDS`)
- Default TTL: **90s** (`celery_heartbeat_ttl_seconds` â†’ env `CELERY_HEARTBEAT_TTL_SECONDS`)
- Semantics: a fresh key means Beat recently scheduled the heartbeat task **and** a worker executed it **and** Redis accepted the write. If Beat stops scheduling **or** the worker stops consuming, the key expires and health degrades. The key alone does **not** isolate which half failed.
- No database writes; no A.2 queue events.

#### Worker health endpoint

- `GET /worker/health` (root app; unauthenticated; not under `/api/v1`)
- Response: `{ "status": "healthy" | "degraded" | "unknown", "last_heartbeat_at": <ISO UTC> | null }`
- HTTP: **200** healthy آ· **503** degraded/unknown
- Fresh (within TTL) â†’ healthy; missing/stale â†’ degraded; Redis unreadability / invalid timestamp â†’ unknown
- Distinct from:
  - `/health` â€” API process liveness
  - `/ready` â€” PostgreSQL + Redis reachability only (unchanged; no `worker` check)

#### Flower (task failure observability)

- Package: Flower **2.0.1** (Celery 5.x compatible)
- Compose service: `affiliate-flower`, profile **`observability`** (not started by default `docker compose up`)
- Port: `127.0.0.1:5555:5555` (localhost-only; not `0.0.0.0`)
- Auth: `FLOWER_BASIC_AUTH` (`username:password`); basic-auth always configured in Compose
- Broker: same `CELERY_BROKER_URL` / Redis service as worker
- Celery events enabled for visibility: `worker_send_task_events=True`, `task_send_sent_event=True`
- Observes publishing, discovery, and heartbeat tasks; does **not** change retries or business logic
- **Prometheus:** deferred â€” no Prometheus service and no application `/metrics` endpoint
- **Automated alerting/paging:** not implemented; operators use `/worker/health` + Flower UI manually

#### Phase 10.2 measured health

The Dashboard `health` extension reuses the durable worker heartbeat and adds
bounded process-local event observations: consumer connection/activity,
reconnects, invalid JSON/schema counts, broadcaster delivery failures, and
metric freshness timestamps. These observations are scoped to one API process;
they are not a system-wide history and reset with process restart. Scheduler
health is reported as unavailable because the existing heartbeat does not
separately identify scheduler activity. Missing telemetry is unavailable, not
healthy or zero failures. Telemetry recording is best-effort and cannot
interrupt event delivery or publishing.

#### Phase 10.3 Dashboard observability integration

The Dashboard frontend integrates the existing workspace-scoped automation and
health response fields. It shows latest-run status and bounded outcome counts,
authoritative AI capacity and uncertainty, current attention alerts, and
measured worker/event health while preserving loading, error, stale, and
unavailable states. Database health is shown from the Dashboard snapshot;
scheduler health is explicitly unavailable when no direct scheduler signal is
available. Event counters are process-local and reset on restart, not system-wide
history. Discovery counts can remain unavailable. Telegram unresolved attempts
remain read-only and blocked because operator resolution is not implemented.
No activation, retry, settlement, provider, or publishing control is added.

**Still future (not Phase B):**

- Separate Celery queues: `publishing`, `discovery_refresh`, `ai_batch`
- Automated alert wiring on beat/worker absence

**Phase C' (COMPLETE 2026-08-09):** AliExpress HTTP retries remain client-owned (`_execute_with_retries`); discovery tasks do **not** add Celery HTTP `autoretry_for` for those failures. OpenAI/Gemini retries are provider-owned (`app/ai/retry.py`). See آ§9.3.
**Env vars (Phase Bâ€“relevant):**

| Settings field | Environment variable | Notes |
| --- | --- | --- |
| `celery_publish_interval_seconds` | `CELERY_PUBLISH_INTERVAL_SECONDS` | Existing; documented in `.env.example` |
| `celery_publish_batch_size` | `CELERY_PUBLISH_BATCH_SIZE` | Existing |
| discovery intervals | `CELERY_DISCOVERY_*_INTERVAL_SECONDS` | Existing |
| `celery_heartbeat_interval_seconds` | `CELERY_HEARTBEAT_INTERVAL_SECONDS` | Default **30**; Settings default if unset |
| `celery_heartbeat_ttl_seconds` | `CELERY_HEARTBEAT_TTL_SECONDS` | Default **90**; Settings default if unset |
| â€” | `FLOWER_BASIC_AUTH` | Compose/Flower only; placeholder in `.env.example` |

Also: `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `REDIS_HOST` / `REDIS_PORT` / `REDIS_DB` as already used by API/worker.

### 9.3 Error handling & retries

| Integration | Policy | Status |
| --- | --- | --- |
| **Telegram Bot API** | In-process: up to 3 retries (1 initial + 3 = â‰¤4 HTTP attempts), exponential backoff from `0.5s` + jitter; honor 429 `parameters.retry_after`. Celery publish tasks: `autoretry_for=(TelegramPublishError,)`, `max_retries=3`, `retry_backoff=True`, `retry_jitter=True`. Non-retryable 4xx Telegram errors (excluding 429) are marked terminal immediately so the beat loop does not recreate failed attempts forever. Failures persist on `queue_publish_attempts`; terminal â†’ `error_code=dead_letter` | âœ… Implemented (Phase A.1) |
| **Meta Graph API** | Provider-aware Queue/Celery path publishes Page text/photo posts. Page must be active and validated; tokens are decrypted only server-side when needed. Non-ambiguous failures, including HTTP 429, are terminal for the current attempt and are not reselected by the scheduler. Timeout/connection-reset/ambiguous outcomes are not automatically retried and require operator verification before `confirm_ambiguous=true`. Published items are blocked inside the locked claim flow even after the 24-hour window. | âœ… Implemented and CI verified (Phase 3C.3); controlled text/photo/scheduled publishing operator-verified; Page validation is not a comprehensive permission-readiness check |
| **AliExpress IOP** | Client-owned only: `_execute_with_retries` in `app/aliexpress/api_client.py`. Budget `aliexpress_max_retries + 1` (default **4**). Retryable: rate-limit errors; codes `{408,429,500,502,503,504}` or message `timeout`/`temporarily`. Credentials errors re-raise immediately. Backoff `0.5s * 2^attempt` + jitter `[0,0.25)`; inter-request gate default **0.2s**. Discovery Celery tasks: **no** AliExpress HTTP `autoretry_for` (nesting would multiply outbound calls). Canonical discovery exception: `app.aliexpress.exceptions.AliExpressAPIError` | âœ… Implemented (Phase C') |
| **OpenAI / Gemini** | Provider-owned via `app/ai/retry.py` (max **2** total attempts). Retryable: `httpx.TransportError`, HTTP 429, HTTP 5xx. Non-retryable: 400/401/403/404 and unexpected non-httpx errors. Malformed response parsing is **outside** the retry loop (1 call). Backoff base **1.0s** أ— `2^attempt` + jitter `[0,0.5)`; honor numeric `Retry-After` (cap **60s**). Timeout **60s**/attempt. Exhaustion â†’ existing `AIProviderError` contract. **No** Celery path | âœ… Implemented (Phase C') |
| **Celery publish tasks** | Provider-aware dispatch; preserve Telegram retry semantics and Facebook ambiguous-attempt guard | âœ… Implemented (Phase 3B) |
| **Celery discovery tasks** | No AliExpress HTTP autoretry; client budget is the sole HTTP retry owner | âœ… Confirmed (Phase C') |

Log structured failure records (queue_id, provider, attempt, error_code) â€” no token leakage. Attempt rows are the durable audit source for Telegram and Facebook publishes. AI retry schedule logs (when emitted) include only provider/attempt/reason/delay â€” never API keys, prompts, or credential-bearing URLs.

**Phase C' validation:** offline pytest coverage for AliExpress client retries, discovery exception identity, no-nested-Celery guards, AI provider retries, and API regression (`tests/test_aliexpress_api_client_retries.py`, `tests/test_discovery_task_exceptions.py`, `tests/test_aliexpress_no_nested_retry.py`, `tests/test_ai_provider_retry.py`, `tests/test_phase_c_prime_api_regression.py`). Full backend suite after Task 4: **244** passed. No DB migration, no new API endpoints, no frontend/SSE changes.

**Batch resilience:** `_publish_items` (used by the Celery beat path) catches `TelegramPublishError` in addition to `ValidationError`/`ForbiddenError`/`ConflictError` per item and continues the batch â€” one item's failure (and its persisted attempt/dead-letter row) never blocks the rest of the due/queued batch for that tick. On success, the service commits immediately before returning so a later sibling failure in the same batch cannot roll back a Telegram message that already sent.

### 9.4 Form & schema validation âœ… COMPLETE

Frontend UX/input validation only. Does **not** replace backend Pydantic, authorization, or API behavior. Design: [planning/form-schema-validation-standardization-design.md](./planning/form-schema-validation-standardization-design.md).

- Feature-local Zod schemas: `features/queue/lib/schemas.ts` (`queueSchedulingSchema`, `channelAssignmentSchema`), `features/products/lib/schemas.ts` (`productStatusSchema`)
- `QueueSchedulingDialog` uses existing React Hook Form + `zodResolver` (already used by `LoginForm` / ChannelsView; not a new stack)
- Product status labels/options centralized; **no** status editor and **no** drawer inline-edit mutation
- Channel assignment is the scheduling dialogâ€™s `channelId` UUID â€” **no** standalone assignment drawer
- Shared Arabic helpers in `lib/validation/messages.ts` â€” not an i18n system
- **Not shipped:** `useValidatedMutation`, Pydantic/API/DB changes, new dependencies

Frontend Zod must not be treated as a security control.

### 9.5 Observability & CI/CD (Phase 4)

- Structured JSON logging with request IDs
- GitHub Actions: Ruff on the first-party Python tree; Playwright smoke job `e2e` (not a required branch-protection check until proven stable â€” see آ§3)
- Secret management: Vault/AWS Secrets Manager for production
- HTTPS termination, HSTS, CSP headers on frontend

### 9.6 Authentication & public-endpoint security (Phase D) âœ… COMPLETE

Shipped 2026-08-13. Design: [planning/phase-d-auth-security-design.md](./planning/phase-d-auth-security-design.md).

| Area | Shipped behavior | Explicit non-claims |
| --- | --- | --- |
| JWT | Non-dev rejects default/short secrets; fail-fast; no secret in errors | No vault integration; no automated rotation infrastructure |
| Refresh tokens | Opaque; SHA-256 in DB; rotate; single-use; reuse revoke; logout; TTL default 7 days | No device dashboards; no HttpOnly cookie storage; no MFA |
| Rate limiting | Redis fixed-window; route `Depends` only; fail-open; policies in آ§6 | Not global middleware; not a distributed rate-limit platform; no XFF IP |
| Conversions | Auth + ownership (ADMIN bypass) | Amount not verified against external network; PENDING review remains residual control |
| Frontend | Single-flight refresh; retry-once; refresh never Bearer; logout clears local state | No CSRF beyond existing app behavior |

**Regression boundaries preserved:** A.1 publishing, A.2 SSE, Phase B `/worker/health`, Phase C' retry ownership â€” unchanged.

### 9.7 Phase E workspace runtime & click tracking (Tasks 9â€“11) âœ… COMPLETE

**Task 9 â€” Frontend workspace runtime (verified):**

- Login â†’ `GET /auth/me` â†’ store `default_workspace_id` when exactly one membership exists
- Workspace-scoped REST/SSE attach `X-Workspace-Id`; global catalog/discovery/image-search/click paths do not
- Missing workspace on tenant routes: client `missing_workspace` or backend **403**
- Logout clears tokens, workspace id, and query cache

**Task 10 â€” Image search UI (verified):** Discovery `ImageSearchPanel` calls global `POST /products/search/image` without workspace header; results reuse existing discovery table/inspector; gallery image can trigger a new image search.

**Task 11 â€” Click tracking (live-verified):**

| Check | Result |
| --- | --- |
| Valid enrollment click | **302** + `Click` persisted; `click_id` server-generated |
| Public access | Works without JWT or `X-Workspace-Id`; arbitrary workspace header ignored |
| Unsafe/blank `tracking_link` | **422**; no new click row |
| Conversion correlation | Valid enrollment **201**; cross-enrollment **422** |
| Rate limit | **429** + `Retry-After` after **30** requests / **60s** per IP |
| Schema | Migration `014_add_clicks`; no `clicks.workspace_id` |

**Open follow-up:** OpenAPI route metadata for click endpoint still documents primarily **302**; **404** and **429** belong in code-level OpenAPI when application metadata is next touched.

**Still out of scope:** Workspace selector UI. Product B campaign analytics and payouts were removed.

---

## 10. Known Issues (Production Blockers)

| Issue | Severity | Action |
| --- | --- | --- |
| Operators must still set a strong `JWT_SECRET_KEY` in every non-dev deploy | Critical (ops) | Fail-fast validation rejects default/short secrets; rotate/set before promote |
| Rate-limit identity uses `request.client.host` only | Info | Document reverse-proxy topology if shared egress IP collapses limits |
| Conversion amount integrity | Residual | PENDING + admin review; not Phase D Task 4 scope |
| Single Celery beat instance | Info | Document ops constraint |

**Closed by Phase D (historical):** â€œNo refresh tokenâ€‌, anonymous `POST /conversions`, absence of auth route rate limits, unvalidated default JWT in non-dev (now rejected at startup).

---

### 10.1 Resolved Production Issues (Phase A.1 hardening, 2026-08-04)

Discovered and fixed after Phase A.1 backend Tasks 1â€“9 landed, before the milestone was considered fully closed:

| Issue | Root cause | Fix |
| --- | --- | --- |
| **Scheduled publishing stopped working** | Celery tasks run via `asyncio.run()`, which opens/closes a fresh event loop per invocation. The process-wide async SQLAlchemy engine (and its connection pool) stayed bound to the first loop, so the next beat tick raised `RuntimeError: ... attached to a different loop` and silently failed to publish due items | Added `dispose_async_engine()` (`app/core/database.py`); `run_async()` (`app/worker/async_utils.py`) now disposes the shared engine after every coroutine run so the next `asyncio.run()` starts clean |
| **Deleting a queue item with publish attempts failed** | `QueueItem.publish_attempts` had no ORM-level delete cascade, so SQLAlchemy tried to null out the child `queue_publish_attempts.queue_id` on parent delete, violating the `NOT NULL` constraint | Added `cascade="all, delete-orphan"` to the relationship in `app/models/queue.py`, matching the DB's `ON DELETE CASCADE` policy |
| **Long posts failed or were truncated on Telegram** | Telegram Bot API rejects text over 4096 characters and photo captions over 1024 characters; the publisher sent the full content unconditionally | `TelegramPublisher` now splits text/captions at paragraph â†’ line â†’ word boundaries (`split_telegram_text`), sending overflow as sequential follow-up messages; the inline button attaches only to the final chunk; content is never truncated |

Regression coverage: `tests/test_queue_delete.py` (delete-with-attempts across draft/queued/scheduled), `tests/test_telegram_long_messages.py` (chunking boundaries, caption overflow), and additions to `tests/test_queue_publishing_service.py` (batch persist-and-continue on `TelegramPublishError`, non-retryable-terminal marking, idempotency status-drift healing).

---

## 11. Quick Reference Commands

```bash
docker compose up --build
alembic upgrade head
pytest
cd frontend && npm ci && npm run typecheck && npm run lint && npm test && npm run build
celery -A app.worker.celery_app worker --loglevel=info
celery -A app.worker.celery_app beat --loglevel=info
```

---

## 12. Related Documents

- [06-api-integration.md](./06-api-integration.md)
- [08-implementation-roadmap.md](./08-implementation-roadmap.md)

