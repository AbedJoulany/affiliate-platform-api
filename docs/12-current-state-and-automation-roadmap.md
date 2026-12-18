# Current State and Final Automation Roadmap

**Status:** authoritative current-state and automation handoff document
**Status date:** 2026-12-17
**Source baseline:** `6fd1bb9248214ec98066ffebf397683264132abf` (PR #62; PR #63 remains Draft)
**Alembic source head:** `027`

Use [PROJECT_STATUS.md](./PROJECT_STATUS.md) for the concise session handoff.
This document records the evidence and dependency detail behind that status.
Historical phase reports remain historical records and are not rewritten as
current verification.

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
boundary. Worker, Beat, and Flower must remain inactive outside an approved
validation or operating window.

## Confirmed software blockers

### A. Durable activation enforcement — P0, implemented on Draft PR #63

The final-development branch adds a locked policy/activation load before the
daily claim and repeats the activation revision check before automation work
and at the shared publishing boundary. Missing, inactive, stale, and
cross-workspace activation are rejected fail-closed. PostgreSQL scheduled
integration and related safety checks passed in the accepted CI run; the
branch remains Draft and unmerged.

Required validation:

- Validate active activation and matching policy revision in the claim
  transaction.
- Preserve workspace isolation, row locking, daily uniqueness, and fencing.
- Add PostgreSQL tests for missing, inactive, stale, cross-workspace, and
  concurrent activation state.

No migration was required; the activation schema already exists.

### B. Bounded publishing — P0, implemented on Draft PR #63

Bounded Beat schedules heartbeat and automation dispatch only. The protected
bounded workflow starts that Beat and a Worker, while both publishing task entry
points return `disabled_bounded_mode`. The collector observes publishing
attempts but does not dispatch a publisher.

The final-development branch adds a bounded publisher task that selects only
automation-owned Telegram items for the configured workspace and destination;
the existing orchestration path continues to use the shared publisher. The
scheduled PostgreSQL integration path reached the mocked publishing boundary
and retained attempt/provenance evidence in CI.

Required validation:

- Reconcile the historical supervised publication evidence with the current
  source.
- Reuse the existing Queue and Publisher path for one explicitly scoped
  automation-owned item.
- Preserve latch checks, destination restrictions, affiliate URL continuity,
  attempt history, ambiguity protection, and manual publishing compatibility.

### C. Recurring bounded mode — P0 for unattended daily operation, implemented on Draft PR #63

The branch adds a disabled recurring bounded-mode setting that derives the
workspace-local date and applies the configured recovery window. Fixed-date
bounded mode remains unchanged. CI covers the scheduled path; deployment and
live recurring operation remain unverified.

Required correction:

- Add a separate recurring bounded mode that derives the current local date.
- Preserve the existing fixed-date mode.
- Preserve DST handling, daily claim uniqueness, missed-run behavior,
  workspace/destination restrictions, and request limits.

### D. Provider cost and ambiguity controls require final policy — P1

AliExpress defaults to three retries, Gemini defaults to two attempts, and the
Telegram publisher has in-process and Celery retry layers. Internal AI budgets
are not monetary caps. Provider quotas, billing, and overage safeguards are not
verified in the repository.

Before unattended operation, the owner must approve actual retry limits and
verify provider account safeguards. A transport failure after a provider may
have accepted a request must not be treated as proven non-delivery.

### E. Persistent runtime verification is incomplete — P1

The supervised Compose profile contains API, frontend, PostgreSQL, Redis, and a
migration profile, but no Worker or Beat services. The generic development
Compose file contains Worker and Beat but also exposes infrastructure broadly
and runs migrations from API startup. No systemd unit or timer is stored in the
repository.

The current Ubuntu host could not be inspected because SSH host-key
verification failed. Deployed commit, database revision, service health,
restart behavior, backup state, off-disk retention, and host monitoring are
therefore UNVERIFIED.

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
| Telegram ambiguity | Safety protection exists | Final retry/operation policy |
| Worker/Beat | Scheduled integration verified; deployment unverified | Persistent single-scheduler deployment |
| Ubuntu deployment | PREVIOUSLY ACCEPTED, current state UNVERIFIED | SSH and host verification |
| Backups | PREVIOUSLY ACCEPTED | Current off-disk copy and restore evidence |
| Monitoring/alerts | Partial | Host/service alerting and escalation |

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

Scope: restore trusted SSH access, verify Ubuntu and revision 027, configure one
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

Scope: one supervised Ubuntu cycle, followed by an owner-approved seven-day
controlled pilot and stability review.

Acceptance:

- No duplicate daily run or publication.
- No unapproved provider request or financial charge.
- No automatic replay of uncertain outcomes.
- Durable evidence is retained outside the ephemeral operator session.
- Owner explicitly approves any move to unattended operation.

## Proposed initial operating policy

These are PROPOSED values only: one workspace, one Telegram destination, one
cycle daily at 18:00 in `Asia/Jerusalem`, one AliExpress request, up to 20
discovered products, one selected product, one Gemini request, Arabic content,
one Telegram publication, mandatory affiliate URL, seven-day product
deduplication, one Worker at concurrency 1, one Beat, and no automatic replay
of uncertain outcomes. The missed-run recovery window and Telegram retry count
require owner approval.

## Required owner decisions

- Schedule and missed-run policy.
- Telegram ambiguity and retry policy.
- Worker/Beat resource and single-scheduler policy.
- Provider quota, billing, and overage safeguards.
- Trusted SSH host-key restoration or alternative host evidence.
- Explicit approval for each live execution boundary.

## Next task

Review and, if approved, merge Draft PR #63. Then perform Final Deployment:
verify the Ubuntu host, configure one Worker and one Beat, and retain the
fail-closed defaults until a separate live-activation approval.

## Final-closure release-candidate evidence (2026-12-18)

The isolated `safety/final-closure` branch adds bounded automation safety only:
20-product maximum, one affiliate-preserving Telegram submission, zero
automatic external retries, no uncertain replay, and Asia/Jerusalem daily
policy/recovery/deduplication enforcement. Mocked automation regression is
123 passed and 61 skipped; the ordered discovery/content/bounded subset is
48 passed. PostgreSQL durable/concurrency evidence is still required and was
not claimed because disposable PostgreSQL infrastructure was unavailable.
Deployment, merge, activation, provider calls, and production configuration
changes remain separately controlled.
