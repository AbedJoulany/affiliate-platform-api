# Implementation Roadmap

**Status:** historical implementation tracker reconciled with the current
project status.
**Current source baseline:** `af728a17086d28ee68c2b0b35bdb6c8bf383b9cf` (`main` and local `origin/main`)
**Current source migration head:** `027`

This is roadmap detail, not current runtime authority. Use
[`PROJECT_STATUS.md`](./PROJECT_STATUS.md) for the current status and
[`OPERATIONS.md`](./OPERATIONS.md) for operational procedures.

Completed Phase A–E and Product A milestones remain recorded in git history and
the Product A roadmap. The active roadmap is now the three-phase automation
sequence below; older task descriptions must not be interpreted as current
activation authorization.

## Completed development

The repository has merged the Product A manual workflow, provider-aware Queue,
publishing attempt history, workspace authorization, AI accounting,
observability, controlled validation, supervised deployment hardening, and PR
#61 durable automation evidence and recovery. These capabilities are described
in [PROJECT_STATUS.md](./PROJECT_STATUS.md) and [06-api-integration.md](./06-api-integration.md).

## Phase 1 — Final Development

Priority: P0. No live providers or production activation.

- Enforce active durable workspace activation and matching policy revision during
  scheduled claim, atomically and workspace-scoped.
- Complete one bounded automation-owned publishing path using the existing
  Queue/Publisher boundary.
- Add recurring bounded daily execution while retaining fixed-date validation
  mode.
- Verify provider request limits, retries, ambiguity handling, and budget
  admission.
- Add PostgreSQL concurrency, multi-day, restart, emergency-stop, and
  fail-closed regression coverage.

Acceptance requires all confirmed Step 4D blockers to be resolved and focused
Linux CI evidence to pass.

## Phase 2 — Final Deployment

Priority: P0 after Phase 1.

- Restore trusted SSH access and verify the Ubuntu host, deployed revision, and
  database revision 027.
- Configure one persistent Worker and one Beat with explicit migration
  execution, single-scheduler enforcement, conservative resources, health
  checks, logs, and restart behavior.
- Verify backups, off-disk retention, restore, rollback, Redis recovery,
  emergency stop, and operator escalation.
- Configure the production workspace, destination, provider accounts, timezone,
  schedule, and approved budgets.

Acceptance requires a healthy, reversible, fail-closed supervised deployment.

## Phase 3 — Final Activation

Priority: P0 and separately approved.

- Execute one supervised Ubuntu cycle.
- Retain durable run, AI, affiliate URL, Queue, and publishing evidence.
- Run an owner-approved two-day intensive pilot with multiple daily
  publications. Pilot expiry and multi-publication semantics remain
  development work; execution is not authorized.
- Review stability, costs, alerts, recovery, and unresolved outcomes before any
  unattended expansion.

Acceptance does not permit automatic activation without explicit owner approval.

## Deferred or optional work

- Phase 12.1E accessibility/visual closeout remains deferred.
- Phase 12.4 authoritative revenue attribution remains deferred.
- Additional analytics, external monitoring infrastructure, and product-growth
  enhancements are optional and must not become activation prerequisites without
  a demonstrated safety dependency.

## Source of truth

Use [PROJECT_STATUS.md](./PROJECT_STATUS.md) for the current verdict and next
task, [12-current-state-and-automation-roadmap.md](./12-current-state-and-automation-roadmap.md)
for dependency detail, and [product-a-mvp-roadmap.md](./product-a-mvp-roadmap.md)
for the broader Product A feature roadmap.
