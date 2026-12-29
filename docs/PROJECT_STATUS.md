# Affiliate Platform API — Project Overview & Current Status

**Document version:** 1.0
**Status date:** 2026-12-25
**Classification:** Authoritative project overview and status baseline

**Current integration baseline:** `5ba5cd66692e421b20a2cf6d6bb1a5f8f2c330f1`
(`main` and the local `origin/main` reference). The current development
candidate is `63cca7de5ef769857ebffa21af9385413451923c` on
`ui-ux-closeout-increment`. Neither is a production deployment claim. The last
accepted production deployment remains
`50abd93408c4ba040f2485991eab4c9eaadf49be`.

This document is the authoritative concise status record for Product A. It
consolidates the accepted historical deployment, monitoring, backup/recovery,
release, and H11 records without replacing those records. Evidence dated before
2026-12-23 is identified as historical; this document does not refresh
production observations.

## Documentation authority

`README.md` provides navigation. This file is the single current status
authority. `OPERATIONS.md` is the operational-procedure authority;
`PROJECT_AUDIT.md` records findings and cleanup stages;
`12-current-state-and-automation-roadmap.md` records automation dependencies;
and `product-a-mvp-roadmap.md` records Product A feature scope and acceptance
history. Dated reports, records, planning documents, and archives preserve
historical evidence or proposals and do not override this status.

Use these evidence labels consistently: `IMPLEMENTED`, `CI VERIFIED`,
`CONTROLLED VERIFIED`, `PREVIOUSLY ACCEPTED`, `UNVERIFIED`, `DEVELOPMENT
REQUIRED`, `PROPOSED`, and `DEFERRED`.

> **23 December 2026 · O1.5 acceptance**
> Owner-authenticated direct recurring preparation completed with exit code `0`.
> Protected postflight checks accepted the approved image, schema `027`, one
> Worker/one Beat, bounded AI limits, closed execution gates, enabled emergency
> stop, absent Redis latch, disabled policy, and inactive durable activation.
> Execution remained disabled; no provider call, AI generation, publishing,
> migration, or activation was performed. See
> [the O1.5 operational report](2026-12-23-o15-operational-report.md).

> **H12:** owner approval was recorded, but protected gate/latch activation was
> not executed. The policy remained disabled, durable activation inactive,
> emergency stop enabled, and the Redis latch absent. See
> [the H12 activation report](2026-12-23-h12-activation-report.md).

> **H12/O15 consolidation checkpoint**
> Windows is the primary development environment and GitHub `main` is the
> authoritative source. Ubuntu remains production-only. Broker and recurring
> preparation helpers are integrated and the Linux safety CI job is green; direct
> H12 activation wrappers, checksum manifests, offline fixtures, and review
> archives remain outside the source baseline pending final security review.
> H12 is not active. Remaining tasks are review of privileged activation controls
> and a separate owner-approved activation decision.

## A. Project overview

Affiliate Platform API is a single-operator affiliate marketing platform for
manual and bounded automated product discovery, product selection, affiliate
link management, AI-generated marketing content, publishing, and operational
monitoring. It is Product A, not an affiliate-network marketplace or SaaS
platform.

The implemented core workflow is:

`AliExpress → Product Discovery → Product Selection → Affiliate Link → AI Content Generation → Publishing Queue → Telegram → Operational Monitoring`

Manual discovery, selection, editing, queueing, scheduling, and publishing are
implemented. Bounded automation reuses the existing discovery,
recommendation, AI content, queue, scheduler, and publisher services. Long-term
business objectives such as additional publishing platforms, advanced
  analytics and billing remain future or deferred work. The approved 12-hour,
  eight-publication pilot contract is implemented as an inactive development
  capability; it is not a production activation or H12 completion.

> **25 December 2026 · Issue #72 deployment simplification**
> The protected deployment entry point is being consolidated around explicit
> immutable release, current-revision, and target-revision arguments. The
> default path keeps Worker/Beat stopped, verifies a PostgreSQL backup with an
> isolated restore, applies only the requested migration target, preserves
> application rollback images, and fails closed with owner-authorized database
> recovery. This is implementation/CI evidence only; no production deployment
> or migration was performed.

> **MP.2 development checkpoint:** the candidate frontend passes TypeScript,
> lint, 59 Vitest files / 272 tests, and the production build. Playwright was
> attempted locally but cannot launch because the required Chromium executable
> is not installed. Backend tests remain unexecuted in this Windows checkout
> because the project virtual environment lacks `pytest` and `ruff`; no
> dependency installation was performed under the zero-cost constraint.

## B. Technical architecture

The system is composed of:

- **Backend:** Python 3.12, FastAPI, SQLAlchemy, Pydantic, and service,
  repository, schema, and route layers.
- **Frontend:** Next.js 15, React, TypeScript, TanStack Query, and TailwindCSS.
- **Data and execution:** PostgreSQL 16 is the durable source of application
  state; Redis 7 provides Celery transport and realtime/SSE coordination.
- **Scheduling and workers:** Celery Worker executes bounded work and Celery
  Beat dispatches scheduled work. The existing scheduler and publisher are
  reused; automation does not create a parallel publishing pipeline.
- **Schema and delivery:** Alembic manages schema history. Docker and Docker
  Compose define development and supervised deployment profiles.
- **Operations:** Ubuntu 24.04 LTS, systemd, and GitHub Actions support the
  accepted deployment and validation workflow.
- **Providers:** AliExpress supplies product discovery data; Gemini generates
  marketing content; Telegram publishes marketing content. Facebook Page
  connection and provider-aware queue support exist in the MVP, while Telegram
  is the approved bounded automation destination.

The Next.js client calls workspace-scoped FastAPI routes. Backend services and
repositories persist products, workspaces, queue items, reservations, runs,
publish attempts, leases, and audit records in PostgreSQL. Redis is a
fail-closed execution latch/transport and is not the durable source of truth.

## C. Implemented capabilities

The MVP implements the following capabilities, subject to the limitations in
this document:

- Authentication, refresh-token handling, authorization, and workspace
  isolation.
- Workspace management, dashboard, product management, and product discovery
  and selection.
- Preservation of `Product.affiliate_url` and `commission_rate`; a marketing
  CTA never silently substitutes `product_url` for `affiliate_url`.
- Deterministic recommendations and AI-generated marketing content, including
  Arabic content generation.
- Telegram channel management, provider-aware publishing queue, scheduling,
  and Telegram publishing. Manual Facebook Page connection and publishing
  support also use the existing queue/publisher path.
- Bounded automation orchestration and an Automation Operations interface.
- Durable AI request/token reservations, admission limits, and settlement.
  These are application controls, not monetary spending caps.
- Audit history, durable execution evidence, leases and fencing, idempotency,
  duplicate prevention, and workspace-scoped publishing attempts.
- Failure handling and retention of uncertain outcomes. Uncertain Telegram
  attempts require explicit operator inspection and are not automatically
  replayed, released, or retried.
- 12-hour intensive pilot contract implementation: migration `029` raises the
  durable ceilings without rewriting historical migration `028`; the service
  creates one same-day ledger with eight Asia/Jerusalem slots at 90-minute
  intervals from 06:00 through 16:30, with an 18:00 closeout deadline. Locked
  request/token/publication reservations, one product per slot, duplicate
  prevention, bounded zero-retry dispatch, and focused contract tests remain
  in the existing architecture. This is `IMPLEMENTED` at source level only;
  provider, production, and activation evidence remain `UNVERIFIED`.
- D3.5A pilot lifecycle completion: additive migration `030` and the existing
  Operations surface support owner-authorized configure/update, contract
  validation, arm, cancellation, emergency-stop, and expired closeout. The
  lifecycle remains inactive by default; bounded owner-cost acceptance is
  recorded separately from verified-free-tier evidence. The development
  candidate also uses a pilot-scoped, exact-payload Redis fence and separates
  continuous Worker/Beat availability from provider authorization: pilot Beat
  schedules only heartbeat and the scoped dispatcher, while generic discovery
  and queue-publishing task entrypoints fail closed. Closeout and terminal
  failure revoke the scoped fence before commit. This is `IMPLEMENTED` at
  source level; isolated PostgreSQL/Redis/Celery lifecycle evidence and
  production deployment remain required.

Advanced analytics and additional publishing platforms are not completed
capabilities in this baseline. The 12-hour pilot ledger is implemented but
inactive and unverified against live providers.

## D. Permanent production server

The accepted historical deployment evidence describes a permanent home server:

- Hostname: `affiliate-server`.
- Lenovo model `80WW`, Intel Core i5-7300HQ, four cores/four threads.
- Approximately 8 GB RAM, 1 TB HDD, and 2 GB swap.
- Ubuntu 24.04 LTS, headless operation, SSH key authentication, and an enabled
  firewall.
- Application services are loopback-bound and accessed securely through SSH
  tunneling.

The six application services are **Frontend**, **API**, **PostgreSQL**,
**Redis**, **Celery Worker**, and **Celery Beat**. The deployment also includes
systemd-based monitoring and backup services plus a separate administrative
Telegram alert path. The accepted monitor records local service health,
backup state, disk, memory, CPU, and temperature conditions; the administrator
alert destination is separate from the marketing channel.

The 19 December deployment record historically verified healthy API/frontend,
PostgreSQL, Redis, one Worker at concurrency 1, and one Beat, as well as monitor
timer samples and a backup/restore rehearsal. It also records that a completely
offline host cannot be detected by the local monitor and that encrypted
off-disk recovery and provider billing/overage controls remain unverified.
These are historical verified runtime observations, not current live
observations. Production was not accessed for this document.

## E. Completed milestones

Completed or accepted milestones include:

- MVP backend and frontend implementation.
- AliExpress, Gemini, Telegram, and the existing provider-aware publishing
  integrations.
- First successful live automation through the supervised CI/operational
  workflow, with later durable evidence and recovery controls.
- Permanent Ubuntu deployment with six application services.
- UI acceptance, operational monitoring, administrative Telegram alert
  validation, and backup/restore validation.
- H11 successful supervised live automation acceptance.
- Operational documentation consolidation and MVP release creation.
- Preparation of the isolated development environment at the MVP release
  baseline.

The accepted records do not establish long-term unattended stability or an
active pilot.

## F. H11 acceptance evidence

The accepted H11 record dated 19 December 2026 reports
`H11_ACTIVATION_READINESS=PASS` and confirms monitoring and administrator-alert
acceptance. It records closed execution after the exercise, not an authorization
for ongoing automation.

The following detailed cycle values were supplied for this overview but are not
present in the repository's accepted H11 record and therefore remain
**owner-reported; evidence confirmation pending**:

- Result: PASS.
- Run ID: `1d38953d-7fd5-48dd-b0d2-2686ddb7661c`.
- Duration: approximately 7 seconds.
- AliExpress discovery requests: 1; selected products: 1.
- Gemini generation attempts: 1; input tokens: 1,315; output tokens: 261;
  total tokens: 1,576.
- Telegram publications: 1.
- Affiliate-link continuity preserved; AI reservation settled; durable
  execution evidence retained.
- No automatic external retries, no unresolved uncertain outcome, and
  execution returned to the fail-closed state after completion.

The accepted H11 record independently verifies the approved single-slot policy,
the effective Gemini model and AI admission settings, one Worker and one Beat,
closed execution controls, monitoring acceptance, and the decision not to
activate a pilot. A successful H11 cycle does not establish long-term
unattended operational stability.

## G. Release and deployment baselines

Production and development identities are distinct:

- **Last accepted production deployment:**
  `50abd93408c4ba040f2485991eab4c9eaadf49be`.
- **Development reference release:** tag `v1.0.0-mvp`, commit
  `e3b8bcdf36aef4d94f5446be161851a0198520c5`.
- **Release classification:** MVP pre-release.

The MVP release tag has not been represented as deployed to production. PR #64
is the final production safety closure; PR #65 is the subsequent operational
consolidation. Those PR references are release-history context, not a claim of
new deployment in this checkout.

The last accepted database evidence reports Alembic revision `027`, 22 tables,
and 40 foreign keys. This database evidence is historical and was not refreshed
for this documentation task.

## H. Security and operational safeguards

The existing safeguards are part of the MVP baseline and must be preserved:

- Authentication, authorization, and workspace/tenant isolation.
- Execution Gate, Workspace Activation, Emergency Stop, and the fail-closed
  Redis Execution Latch.
- AI budget enforcement through durable request/token admission and settlement.
- Idempotency, leases, fencing, duplicate prevention, and publish-attempt
  history.
- Durable execution evidence, audit history, and retention of uncertain
  outcomes for operator resolution.
- Backup, restore rehearsal, monitoring, and recovery procedures.

Application AI limits do not guarantee provider quota, billing, or zero-cost
behavior. No future cleanup should remove or weaken these controls without
explicit owner approval and replacement evidence.

## I. Current automation policy

The approved policy intent is a single-slot, manually controlled configuration:

- One workspace and one Telegram destination.
- One daily execution slot at 18:00, timezone `Asia/Jerusalem`.
- Recovery window: 120 minutes.
- One AliExpress discovery request, maximum 20 discovered products, and one
  selected product.
- One Gemini generation attempt using `gemini-3.5-flash-lite`, Arabic marketing
  content, and a maximum of 512 output tokens.
- At most one Telegram publication per daily cycle.
- Seven-day duplicate prevention.
- Zero automatic external retries and no automatic replay of uncertain
  outcomes.
- One Worker at concurrency 1 and one Beat scheduler.
- Target incremental financial cost: `$0`.

Request and token limits are application-enforced admission limits. They are
not provider billing guarantees, quota guarantees, or a USD spending cap.

## J. Current execution state

According to the latest accepted operational report, the API, PostgreSQL,
Redis, and Worker were healthy; exactly one Worker and one Beat were running;
and monitoring and backup timers were active. The saved automation policy was
disabled, the Redis execution latch was absent, and the reported environment
state was:

```text
AUTOMATION_EXECUTION_ENABLED=false
AUTOMATION_WORKSPACE_ACTIVATION_ENABLED=false
AUTOMATION_EMERGENCY_STOP=true
AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED=false
```

Automatic execution remains disabled. The website exposes policy and operations
surfaces, but this record does not establish that it can independently open or
close every server-side execution control. The exact manual activation and
deactivation workflow remains an open verification item.

## K. Owner-approved direction

The owner has approved the following direction:

- Preserve the existing MVP while completing only explicitly approved work.
- Maintain strict production/development separation.
- Start and stop automation manually.
- Do not activate the implemented 12-hour pilot until PostgreSQL/concurrency,
  provider quota, billing, production, and owner-controlled acceptance
  evidence is complete.
- Document the project before cleanup, then review and simplify the structure.
- Remove unnecessary elements only after dependency analysis and explicit
  approval.
- Preserve data, security controls, and accepted evidence.
- Avoid additional financial costs without approval and plan future work
  collaboratively.

The 12-hour intensive pilot is the current approved preparation target. Its
date remains unassigned, it is inactive by default, and H12 remains pending
and is not completed.

## L. Open items and deferred work

- Verify the exact existing manual activation/deactivation workflow.
- Verify which execution controls are available through the website.
- Distinguish prevention of new runs from stopping an in-flight run.
- Establish long-term operational stability evidence.
- Establish independent off-disk backup and recovery-key custody.
- Provide safe phone access if approved.
- Independently verify provider quotas and billing.
- Inventory and clean up the repository after dependency analysis and explicit
  approval.
- Plan future product and UI/UX development collaboratively.

None of these items is implemented or re-verified by this task.

## L.1 Prioritized backlog

The backlog is managed in GitHub under the Product A project when project
access is available. Existing issues must be reused before creating a new one.
Until Project access is available, the repository issue list is the canonical
backlog fallback; no duplicate task list is maintained in `docs/`.

1. **P0 — Project organization:** keep this authority map, reconcile duplicate
   authorization issues, and maintain one approved backlog.
2. **P0 — Development and deployment simplification:** reduce duplicated
   deployment entry points only after dependency review; preserve explicit
   migrations, one Worker/Beat, rollback, and fail-closed gates.
3. **P0 — Automation pilot safety:** validate the implemented slot/run,
   reservation, retry, and closeout contract; do not activate it.
4. **P0 — H12 activation readiness:** close current backup, quota/billing,
   monitoring, runtime, and privileged-control evidence gaps. Activation remains
   owner-controlled and disabled.
5. **P1 — UI/UX and accessibility:** continue Phase 12.1E validation across
   connected mobile/RTL workflows and visual evidence. The shared shell
   accessibility foundation is implemented on the current feature branch.
6. **P2 — Product discovery and content:** improve only from demonstrated user
   evidence; preserve deterministic recommendations and shared AI/Queue paths.
7. **P2 — Analytics and affiliate attribution:** decide Product A attribution
   requirements before implementing any revenue or click-tracking scope.
8. **P3 — Future integrations:** defer OAuth and additional networks until the
   manual Product A workflow and safety evidence justify expansion.

## M. Next documentation stages

1. Project Overview & Current Status — this document.
2. Server & Operations Guide.
3. Project Audit & Cleanup Plan.
4. Future Development Roadmap.

Only the first stage is completed in this task.

## Evidence and references

- [19 December 2026 closed deployment evidence](2026-12-19-closed-deployment.md)
- [19 December 2026 H11 activation readiness](2026-12-19-h11-activation-readiness.md)
- [Current state and automation roadmap](12-current-state-and-automation-roadmap.md)
- [Product A MVP roadmap](product-a-mvp-roadmap.md)
- [README](../README.md)

## Pilot final acceptance boundary

The inactive 12-hour pilot uses the existing PostgreSQL-backed slot ledger and
read-only Operations visibility. It creates eight same-day slots, permits at
most eight discovery requests, eight AI attempts, eight publication attempts,
and reserves 6,000 tokens per AI attempt against a 48,000-token aggregate
ceiling. The reservation includes the configured model's bounded input and
output categories; it is an admission estimate, not a provider-side cost or
quota guarantee. Dispatch remains fail-closed until bounded mode, zero retry
configuration, monitored-budget policy, and owner evidence for free-tier/no-
paid-billing operation are all present. Migration `029` is data-preserving for
the historical `028` rows and refuses to narrow incompatible pilot records
during a partial downgrade; a full downgrade removes the pilot tables as in
the historical migration.

The final targeted closeout adds pilot-specific recovery, authorization,
accounting, and disposable backup/restore evidence. The Operations endpoint
now distinguishes publication attempts from confirmed provider successes and
keeps unavailable AI settlement/uncertain values explicit. Gemini's documented
No `countTokens` requests are added. The existing generation response usage is
recorded, including thinking tokens where supplied. A provider-reported
overrun durably blocks subsequent estimated-budget reservations and emits a
sanitized warning; quota/rate-limit failures stop the pilot without retries.
