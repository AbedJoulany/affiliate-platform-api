# Product A Project Status

> **19 December 2026 · [Closed deployment evidence](2026-12-19-closed-deployment.md)**
> All six services passed on affiliate-server. The deployed backend is
> `50abd93408c4ba040f2485991eab4c9eaadf49be`, schema `027`. The daily policy
> is saved disabled. Emergency stop remains on. No pilot or live activation
> has been approved. The 18 December handoff below is historical.
>
> **H11:** accepted successfully as a closed, disabled operational exercise.
> Deployment, monitoring, administrator-alert delivery, and H11 evidence are
> preserved. No two-day pilot, live marketing publication, or unattended
> activation has been approved.

**18 December 2026 · Final operational readiness · Live execution on hold**

Local Codex CLI runs as the ordinary owner account on affiliate-server. The
checkout is detached at `c2ec3e1ad98051730db260efba3c176b9fe207be` (Merge
final automation readiness), Alembic source head `027`. The final deployment
and earlier verification are accepted evidence. Local API, PostgreSQL/Redis
readiness and the Beat-to-Worker heartbeat passed on 18 December. These checks
cannot certify running image digests, exact topology, schema or gate state.
The previous SSH host-key limitation is historical. No new sudoers rules,
Docker membership or permanent privileged helper. V1/V2 are review history only.

## Owner-approved operating policy — not yet applied

- One production workspace, one Telegram destination. Daily at **18:00
  Asia/Jerusalem**, **120-minute** missed-run recovery window. Skip later
  missed slots. One Worker at concurrency 1 and one Beat.
- One primary AliExpress discovery operation, maximum 20 discovered products,
  at most one selection, one Gemini generation attempt, Arabic content,
  mandatory valid affiliate URL, at most one Telegram publication per day,
  seven-day product deduplication. The owner has proposed replacing the
  seven-day pilot with a two-day intensive pilot; this is not applied.
- Zero automatic external retries across every layer. No automatic replay of
  uncertain outcomes. Preserve durable reservations and submission guards.
  Strictly $0 incremental cost. The former seven-day pilot proposal is
  replaced by a proposed two-day intensive pilot; it is not active.
- No first live cycle, pilot start or unattended activation is authorized by
  policy approval. Keep AUTOMATION_EXECUTION_ENABLED=false,
  AUTOMATION_WORKSPACE_ACTIVATION_ENABLED=false, AUTOMATION_EMERGENCY_STOP=true
  and `product-a:automation:execution-enabled` absent on the actual broker.

## Source and accepted evidence

Scheduled claims revalidate locked activation state. Bounded publishing scopes
automation-owned Telegram items to the selected workspace and destination.
Recurring mode derives workspace-local dates. Prior backend, PostgreSQL,
frontend, E2E and operations checks remain historical evidence.

The scheduled integration test exercised Beat-to-Worker dispatch, durable run
and queue evidence, mocked AI/publishing, stop checks, and worker restart. A
worker `MissingGreenlet` failure was traced to implicit refresh of ORM policy
attributes during the candidate scan; the scan now uses scalar identifiers and
the claim transaction performs the locked policy/activation load explicitly.
Workers also use process-local async resources with `NullPool` when configured,
while retaining `pool_pre_ping` for normal pooled operation.

## Evidence labels

- **VERIFIED:** confirmed by the approved source baseline or repository tests.
- **PREVIOUSLY ACCEPTED:** accepted in an earlier operational phase; not a fresh
  verification of the current host.
- **CONFIGURATION REQUIRED:** supported by existing code but not configured here.
- **DEVELOPMENT REQUIRED:** confirmed incomplete functionality.
- **UNVERIFIED:** current evidence was unavailable.
- **PROPOSED:** requires owner approval.
- **DEFERRED:** outside the initial automation scope.

## Completed capabilities

- Product catalog, AliExpress discovery/import, deterministic recommendations,
  AI content, Queue, Telegram, Facebook, authentication, and workspace scoping.
- Automation policy and Operations APIs/frontend.
- AI request/token reservations and settlement. These are not monetary spending
  caps.
- Workspace activation/deactivation APIs with owner/admin authorization,
  policy revision checks, idempotency, row locking, and audit records.
- Global execution gate, emergency stop, and fail-closed Redis latch.
- Durable runs, leases, fencing, recovery states, publishing attempts, affiliate
  URL continuity, and discovery evidence.
- PostgreSQL, Beat/Worker, browser, provider, backup, and recovery evidence
  previously accepted by the project phases.

## Remaining gates

1. Match the authenticated production workspace and default active Telegram
   destination to the approved bounded scope. Confirm cached posting evidence.
2. Verify AliExpress quota, Gemini model eligibility, billing isolation and
   overage prevention. Request/token accounting alone cannot enforce $0.
3. Verify external call bounds, oversize Telegram payload handling and
   effective retry settings. See the [operational roadmap](12-current-state-and-automation-roadmap.md).
4. In a single owner window, reuse the deployment evidence, confirm actual
   rollback images, fill any missing isolated post-deployment restore evidence,
   install and accept monitoring, then verify the closed gates. No redeploy,
   migration or repeated CI. Production policy application remains separate.
5. The existing daily backup timer last reported success on 18 December.
   Independently encrypted off-disk retention and recovery-key custody remain
   open; deferred off-disk backup status is unchanged. The monitor timer and
   administrator alert path passed H11 acceptance, but independent provider
   billing/quota safeguards remain unverified. See [deployment handoff](11-supervised-local-deployment.md).
6. Obtain separate owner approval for the proposed two-day intensive pilot
   only after the blockers close. Do not activate it from policy configuration.

## Architecture and data flow

The product is a single-workspace Product A MVP. The Next.js frontend calls
workspace-scoped FastAPI routes; service and repository layers persist to
PostgreSQL. Redis carries Celery work and SSE/realtime coordination. One Beat
dispatches bounded automation to one Worker. Automation reuses Discovery,
Recommendation, AIContentService, QueueService, the existing Scheduler, and
provider publishers; it does not introduce a parallel publishing pipeline.

The safe automation path is:

`policy/activation gate → daily claim and lease → discovery → deterministic
recommendation → AI reservation/content → scheduled Queue item → existing
publisher → publish-attempt evidence → settlement/monitoring`.

PostgreSQL is the source of durable runs, reservations, queue items, attempts,
leases, and audit history. Redis is a fail-closed latch/transport and is not a
source of durable application state. The execution gate is closed by default,
the emergency stop is on, and the Redis execution latch is absent.

## Repository and deployment structure

- `app/` contains FastAPI routes, domain services, repositories, models, and
  Celery tasks; `alembic/` contains schema history through source head `027`.
- `frontend/` contains the Next.js feature workspaces for discovery, products,
  AI Studio, Queue, automation operations, settings, dashboard, auth, and
  realtime fallback.
- `docker-compose.yml` is development; `docker-compose.supervised.yml` is the
  loopback API/frontend/PostgreSQL/Redis profile; the automation overlay adds
  exactly one Worker and one Beat and runs no migration.
- `ops/` contains the accepted bounded deployment scripts and administrator
  alert implementation. Credentials are supplied at runtime through protected
  files/systemd `LoadCredential`; none belong in Git or frontend storage.

## H11 evidence and operational controls

The accepted [closed deployment evidence](2026-12-19-closed-deployment.md)
records the shared image ID, schema `027`, six healthy services, one Worker at
concurrency one, one Beat, closed gates, absent Redis latch, disabled policy,
backup/restore checks, monitor timer samples, and preserved rollback identity.
The [H11 record](2026-12-19-h11-activation-readiness.md) records the applied
AI admission limits, separate administrator alert destination, successful
alert test, and the decision not to activate. H11 evidence is historical
acceptance evidence; it is not evidence of live marketing publication.

Emergency stop is boundary-based: it blocks new automated submissions but does
not cancel an in-flight provider request. Uncertain provider outcomes remain
blocked for operator review. Recovery requires inspecting attempts and leases;
automatic replay is not allowed. Rollback is an application-image rollback,
with database restore only when schema compatibility requires it. Off-disk
encrypted backup retention remains deferred.

## Two-day intensive pilot status

**PROPOSED, NOT ACTIVE.** The owner has replaced the seven-day pilot proposal
with two intensive local calendar days and multiple daily publications. The
repository currently supports multiple scheduled slots and enforces daily
occupancy, but the bounded automation path is still designed and tested around
one claimed run per local day and one selected product per run. A pilot-specific
expiry, automatic safe closeout, multi-publication acceptance evidence, and
provider quota/cost confirmation are not implemented. See the assessment in
[the automation roadmap](12-current-state-and-automation-roadmap.md).

## References

- [Current automation roadmap](./12-current-state-and-automation-roadmap.md)
- [Product A roadmap](./product-a-mvp-roadmap.md)
- [API integration guide](./06-api-integration.md)
- [Production readiness](./10-production-readiness.md)
- [Supervised deployment runbook](./11-supervised-local-deployment.md)
