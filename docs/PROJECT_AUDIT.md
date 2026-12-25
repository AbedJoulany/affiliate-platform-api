# Affiliate Platform API — Project Audit & Cleanup Plan

Document version: 1.0
Date: 2026-12-23
Baseline: v1.0.0-mvp at e3b8bcdf36aef4d94f5446be161851a0198520c5
Scope: Read-only repository assessment; no cleanup performed

## 1. Executive summary

The repository is a working Product A MVP with a substantial but coherent
backend, frontend, test, automation-safety, deployment, and evidence surface.
The audit found no application module that can be safely removed solely from
static inspection. Most apparent complexity is intentional: workspace
authorization, provider-aware queueing, durable automation evidence, Celery
health, AI budget accounting, fail-closed execution gates, ambiguous-outcome
retention, PostgreSQL concurrency tests, and the protected live-cycle workflow
all have direct references and regression coverage.

The safest cleanup order is documentation first, then repository hygiene,
configuration/dependency alignment, operational-script review, and only then
confirmed code simplification. Database history and execution safeguards must
remain protected.

The main evidence-backed findings are:

- A tracked macOS metadata file exists at iop/.DS_Store.
- pyproject.toml declares passlib[bcrypt], while application authentication uses
  native bcrypt and requirements.txt does not declare passlib. This is
  dependency metadata drift requiring validation before any removal.
- Three Compose files and two production deployment scripts overlap, but their
  development, supervised, automation, and deployment roles are distinct.
  Consolidation requires an operational compatibility matrix, not deletion.
- Several historical documents retain old phase, Product B, or pre-H11
  statements. They are useful evidence but should be clearly historical or
  superseded by PROJECT_STATUS.md and OPERATIONS.md.
- No static-reference evidence supports removing backend services, frontend
  features, Celery tasks, migrations, tests, or the vendored AliExpress SDK.

This document is an assessment and plan only. No source, configuration,
dependency, migration, test, operational script, tag, branch, or production
asset was changed.

## 2. Audit method and evidence boundary

The assessment used the isolated development checkout only:

- Branch: docs/mvp-project-baseline.
- HEAD: e3b8bcdf36aef4d94f5446be161851a0198520c5.
- Tag: v1.0.0-mvp.
- Tracked files at audit start: 599.
- Relevant untracked file: docs/OPERATIONS.md, created by the prior
  documentation task. docs/PROJECT_STATUS.md remains tracked and modified.

Line counts were produced with git ls-files grouped by path and wc -l. Counts
include blank lines in tracked text files and exclude untracked files, ignored
files, binary content, and generated runtime artifacts. They are inventory
measures, not complexity or quality scores.

No secret contents were read. Environment examples were inspected only as
names/placeholders. No database, Docker daemon, production host, provider,
Redis instance, AI provider, or publishing destination was accessed.

## 3. Repository inventory

### 3.1 Main directories

| Directory | Responsibility | Tracked files | Lines |
| --- | --- | ---: | ---: |
| app | FastAPI backend and domain services | 160 | 19,597 |
| frontend | Next.js application, features, tests, and public assets | 261 | 37,288 |
| tests | Python unit/integration/regression tests | 88 | 21,816 |
| docs | Product, architecture, roadmap, operations, and evidence | 30 | 12,629 |
| alembic | Migration configuration and revisions | 29 | 2,721 |
| ops | Deployment, monitoring, and administrative alert artifacts | 7 | 497 |
| scripts | Trusted bootstrap, migration-assistance, and protected live-cycle scripts | 6 | 788 |
| .github | CI and protected live-operation workflows | 2 | 384 |

Additional tracked root files include README.md, AGENTS.md, Dockerfile,
alembic.ini, pyproject.toml, requirements.txt, uv.lock, .env.example,
.dockerignore, .gitignore, and three Compose files.

### 3.2 Backend source inventory

| Component | Files | Lines | Assessment |
| --- | ---: | ---: | --- |
| app/api | 17 | 1,409 | Registered FastAPI route and dependency layer |
| app/services | 28 | 7,627 | Product, queue, provider, automation, health, and workspace behavior |
| app/repositories | 12 | 2,254 | SQLAlchemy data-access layer |
| app/models | 18 | 1,387 | ORM models through migration 027 |
| app/schemas | 18 | 1,576 | Pydantic API contracts |
| app/auth | 9 | 595 | Login, refresh, authorization, and user access |
| app/worker | 8 | 435 | Celery application, tasks, heartbeat, and async lifecycle |
| app/ai | 11 | 988 | Provider abstraction, Gemini/OpenAI, prompts, validation, usage |
| app/aliexpress | 11 | 1,076 | AliExpress client, parsing, mapping, URL handling, and types |
| app/telegram | 5 | 548 | Telegram client, publisher, validation, and result types |
| app/facebook | 4 | 255 | Facebook client, encryption, and publisher |
| app/core | 8 | 652 | Settings, database, security, workspace, enums, and rate limits |
| app/events | 7 | 552 | SSE/realtime event publisher, consumer, broadcaster, and health |
| app/recommendations | 2 | 118 | Deterministic recommendation scoring |

### 3.3 Frontend inventory

The frontend has 26 route/application files and 180 feature files. The
application routes include:

- Authentication: /login.
- Dashboard: /dashboard.
- Product workflow: /products, /products/[id], /discovery, /ai, /queue.
- Channels: /channels.
- Automation: /automation/settings and /automation/operations.
- Profile: /profile.
- Settings: /settings plus general, AI, AliExpress, discovery, scheduling,
  and Telegram pages.
- Framework/error/runtime files: root page, layouts, providers, global error,
  not-found, and global CSS.

Feature areas are ai, auth, automation, categories, channels, dashboard,
discovery, products, queue, realtime, and settings. API clients and hooks are
co-located under each feature. The shared API client handles access-token
attachment, refresh, redirect, and workspace-header isolation.

The frontend has 11 shared components outside features and 12 Playwright E2E
files totaling 1,933 lines. Static references connect every listed feature to
routes, navigation, tests, or another feature; no unreachable feature was
confirmed.

### 3.4 Database inventory

The repository contains 18 ORM model files and 27 historical Alembic revision
files, with source head 027. The model layer covers:

- Identity and tenancy: users, refresh_tokens, workspaces, memberships,
  workspace_settings.
- Catalog and providers: products, AliExpress categories, Telegram channels,
  Facebook pages.
- Queue and delivery: queue_items, queue_publish_attempts, attempt resolutions.
- Automation: policies, activations, control audits, runs, run items, AI
  reservations, reservation reviews, operator audit events, and discovery
  evidence.

Migrations 001–027 form a compatibility chain. Earlier Product B-era revisions
and the explicit Product B removal revision remain part of the historical
upgrade path and must not be deleted or rewritten.

### 3.5 Tests

Python tests total 88 tracked files and 21,816 lines. Coverage is organized
around authentication, authorization, workspace isolation, products,
AliExpress, AI providers, queue/publishing, Telegram, Facebook, SSE/events,
health, recommendations, automation policy/discovery/content/queue/orchestration,
AI budgets, operations, concurrency, durable evidence, and protected live
workflow contracts.

Frontend tests are colocated with features and components. Playwright tests
cover smoke, workspace flow, discovery/image search, product/AI context,
queue/retry, responsive products/queue, automation settings, and automation
operations. CI separates Python, PostgreSQL, frontend, E2E, and integrated
operations jobs.

### 3.6 Documentation, operations, configuration, and generated artifacts

Documentation consists of current product/architecture documents, roadmap and
phase documents, deployment and validation runbooks, accepted 19 December
evidence, planning records, and an archive directory. The new authoritative
documents are:

- docs/PROJECT_STATUS.md.
- docs/OPERATIONS.md.

Operational files include two shell deployment scripts, a Python administrative
alert implementation, two systemd alert units, and two environment templates.
Scripts include trusted bootstrap, legacy workspace assignment, protected live
cycle preparation/collection, protected Redis latch control, and a protected
Beat runner.

Configuration includes pyproject.toml, requirements.txt, uv.lock,
frontend/package.json, frontend/package-lock.json, .env.example,
frontend/.env.example, .gitignore, .dockerignore, Dockerfiles, Compose files,
and Alembic configuration.

The tracked vendored area iop is the AliExpress IOP SDK compatibility layer.
It includes the tracked file iop/.DS_Store, which is a generated operating
system artifact and a cleanup candidate. Lockfiles are intentional
reproducibility artifacts and should not be treated as generated clutter.

## 4. Current architecture assessment

### 4.1 Backend

FastAPI routes are registered centrally in app/api/v1/router.py. Routes delegate
to services, services use repositories and models, and schemas define API
contracts. Provider integrations are isolated under app/aliexpress, app/ai,
app/telegram, and app/facebook.

Product discovery and import share ProductImporter upsert behavior. Manual
content uses AIContentService; bounded automation uses
AutomationContentGenerationService and delegates to the shared provider,
validation, recommendation, workspace settings, and queue services.

QueueService remains the common publishing boundary for manual and automation
paths. Telegram and Facebook publishers are provider-specific implementations.
Publish attempts, idempotency, affiliate URL fingerprints, queue state, and
uncertain outcomes are durable.

### 4.2 Frontend

The Next.js app uses feature-local API clients, hooks, types, and components
with shared layout, primitive UI, state, and workspace helpers. React Query
provides server state. The shared Axios client attaches authentication and
workspace headers and performs one refresh flow.

The apparent size of the queue and discovery areas reflects realtime SSE,
polling fallback, destination selection, responsive views, scoring explanation,
image search, and regression tests. Static references and tests show these are
not isolated dead implementations.

### 4.3 Automation

The automation path is intentionally layered:

policy and workspace activation → server execution gate → Redis latch check →
daily claim/lease/fencing → discovery → recommendation → AI reservation/content
→ Queue → existing publisher → durable evidence and settlement.

The source supports manual configuration/preview, disabled orchestration,
bounded recurring primitives, workspace activation records, emergency stop,
Redis latch checks, AI budgets, missed-run handling, and durable run evidence.
The accepted production state keeps the global gate closed, emergency stop on,
recurring mode off, and latch absent.

The owner no longer requires fixed-duration pilot behavior. No pilot lifecycle
or multi-slot implementation should be added as part of cleanup.

## 5. Findings by subsystem

Finding classifications are KEEP, IMPROVE, CONSOLIDATE, ARCHIVE,
REMOVE_CANDIDATE, INVESTIGATE, and PROTECTED.

### 5.1 Backend findings

**B-001 — Automation service boundaries are complex but referenced.**
Paths: app/services/automation_orchestration.py, automation_content.py,
automation_discovery.py, automation_queue.py, automation_policy.py,
automation_activation.py, automation_operations.py.
Evidence: route registration, worker dispatch, cross-service imports, dedicated
tests, PostgreSQL integration tests, and protected live scripts all reference
these modules.
Classification: KEEP / PROTECTED.
Action: do not remove or merge during routine cleanup. Consider later
documentation of the call graph and only simplify after regression validation.
Risk if changed: high. Confidence: high. Owner approval: required.

**B-002 — Product discovery persistence and importer are shared compatibility
paths.**
Paths: product_discovery_persistence.py, product_importer.py,
product_discovery.py, aliexpress_import.py, automation_orchestration.py.
Evidence: multiple first-party imports and dedicated importer/discovery tests.
Classification: KEEP.
Action: preserve shared upsert behavior; investigate only if a future call-graph
review proves one path can be removed without changing deduplication.
Risk: high. Confidence: high.

**B-003 — passlib declaration is not aligned with current authentication
implementation.**
Paths: pyproject.toml line 17, requirements.txt line 10,
app/auth/security.py.
Evidence: source imports native bcrypt; pyproject declares passlib[bcrypt];
requirements declares bcrypt but not passlib; uv.lock retains passlib.
Classification: IMPROVE.
Proposed action: choose one authoritative dependency source after a clean
installation matrix confirms runtime, CI, and Docker behavior. Do not remove
passlib or edit lockfiles in this audit.
Benefit: fewer dependency sources and clearer build reproducibility.
Risk: medium; an incorrect removal could break an environment that still
imports passlib indirectly. Confidence: high. Owner approval: required.
Validation: clean Docker dependency install, CI install, auth tests, and
packaging/import smoke check. Rollback: restore the prior dependency declaration
and lockfile.

**B-004 — Historical migration chain is not a cleanup target.**
Paths: alembic/versions/001–027 and app/models.
Evidence: every migration is part of the linear revision history; current head
is 027; later migrations depend on earlier Product B-removal and workspace
transitions.
Classification: PROTECTED.
Action: retain all historical migrations. Future schema simplification requires
a new approved migration strategy and restore rehearsal.
Risk: critical. Confidence: high.

### 5.2 Frontend findings

**F-001 — No unreachable feature was confirmed.**
Paths: frontend/src/features/* and frontend/src/app/*/page.tsx.
Evidence: all feature areas are connected to routes, AppShell navigation,
another feature, API clients, or tests. Categories is used by discovery and
workspace settings; realtime is mounted by the dashboard layout; automation
pages are navigated and tested.
Classification: KEEP.
Action: no deletion. A later bundle/dependency analysis may identify unused
exports, but static path inspection is insufficient.
Risk: high if guessed. Confidence: medium-high.

**F-002 — Settings pages are capability placeholders, not proven dead routes.**
Paths: frontend/src/app/(dashboard)/settings/*,
frontend/src/features/settings/components/CapabilityView.tsx.
Evidence: SettingsLayout links to all pages and the pages render a shared
capability component; the routes are framework-reachable.
Classification: IMPROVE.
Action: decide later whether to simplify the settings navigation or label
deferred settings more clearly. Do not remove routes solely because some
settings are not fully implemented.
Risk: low-medium. Confidence: high. Owner approval: required for navigation
changes.

**F-003 — Queue/discovery UI duplication requires component-level analysis.**
Paths: discovery and queue component directories, shared score/image/product
components.
Evidence: shared components coexist with feature-specific variants because
discovery and products have different data and workflows; tests reference both.
Classification: INVESTIGATE.
Action: map props and rendering responsibilities before any consolidation.
Risk: medium-high. Confidence: medium. Validation: frontend typecheck, unit,
E2E, and visual/manual workflow checks. Rollback: revert individual component
consolidation.

### 5.3 Automation, operations, and safety findings

**A-001 — Compose layers overlap but have distinct safety roles.**
Paths: docker-compose.yml, docker-compose.supervised.yml,
docker-compose.automation.yml.
Evidence: development Compose includes reload and implicit migration;
supervised Compose is loopback-only and migration-explicit; automation Compose
adds one Worker/Beat without migration or host ports.
Classification: IMPROVE.
Action: document one source-of-truth matrix and later consider reducing
repetition only if service, port, profile, and safety behavior remains
identical. Do not merge files during cleanup by default.
Risk: high for deployment compatibility. Confidence: high. Owner approval:
required. Rollback: restore the prior Compose files.

**A-002 — Deployment scripts share checks but represent different lifecycle
operations.**
Paths: ops/direct-final-deployment.sh and ops/deploy-worker-beat.sh.
Evidence: both use affiliate-home, the staged source, closed environment
assertions, one Worker/Beat, schema 027, and health checks; the direct script
performs release staging, backup, image deployment, monitoring installation,
and rollback; the Worker/Beat script performs a narrower service deployment
and rollback.
Classification: INVESTIGATE.
Action: build a step-by-step equivalence matrix and identify the actual
systemd/owner entry point before proposing consolidation. Do not delete either
script. Production-installed copies and external units remain unverified.
Risk: critical. Confidence: high. Owner approval: required.

**A-003 — Protected live-cycle scripts must remain isolated from routine
operations.**
Paths: scripts/protected_live_cycle.py, protected_live_redis.py,
run_protected_live_beat.py, .github/workflows/protected-live-automation.yml.
Evidence: workflow_dispatch, one-time issue label, disposable database,
synthetic workspace cleanup, latch cleanup/assertion, and explicit provider
secrets supplied only by CI.
Classification: PROTECTED.
Action: preserve; do not expose as a normal operator command or simplify away
its cleanup and authorization checks.
Risk: critical. Confidence: high.

**A-004 — Automation safeguards are not cleanup candidates.**
Paths: execution gate, activation, orchestration, queue, AI budget, evidence,
worker heartbeat, and relevant tests.
Evidence: direct imports, multiple side-effect checks, durable reservations,
leases/fencing, duplicate prevention, ambiguous-attempt protection, and
PostgreSQL concurrency tests.
Classification: PROTECTED.
Action: preserve all gates, latch behavior, emergency stop, budget admission,
workspace checks, idempotency, evidence, and uncertain-outcome retention.
Risk: critical. Confidence: high.

### 5.4 Documentation findings

**D-001 — Current authority is now clear, but older documents conflict in
status wording.**
Paths: docs/PROJECT_STATUS.md, docs/OPERATIONS.md, docs/01-project-overview.md,
docs/06-api-integration.md, docs/10-production-readiness.md,
docs/11-controlled-validation-runbook.md, docs/12-current-state-and-automation-roadmap.md.
Evidence: older files contain earlier source baselines, pre-H11 wording,
Product B historical sections, or statements that differ from the current
closed execution state.
Classification: CONSOLIDATE.
Action: add concise historical/superseded labels and links to the two
authoritative documents during C1. Do not erase accepted evidence.
Risk: medium. Confidence: high. Owner approval: required for broad wording
changes.

**D-002 — Historical phase and design documents should be retained but
categorized.**
Paths: docs/planning, docs/archive, docs/records, phase runbooks, and roadmap.
Evidence: documents preserve design decisions, accepted test evidence, and
historical implementation context; some contain obsolete proposals.
Classification: ARCHIVE.
Action: propose a clear retention map and labels; do not move or delete during
this assessment.
Risk: low if only labeled; high if evidence is deleted. Confidence: high.

### 5.5 Repository hygiene findings

**H-001 — Tracked macOS metadata file.**
Path: iop/.DS_Store.
Evidence: git ls-files reports it as a tracked file; it is unrelated to the
AliExpress SDK API.
Classification: REMOVE_CANDIDATE.
Action: remove only in an approved hygiene change and add/verify an appropriate
ignore rule.
Benefit: removes non-source repository noise.
Risk: low. Confidence: high. Owner approval: required. Validation: verify no
source dependency and run repository packaging/tests. Rollback: restore the
tracked file if an unexpected tool requires it.

**H-002 — Vendored IOP SDK is not removable based on directory age or style.**
Path: iop.
Evidence: app/aliexpress/api_client.py uses the SDK boundary and tests import
iop.IopClient, IopRequest, and IopResponse; pyproject explicitly excludes it
from first-party lint rules as a Python-2-era vendor compatibility layer.
Classification: PROTECTED.
Action: retain unchanged unless the AliExpress integration is deliberately
replaced and fully validated.
Risk: critical. Confidence: high.

## 6. Protected components

The following must not be removed or weakened during routine cleanup:

- docs/PROJECT_STATUS.md and docs/OPERATIONS.md.
- Authentication, refresh tokens, authorization, workspace membership, and
  X-Workspace-Id isolation.
- Product.affiliate_url and commission_rate semantics.
- Product discovery/import/upsert and deterministic recommendations.
- AI provider abstraction, content validation, Arabic content path, and budget
  reservations.
- QueueService, Telegram/Facebook publishers, publish attempts, idempotency,
  duplicate prevention, affiliate URL fingerprints, and uncertain-outcome
  retention.
- Execution Gate, Workspace Activation, Emergency Stop, Redis latch,
  one-Worker/one-Beat constraints, leases, fencing, durable evidence, and
  operator audit.
- Alembic migrations 001–027 and compatibility with revision 027.
- iop vendored AliExpress SDK.
- CI regression jobs, PostgreSQL concurrency/safety tests, frontend tests,
  E2E tests, protected live workflow, backup/recovery evidence, and monitoring
  artifacts.
- Release tag v1.0.0-mvp and accepted deployment evidence.

## 7. Cleanup candidate register

The actionable register contains ten items: IMPROVE 4, CONSOLIDATE 1,
ARCHIVE 2, REMOVE_CANDIDATE 1, and INVESTIGATE 2. KEEP and PROTECTED findings
are recorded separately because they are not cleanup targets.

| ID | Path | Classification | Benefit | Risk | Confidence | Approval |
| --- | --- | --- | --- | --- | --- | --- |
| B-003 | pyproject.toml, requirements.txt, uv.lock | IMPROVE | One dependency authority | Medium | High | Required |
| F-002 | frontend settings routes | IMPROVE | Clearer navigation | Low-medium | High | Required |
| F-003 | discovery/queue components | INVESTIGATE | Reduce UI duplication if proven | Medium-high | Medium | Required |
| A-001 | Compose files | IMPROVE | Less configuration repetition | High | High | Required |
| A-002 | deployment scripts | INVESTIGATE | Reduce operational duplication | Critical | High | Required |
| D-001 | current/historical docs | CONSOLIDATE | One status vocabulary | Medium | High | Required |
| D-002 | planning/archive docs | ARCHIVE | Easier evidence navigation | Low | High | Required |
| H-001 | iop/.DS_Store | REMOVE_CANDIDATE | Remove generated noise | Low | High | Required |
| C-001 | config/Compose flag matrix | IMPROVE | Prevent drift between defaults and deployment | High | High | Required |
| C-002 | legacy workspace helper | INVESTIGATE | Clarify whether migration aid is still needed | Medium | Medium | Required |

For every item, the required validation is a focused diff review, affected
tests, and an explicit rollback path. No item authorizes implementation in
this document.

## 8. Proposed documentation structure

The permanent ownership map is:

| Document | Permanent purpose | Authority |
| --- | --- | --- |
| `AGENTS.md` | Codex workflow, safety boundaries, and approval gates | Development policy |
| `README.md` | Repository entry point and navigation | Navigation |
| `PROJECT_STATUS.md` | Current implementation, evidence, blockers, and next task | Current status |
| `OPERATIONS.md` | Supported operational procedures and production boundary | Operations |
| `PROJECT_AUDIT.md` | Findings, cleanup stages, and evidence limitations | Audit/cleanup |
| `12-current-state-and-automation-roadmap.md` | Automation dependencies and acceptance detail | Roadmap detail |
| `product-a-mvp-roadmap.md` | Product A feature scope and historical acceptance record | Product roadmap |

No other document may claim current status or production readiness without
linking back to `PROJECT_STATUS.md` and preserving the evidence vocabulary.
The intended GitHub Project is **Affiliate Platform — Product A**. If Project
API access is unavailable, GitHub issues are the canonical backlog fallback;
do not create a second project-management source inside the repository.

Retain the existing files while progressively making the hierarchy clearer:

1. PROJECT_STATUS.md — current authoritative overview and status.
2. OPERATIONS.md — current operator procedures and limits.
3. 01-project-overview.md and 06-api-integration.md — stable architecture/API
   references, updated to point to current status.
4. 10-production-readiness.md and 11-supervised-local-deployment.md — release,
   deployment, and recovery references, clearly marked historical where
   appropriate.
5. 12-current-state-and-automation-roadmap.md and product-a-mvp-roadmap.md —
   roadmap/dependency detail, not current runtime authority.
6. docs/records and dated deployment/H11 files — immutable accepted evidence.
7. docs/planning and docs/archive — retained historical design and proposals,
   with explicit superseded labels.

C1 should update links and status banners only. It should not delete, move, or
rewrite accepted historical evidence.

## 9. Proposed repository structure

The current directory structure is already conventional and should not be
reorganized wholesale. A later cleanup may clarify ownership through README
tables and small local READMEs:

- app/api, schemas, services, repositories, and models remain the backend
  layers.
- app/provider directories remain separate from domain services.
- app/worker remains the Celery boundary.
- frontend/src/features remains feature-first; shared UI stays under
  frontend/src/components and shared transport/session under frontend/src.
- tests remain split by backend unit/integration concerns and frontend
  colocated/E2E concerns.
- ops and scripts remain separate: ops for deployment/host artifacts, scripts
  for trusted Python workflows.
- docs remains current references plus clearly labeled historical evidence.

Do not move files merely to make the tree look shorter. Framework conventions,
dynamic imports, test paths, Docker COPY behavior, and deployment scripts must
be checked first.

## 10. Prioritized cleanup stages

### C1 — Documentation consolidation

Scope: status banners, cross-links, evidence vocabulary, and historical labels.
Dependencies: preserve PROJECT_STATUS.md and OPERATIONS.md.
Risks: accidental loss of accepted historical meaning.
Acceptance: one current status authority, one operations authority, all
historical records link to them, no accepted evidence deleted.
Validation: link/path check, Markdown review, diff review.
Rollback: revert documentation-only commit.

### C2 — Repository hygiene

Scope: inspect iop/.DS_Store, ignored artifacts, generated files, and ignore
rules.
Dependencies: prove no runtime/package dependency.
Risks: removing a file used by a non-obvious packaging process.
Acceptance: only confirmed generated noise removed; lockfiles retained; no
application behavior changes.
Validation: package/build metadata review, focused tests, Git status check.
Rollback: restore removed artifact and revert ignore change.

### C3 — Configuration and dependency alignment

Scope: reconcile pyproject.toml, requirements.txt, uv.lock, .env.example, and
Compose/deployment overrides.
Dependencies: dependency-install matrix and production compatibility review.
Risks: broken Docker or CI installation, changed runtime behavior, flag drift.
Acceptance: one documented dependency source, no missing runtime package, all
closed-gate defaults preserved, lockfile intentionally updated only if
approved.
Validation: clean install, auth tests, CI-equivalent lint/test commands, Compose
config inspection without starting services.
Rollback: restore dependency/config files and lockfile.

### C4 — Operational script consolidation

Scope: compare direct-final-deployment.sh, deploy-worker-beat.sh, systemd
artifacts, and protected live scripts.
Dependencies: owner identification of actual production entry points and
external installed files.
Risks: broken rollback, backup, monitoring, or safety gates.
Acceptance: no duplicate active entry point remains unexplained; protected live
workflow remains isolated; rollback is documented and tested.
Validation: shell syntax, non-mutating config checks, controlled staging
validation, owner approval.
Rollback: restore the prior script set and deployment references.

### C5 — Backend and frontend simplification

Scope: only confirmed unused exports, duplicate components, or redundant
wrappers after C1–C4.
Dependencies: static reference map, framework route analysis, dynamic import
review, and test ownership map.
Risks: tenant/security regression, provider/publishing regression, hidden
framework reachability.
Acceptance: behavior and route/API contracts unchanged; protected tests remain;
security and automation safeguards unchanged.
Validation: focused unit/integration/E2E suites, typecheck, lint, build, and
manual critical-flow review.
Rollback: revert each small change independently.

### C6 — Final regression validation

Scope: full approved validation after earlier stages.
Dependencies: all accepted changes and owner approval.
Risks: false confidence if live provider evidence is conflated with CI.
Acceptance: backend, PostgreSQL concurrency, frontend, E2E, security,
workspace isolation, affiliate URL, queue, budget, idempotency, and recovery
checks pass; live evidence remains separately labeled.
Validation: CI-equivalent suites plus explicitly authorized operational checks.
Rollback: release rollback and documentation of failed acceptance.

Database simplification, migration squashing, security-control removal, pilot
lifecycle, multi-slot automation, and architecture changes are separate future
decisions, not C1–C6 cleanup work.

## 11. Acceptance criteria for the eventual cleanup program

- No cleanup begins without explicit owner approval for the affected stage.
- Only documented, evidence-backed files/components are changed.
- Production and development identities remain separate.
- PROJECT_STATUS.md and OPERATIONS.md remain authoritative and current.
- No historical migration 001–027 is modified or removed.
- No credentials, tokens, provider responses, or sensitive configuration enter
  Git or documentation.
- Execution safeguards, queue/publisher behavior, uncertain-outcome handling,
  AI budgets, and durable evidence remain intact.
- A focused validation set is run for every changed subsystem.
- Full regression validation is completed before declaring cleanup accepted.
- Rollback artifacts and a clear before/after inventory are retained.

## 12. Risks and rollback strategy

Highest-risk areas are deployment scripts and Compose overlays, automation
gates/latch behavior, queue/publisher semantics, workspace authorization,
database migrations, and provider credential handling. These require separate
owner approval and stronger validation.

Medium-risk areas are dependency metadata, frontend navigation, documentation
links, and shared component consolidation. Changes should be small and
independent.

Low-risk areas are confirmed generated artifacts such as iop/.DS_Store, after
packaging and source references are checked.

Rollback must be stage-specific: retain the prior document/config/script
versions, revert one small change at a time, restore the prior Compose/script
set before any deployment, and restore a compatible database backup only under
the accepted recovery procedure. Never use Git reset, broad cleanup, or
destructive volume commands as rollback.

## 13. Unverified items

- Exact production checkout path and installed operational script copies.
- Which systemd unit starts the complete Compose project after reboot.
- Current remote branch state beyond locally visible refs; no fetch was run.
- Actual current production service/configuration state.
- Daily backup directory and exact retention implementation.
- External provider quota, billing, and cost controls.
- Whether passlib is required by any external deployment packaging not visible
  in this repository.
- Whether any frontend component is reached through runtime-only dynamic
  behavior not visible to static references.
- Whether both deployment scripts are actively used in production or one is
  retained solely as rollback/history.

## 14. Decisions requiring owner approval

1. Whether to remove the tracked iop/.DS_Store artifact.
2. Which Python dependency file is authoritative and whether passlib should be
   removed after installation validation.
3. Whether to consolidate or merely document Compose layers.
4. Which deployment script is the supported owner entry point.
5. Whether to label or reorganize historical documentation without moving
   accepted evidence.
6. Whether settings placeholders should remain visible or be simplified in a
   future UI pass.
7. Whether any confirmed frontend/backend duplicate is worth the regression
   risk.
8. Whether the legacy workspace-assignment helper remains needed for any
   historical database.
9. Any future database simplification or migration strategy.
10. Any future feature development after the documentation and cleanup review.

## 15. Final audit conclusion

The repository is suitable for a staged, evidence-driven simplification review,
but not for broad deletion. The immediate value is documentation and
configuration clarity, not removal of core code. The only high-confidence
low-risk removal candidate identified is iop/.DS_Store. Dependency metadata
drift and historical documentation status drift deserve priority. Automation,
publishing, database history, security, recovery, and live-operation controls
must remain protected.

No cleanup was performed.

## Evidence paths

- [Project Overview & Current Status](PROJECT_STATUS.md)
- [Server & Operations Guide](OPERATIONS.md)
- [Supervised local deployment](11-supervised-local-deployment.md)
- [Closed deployment evidence](2026-12-19-closed-deployment.md)
- [H11 activation readiness](2026-12-19-h11-activation-readiness.md)
- [Current-state automation roadmap](12-current-state-and-automation-roadmap.md)
- [Product A MVP roadmap](product-a-mvp-roadmap.md)
- [CI workflow](../.github/workflows/ci.yml)
- [Protected live automation workflow](../.github/workflows/protected-live-automation.yml)

## 16. C1 and C2 Execution Outcome

Date: 2026-12-23

### C1 — Documentation consolidation

Status: READY_FOR_REVIEW.

The authoritative documentation register is now:

- `README.md` — project introduction and documentation entry point.
- `AGENTS.md` — repository and development instructions.
- `docs/PROJECT_STATUS.md` — current project status and accepted baseline.
- `docs/OPERATIONS.md` — current server and operations guide.
- `docs/PROJECT_AUDIT.md` — audit findings and staged cleanup plan.

The archive index at `docs/archive/README.md` identifies the current authorities and records the two completed relocations. Historical documents that remain referenced by repository documentation, tests, CI, or operational records were retained in place and labeled as historical where appropriate. No protected code, test, workflow, deployment, or operational-script dependency was changed to accommodate a move.

Relocation register:

| Original path | New path | Validation | Final status |
| --- | --- | --- | --- |
| `docs/backend/queue-publish-attempt-design.md` | `docs/archive/completed-phases/queue-publish-attempt-design.md` | No repository-wide reference was found before relocation; its internal relative link was corrected for the new depth | Archived and retained |
| `docs/planning/phase-e-platform-expansion-design.md` | `docs/archive/future-proposals/phase-e-platform-expansion-design.md` | No repository-wide reference was found before relocation; proposal is inactive and future roadmap work is deferred | Archived and retained |

`README.md` and `AGENTS.md` now point operators and developers to the three authoritative project documents. `AGENTS.md` also distinguishes the accepted production deployment baseline from the isolated development release baseline. Six retained planning/design records received historical-status banners; their original dates and evidence remain intact.

### C2 — Repository hygiene

Status: READY_FOR_REVIEW.

`iop/.DS_Store` was confirmed as a tracked macOS Finder metadata artifact. Repository-wide inspection found no references from application source, tests, CI workflows, deployment configuration, or operational scripts. It was the only file removed. `.gitignore` now contains the minimal `.DS_Store` rule; `.dockerignore` and all application files remain unchanged. Other temporary or generated-artifact observations remain candidates only and were not removed.

### Addressed finding register

| Finding ID | Original issue | Action taken | Files affected | Validation evidence | Remaining limitation | Rollback | Final status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| D-001 | Current and historical documentation were not clearly separated at the entry points | Added authoritative navigation and archive guidance; distinguished production and development baselines | `README.md`, `AGENTS.md`, `docs/archive/README.md` | Links and local paths checked after update | Some historical documents remain in place because their references or evidentiary value warrant retention | Revert the documentation-only edits to these files | Addressed for C1 |
| D-002 | Historical planning/design material was mixed with current documentation | Archived two unreferenced inactive documents and labeled retained historical records | `docs/archive/completed-phases/queue-publish-attempt-design.md`, `docs/archive/future-proposals/phase-e-platform-expansion-design.md`, six `docs/planning/*.md` records | Pre-move repository-wide reference checks; relocation register above | Remaining documents were not moved, and no broad archival decision was made | Move the two files back to their original paths and revert the moved-document link/banner edits | Partially addressed; remaining items retained deliberately |
| H-001 | Tracked `iop/.DS_Store` artifact | Removed the single confirmed artifact and added an ignore rule | `iop/.DS_Store`, `.gitignore` | Tracked-file check, reference scan, and `git check-ignore` validation | Other artifact candidates were not removed | Restore the file from the baseline and remove the added ignore rule | Completed |

### Scope boundary and limitations

C3 operational-script consolidation, C4 backend/frontend simplification, C5 dependency/configuration cleanup, and C6 final regression validation remain pending. No runtime, provider, database, Docker, or production validation was performed. Application behavior was not changed by scope; this is not a claim of unperformed runtime validation.

The local-link check also identified one pre-existing case-sensitive link in the untouched `docs/frontend/11-workspace-design-system.md` pointing to `../02-frontend-architecture.md`; the repository file is `docs/02-Frontend-Architecture.md`. It was not changed because it was outside the approved relocation and entry-point scope.

### Rollback instructions

For C1, reverse the two recorded moves, restore the prior relative link in the queue design record, and revert the navigation/archive-index/historical-banner edits while preserving the pre-existing `PROJECT_STATUS.md`, `OPERATIONS.md`, and `PROJECT_AUDIT.md` work as directed by the owner. For C2, restore `iop/.DS_Store` from the reference baseline only if explicitly required and remove the `.DS_Store` line from `.gitignore`. Do not use broad cleanup, reset, or history-rewriting commands.
