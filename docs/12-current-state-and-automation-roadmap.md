# Current State and Final Automation Roadmap

> **19 December 2026 · [Closed deployment evidence](2026-12-19-closed-deployment.md)**
> All six services passed on affiliate-server. The deployed backend is
> `50abd93408c4ba040f2485991eab4c9eaadf49be`, schema `027`. The daily policy
> is saved disabled. Emergency stop remains on. No pilot or live activation
> has been approved. The 18 December handoff below is historical.

**Status:** H11 accepted; two-day intensive pilot remains proposed and inactive
**Current repository source:** `af728a17086d28ee68c2b0b35bdb6c8bf383b9cf`
**Accepted production deployment:** `50abd93408c4ba040f2485991eab4c9eaadf49be`
**Alembic source head:** `027`

Use [PROJECT_STATUS.md](./PROJECT_STATUS.md) for the concise session handoff.
This document records the evidence and dependency detail behind that status.
Historical phase reports remain historical records and are not rewritten as
current verification.

The pilot contract is not approved for implementation. Do not add publication
limits, slot semantics, expiry, closeout, or activation behavior until the
owner explicitly approves those acceptance criteria.

## Evidence vocabulary

**VERIFIED** means confirmed by the source baseline or repository tests.
**PREVIOUSLY ACCEPTED** means accepted in an earlier phase but not freshly
verified on the current Ubuntu host. **CONFIGURATION REQUIRED** means the code
exists but is not configured here. **DEVELOPMENT REQUIRED** means a confirmed
source-level gap. **UNVERIFIED** means current evidence is unavailable.
**PROPOSED** means owner approval is pending. **DEFERRED** is outside the
initial automation scope.

## Current implementation

VERIFIED or PREVIOUSLY ACCEPTED:

- Product A discovery/import, recommendations, AI content, Queue, Telegram,
  Facebook, authentication, workspace authorization, and frontend operations.
- AI request/token reservations, settlement, uncertain reservation retention,
  and fail-closed budget admission. These are not USD spending limits.
- Workspace activation/deactivation API with owner/admin authorization, policy
  revision validation, idempotency, row locks, and append-only control audits.
- Global execution gate, emergency stop, positive Redis execution latch, durable
  runs, leases, fencing, recovery state, publishing attempts, affiliate URL
  continuity, and sanitized discovery evidence.
- PostgreSQL and Beat/Worker integration coverage, controlled provider evidence,
  backup/recovery rehearsal, and supervised-local deployment evidence.

The repository defaults remain closed:

```env
AUTOMATION_EXECUTION_ENABLED=false
AUTOMATION_EMERGENCY_STOP=true
AUTOMATION_WORKSPACE_ACTIVATION_ENABLED=false
```

The Redis latch must remain absent until an explicitly approved execution
boundary. A healthy heartbeat does not authorize work. Keep Flower outside
the approved production scope.

## Implementation and operational evidence

### A. Durable activation

The dispatcher re-reads active policy and activation before the daily claim.
The shared provider boundary checks authorization again. Retain the accepted
concurrency and fencing tests. Policy intent alone does not enable execution.

### B. Bounded publishing

The bounded Beat schedule contains heartbeat and automation dispatch.
The orchestrator calls the shared publisher for bounded items. The separate
bounded polling task uses the existing Queue and Telegram publisher, checks
workspace and destination, marks transport failures terminal and catches item
errors. A separate single-item task is disabled in bounded mode. Earlier CI
used mocked providers. It does not establish live delivery or retry counts.

### C. Daily bounded mode

Recurring mode derives the cycle date in the configured workspace timezone.
Fixed-date mode is retained. A daily slot more than 120 minutes late must be
recorded as missed. The approved window is distinct from the per-run timeout.

### D. H11 closeout and proposed intensive pilot

H11 passed as a closed operational exercise. The accepted evidence is retained
in [the H11 record](2026-12-19-h11-activation-readiness.md) and [closed
deployment evidence](2026-12-19-closed-deployment.md). Execution remains
disabled: the policy is saved disabled, the emergency stop is on, and the Redis
latch is absent.

The owner has proposed a two-day intensive pilot with multiple daily
publications. This replaces the former seven-day pilot proposal but is not an
activation decision. Current source assessment:

| Concern | Assessment | Status |
| --- | --- | --- |
| Two/three/five publications per day | Slot generator and policy allow up to 10; destination occupancy lock prevents conflicting slots | Supported by existing scheduling primitives; end-to-end bounded evidence required |
| Multiple slots vs. multiple products per run | Slots are supported; bounded orchestration claims one daily run and one selected product | DEVELOPMENT REQUIRED for the pilot contract |
| Run uniqueness | Durable claim is unique per workspace/policy/local date, not per slot | DEVELOPMENT REQUIRED if each publication is a distinct run |
| Discovery bounds | Bounded configuration is one request, page size 20 | Supported at configuration level; test effective client call count |
| AI request/token budgets | PostgreSQL reservations enforce configured daily workspace/global request and token limits | Supported; provider quota/billing is unverified and limits must be sized for the selected publication count |
| Publishing limits | Queue scheduling and destination capacity locks exist; current bounded policy is one post/day | DEVELOPMENT REQUIRED to make 2/3/5 enforceable and observable |
| Duplicate prevention | Product seven-day history, queue ownership, submission guards, and unresolved-attempt blocking exist | Supported, but multi-slot integration tests are required |
| Lease/concurrency safety | Row locks, run leases, fencing, one Worker, and one Beat are implemented | Supported; no second scheduler may be introduced |
| Missed-run recovery | Missed slots close after the recovery window; safe generated-content recovery avoids new AI calls | Supported for current daily path; multi-slot recovery needs explicit tests |
| Two-day expiration/closeout | No pilot-specific durable expiry or automatic closeout exists | DEVELOPMENT REQUIRED |
| Provider quotas/cost | Internal budgets are not USD caps; AliExpress/Gemini/Telegram account safeguards remain unverified | DEVELOPMENT REQUIRED before activation |

Recommended smallest safe path: retain the existing single Worker/Beat and
shared services; add a pilot-scoped, server-controlled end timestamp and
publication-count policy; model each daily slot as a uniquely claimed slot (or
explicitly prove one run can own several slots); enforce the count at the
destination lock and publisher boundary; close the pilot automatically at the
end timestamp by turning off execution eligibility and keeping the emergency
stop on; then add mocked PostgreSQL integration tests for 2, 3, and 5 slots,
duplicate races, missed slots, lease expiry, uncertain submissions, and
closeout. Do not increase production limits, change the Redis latch, or make
provider calls until owner approval and account-quota evidence exist.

### E. Approved limits and actual enforcement

The [approved policy](PROJECT_STATUS.md#owner-approved-operating-policy--not-yet-applied)
is pending application. Verify ALIEXPRESS_MAX_RETRIES=0, AI_MAX_ATTEMPTS=1 and
TELEGRAM_MAX_RETRIES=0 on the actual path. Defaults are 3, 2 and 3 respectively.
The Celery publishing decorator still specifies three retries for escaped
TelegramPublishError. The bounded handler catches ordinary per-item failures.
Neither observation alone proves an external replay. Confirm the transport,
task, recovery, provider and subsidiary-call paths together.

One recorded discovery operation and page size 20 do not independently clamp
an oversized response. One queue slot does not prevent the Telegram publisher
from splitting long text or captions. Confirm enforceable upper bounds before
activation. Never retry an uncertain submission automatically. Preserve a
valid affiliate URL and reject missing links. Provider eligibility, quota,
billing and overage evidence remain mandatory for zero incremental cost.

### F. Host and recovery

The local CLI supersedes the historical SSH inspection blocker without granting
Docker or sudo rights. See the [18 December handoff](11-supervised-local-deployment.md).
The deployment was verified previously. Reuse matching evidence and close only
the remaining privileged runtime, rollback and restore gaps.

## Capability and configuration matrix

| Area | Current status | Required before unattended operation |
| --- | --- | --- |
| Workspace activation API | VERIFIED | Owner review and deployment configuration |
| Global execution gate/latch | VERIFIED, default closed | Owner-controlled activation procedure |
| Daily run uniqueness | VERIFIED in source/tests | Recurring-mode integration evidence |
| Local timezone/DST | VERIFIED in scheduling helpers | Multi-day recurring test |
| AI budget/reservations | VERIFIED | Provider billing confirmation |
| Affiliate URL continuity | VERIFIED | Live operational confirmation |
| Publishing attempts | VERIFIED | Bounded path covered with mocked provider |
| Telegram ambiguity | Safety protection exists | Prove approved zero external retries |
| Worker/Beat | Heartbeat healthy | Confirm one Beat and concurrency 1 |
| Ubuntu deployment | Accepted and local health checked | Reconcile release identities and gates |
| Backups | PREVIOUSLY ACCEPTED | Current off-disk copy and restore evidence |
| Monitoring/alerts | Local preflight passed | System timer acceptance and independent alert channel |

## Three-track roadmap

### Phase 1 — Final Development

Scope: activation claim enforcement, bounded publishing, recurring bounded
execution, provider request controls, recovery boundaries, and focused tests.

Acceptance:

- Inactive or stale activation cannot create a run.
- One mocked bounded cycle reaches exactly one scoped publication boundary.
- Fixed-date and recurring modes both preserve daily uniqueness and DST rules.
- Request counts include retries and subsidiary calls.
- Ambiguous outcomes are retained and never automatically replayed.
- PostgreSQL concurrency, interruption, emergency-stop, workspace-isolation,
  and fail-closed tests pass.

No live providers, deployment, migration, or activation occurs in this phase.

### Phase 2 — Final Deployment

Original deployment scope, retained for evidence matching: verify Ubuntu and revision 027, configure one
Worker and one Beat, separate migrations from API startup, configure loopback
exposure, backups, off-disk retention, logs, resources, monitoring, rollback,
and provider settings.

Acceptance:

- Approved source and database revision are verified on Ubuntu.
- Exactly one Beat and the intended Worker start after reboot.
- Redis loss, worker interruption, emergency stop, and rollback are rehearsed.
- Backups are integrity-checked and an off-disk copy exists.
- Execution remains fail-closed until activation approval.

### Phase 3 — Final Activation

Scope: one supervised Ubuntu cycle, followed by an owner-approved two-day
intensive pilot and stability review. The pilot remains proposed and disabled.

Acceptance:

- No duplicate daily run or publication.
- No unapproved provider request or financial charge.
- No automatic replay of uncertain outcomes.
- Durable evidence is retained outside the ephemeral operator session.
- Owner explicitly approves the pilot, its limits, its expiry, and any move to
  unattended operation.

## Approved policy and next action

Daily at 18:00 Asia/Jerusalem, 120-minute missed-run window. One primary
discovery, up to 20 products, at most one selection, one Gemini attempt,
Arabic, maximum one Telegram publication daily, seven-day deduplication.
One Worker at concurrency 1 and one Beat. Zero external retries and no
automatic replay of uncertain outcomes. The former seven-day pilot proposal is
replaced by a proposed two-day intensive pilot with multiple daily slots.
This proposal is unapplied and does not authorize execution. Do not reopen the
closed safety gates.

Confirm the workspace, destination, provider safeguards, independent alert
receiver, encrypted off-disk target and recovery-key owner. Conduct the
limited owner window described in PROJECT_STATUS.md. The window excludes
policy application and all live-cycle or unattended authorization.
