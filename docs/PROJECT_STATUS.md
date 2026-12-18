# Product A Project Status

**Status date:** 2026-12-17  
**Repository:** `AbedJoulany/affiliate-platform-api`  
**Verified source baseline:** `2827cadd556356872e91ccc4c8f5d6ad07b4a099`  
**Merged milestone:** PR #61 — durable automation evidence and recovery  
**Alembic source head:** `027`

## Current verdict

**DEVELOPMENT REQUIRED** for unattended daily automation.

The manual Product A workflow, durable automation evidence, workspace activation
APIs, budgets, execution gates, recovery records, and publishing safety controls
exist. The final automation audit identified two confirmed software blockers:

The final-development branch now contains the first implementation slice for
these blockers: scheduled candidates are revalidated against locked durable
activation state, automation publishing is rechecked at the shared provider
boundary, and bounded publishing is scoped to automation-owned Telegram items.
These changes remain unmerged and require PostgreSQL/integration validation.

Recurring bounded execution is implemented behind the disabled
`AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED` setting and still requires
multi-day integration validation.

The current Ubuntu runtime is **UNVERIFIED**. Read-only SSH inspection was
blocked by host-key verification, and GitHub deployment metadata alone does not
prove the current server revision or health.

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

## Remaining implementation

### P0 — Final automation readiness

- Validate durable activation and matching policy revision enforcement on the
  final-development branch under PostgreSQL concurrency.
- Validate the scoped automation-owned publishing path while retaining existing
  Publisher, Queue, latch, destination, attempt, and ambiguity checks.
- Add PostgreSQL concurrency and external-boundary regression coverage.

### P0 for unattended daily operation

- Add recurring bounded execution while preserving fixed-date bounded mode,
  daily uniqueness, workspace-local time, DST handling, and fail-closed defaults.

### P1 — Operational readiness

- Verify the actual Ubuntu deployment and database revision.
- Configure exactly one persistent Beat and the required Worker.
- Add restart, backup, off-disk retention, resource, logging, monitoring, and
  escalation evidence.
- Verify provider quotas, billing safeguards, and retry semantics.

## Proposed operating policy

The following values are **PROPOSED**, not current configuration:

- One workspace and one Telegram destination.
- One workspace-local cycle per day at 18:00 in `Asia/Jerusalem`.
- One AliExpress discovery request, up to 20 discovered products, one selected
  product, one Gemini request, and at most one Telegram publication.
- Arabic content, mandatory affiliate URL, seven-day product deduplication.
- `ALIEXPRESS_MAX_RETRIES=0`, `AI_MAX_ATTEMPTS=1`, and Telegram retry policy
  separately approved after ambiguity review.
- One Worker with concurrency 1 and one Beat.
- No automatic replay of uncertain provider outcomes.
- Seven-day supervised pilot before any unattended expansion.

Internal budgets do not guarantee zero monetary provider cost.

## Roadmap

1. **Final Development:** close the activation, publishing, recurring-mode, and
   request-control blockers with focused tests.
2. **Final Deployment:** restore trusted SSH access, verify Ubuntu, configure
   persistent services, backups, monitoring, provider settings, and rollback.
3. **Final Activation:** run one supervised Ubuntu cycle, then conduct the
   owner-approved seven-day controlled pilot.

No roadmap item authorizes live execution by itself.

## Owner decisions

- Approve schedule and missed-run policy.
- Approve Telegram transport-retry treatment for ambiguous outcomes.
- Approve Worker/Beat resource and single-scheduler policy.
- Confirm provider billing, quota, and overage safeguards.
- Restore trusted SSH host-key configuration or provide another read-only host
  evidence path.
- Approve each live execution boundary explicitly.

## Next authorized task

Implement the two P0 software corrections in one focused development scope,
starting with durable activation enforcement in the scheduled claim transaction.

## References

- [Current automation roadmap](./12-current-state-and-automation-roadmap.md)
- [Product A roadmap](./product-a-mvp-roadmap.md)
- [API integration guide](./06-api-integration.md)
- [Production readiness](./10-production-readiness.md)
- [Supervised deployment runbook](./11-supervised-local-deployment.md)
