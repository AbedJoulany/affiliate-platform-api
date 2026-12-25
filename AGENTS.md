# AGENTS.md — Product A MVP / Codex Instructions

## Mission and authority

Build **Product A: Affiliate Marketing Assistant MVP**. This is a practical end-to-end product, **not a SaaS or affiliate-network marketplace**. Read `docs/product-a-mvp-roadmap.md` for scope, milestones, and acceptance criteria. Inspect the code before making technical claims: the roadmap is a **plan**, not evidence of implemented behavior.

Desired manual flow: `Discover → Filter → Evaluate → Recommend → Select → Generate → Review/Edit → Queue → Schedule → Publish → Measure`.

Later automation reuses existing services: `Discovery → Recommendation → AIContentService → QueueService → existing Scheduler → existing Publisher`. It must not create a parallel publishing pipeline.

## Current baseline and status

- Read [`docs/PROJECT_STATUS.md`](docs/PROJECT_STATUS.md) and the relevant roadmap before making current-state claims.
- Use [`docs/OPERATIONS.md`](docs/OPERATIONS.md) for current operational procedures and [`docs/PROJECT_AUDIT.md`](docs/PROJECT_AUDIT.md) for repository audit findings. Documents under `docs/archive/` and historical planning records are evidence, not current operational authority.
- Accepted production deployment baseline: `50abd93408c4ba040f2485991eab4c9eaadf49be`; this isolated development checkout references `v1.0.0-mvp` at `e3b8bcdf36aef4d94f5446be161851a0198520c5`; Alembic source head is `027`.
- Current repository source baseline: verify `main` and `origin/main` before each task. At the Phase 2 organization change, both resolve to `af728a17086d28ee68c2b0b35bdb6c8bf383b9cf`; this is a source baseline, not production evidence.
- Closed Ubuntu deployment evidence and H11 operational acceptance are preserved in `docs/2026-12-19-closed-deployment.md` and `docs/2026-12-19-h11-activation-readiness.md`. Do not treat them as evidence that a future pilot is active.
- **Phase 0 is partially verified:** manual Telegram publishing, image/affiliate-link delivery, and scheduling were operator-verified; controlled live failure/retry verification remains pending.
- Phase 3A Page connection, Phase 3B Facebook publishing backend, Phase 3C.1 frontend destination selection, Phase 3C.2 Queue Display & Safe Ambiguous Retry, Phase 3C.3 publishing safety/live validation, Phase 4 Operational Dashboard, Phase 5B/5C Automation Configuration, Phase 6B discovery, Phase 7B content preview, Phase 8B Queue preparation, Phase 8C.3 disabled orchestration, Phase 9B.4 AI usage accounting, Phase 9B.5.1 read APIs, Phase 9B.5.2 safe operator actions/audit, Phase 9B.5.3 operations frontend, Phase 9B.5.4 integrated validation/closeout, Phase 9C.2 Telegram duplicate-submission protection, Phase 10 observability, Phase 11 controlled validation, Phase 11.4 supervised deployment hardening, and Phase 12.1B/12.1C.2 frontend workflow work are implemented and merged. Phase 12.1E accessibility closeout and Phase 12.4 revenue attribution remain deferred.
- Facebook uses manual Page ID + Page Access Token connection for this MVP. OAuth and Facebook Login are deferred.
- Controlled live Facebook text, image, and scheduled publishing were operator-verified before PR #15; do not treat mocked tests or CI as live provider evidence. Strict exactly-once delivery is not claimed.
- Phase 9B.4 adds durable AI usage reservations and request/token budget admission for internal orchestration. It is not a USD spending cap and does not provide operator reservation APIs or audit history. Uncertain submissions retain reservations and are not automatically retried or reconciled.
- Phase 9B.5.1 is read-only. Phase 9B.5.2 safe operator actions and audit are merged in migration `023`; Phase 9B.5.3 frontend operations, Phase 9B.5.4 integrated validation, Phase 10 observability, Phase 11 controlled validation, Phase 11.4 deployment hardening, H11 acceptance, and durable evidence/recovery are merged. Unresolved Telegram attempts remain protected by the existing operator-resolution evidence workflow; no automatic retry, release, or resubmission is allowed. `WORKSPACE_ACTIVATION_IMPLEMENTED` remains false by repository default; the execution gate and Redis latch remain closed. Workspace preferences do not authorize unattended execution.
- Main Alembic source head is `027`; historical migrations `001–026` are protected.
- Phase 9B.5.2 operator actions use PostgreSQL row locks and composite workspace/reservation foreign keys; release is only valid before durable submission, review preserves uncertain accounting, and the MVP audit table records successful actions only. `RESTRICT` relationships preserve referenced operational history.
- Before beginning work, check the actual branch, HEAD, working tree, migrations, and tests. Do not assume this status note is forever current.

### Documentation authority

- `README.md` is the repository entry point and navigation map.
- `docs/PROJECT_STATUS.md` is the single current status authority.
- `docs/OPERATIONS.md` is the current operational-procedure authority.
- `docs/PROJECT_AUDIT.md` records findings, cleanup stages, and evidence limits.
- `docs/12-current-state-and-automation-roadmap.md` contains automation dependency detail.
- `docs/product-a-mvp-roadmap.md` contains the Product A feature roadmap and acceptance history.
- Dated reports, `docs/records/`, `docs/planning/`, and `docs/archive/` preserve evidence or historical proposals; they do not override current status.

Use the evidence vocabulary `IMPLEMENTED`, `CI VERIFIED`, `CONTROLLED VERIFIED`,
`PREVIOUSLY ACCEPTED`, `UNVERIFIED`, `DEVELOPMENT REQUIRED`, `PROPOSED`, and
`DEFERRED`. Do not convert a roadmap statement into a production claim.

## Non-negotiable scope

- Preserve Product A and existing Discovery/AliExpress, Products, AI Studio, Queue, scheduling, Telegram Channels, Dashboard, Workspace, auth/refresh, Redis/Celery, and SSE functionality.
- Preserve `Product.affiliate_url` and `Product.commission_rate` and their Product A semantics.
- **Never silently substitute `product_url` for `affiliate_url`** as a marketing CTA. A manual post may omit a CTA when no affiliate URL is available; unattended automation should skip products lacking a valid affiliate URL unless explicitly approved otherwise.
- **Do not reintroduce Product B**: affiliate network marketplace, campaigns/conversions/click tracking, Product B analytics, or `AFFILIATE`/`ADVERTISER` roles.
- Do not add SaaS subscriptions, billing, plans, advanced analytics, ML recommendation, AI agents, additional social networks, or unrelated features without explicit approval.
- Keep workspace authorization and tenant isolation intact.

## Architecture and database safety

- Prefer existing FastAPI API/service/repository/schema layers and Next.js feature structure. Reuse established patterns rather than broad refactors.
- Preserve the existing queue, scheduler, publish-attempt history, retry/idempotency behavior, and provider-specific publisher integration.
- **Never modify historical Alembic migrations `001–022`**. Add a later migration only when a real schema change requires one; include upgrade/downgrade and verify compatibility.
- Do not alter existing catalog product score semantics accidentally. For Recommendation Engine, prefer a separate deterministic and explainable recommendation score, with defined normalization, missing-data policy, stable tie-breakers, and tests.
- Treat credentials and tokens as secrets: never print, commit, or put them in frontend storage unless existing approved flows require it. Facebook page tokens (when implemented) must be handled server-side.
- Do not make live AI or publishing requests during ordinary development or tests unless explicitly authorized. Never activate unattended automation without explicit approval, and obtain explicit approval before merging any PR.
- Provider-aware Queue, existing SSE/polling fallback, Celery scheduling, and publish-attempt history must remain compatible.
- An ambiguous Facebook attempt requires operator inspection and explicit confirmation before retry; it must never be retried automatically.
- Automation must reuse Discovery, Recommendation, AIContentService, QueueService, the existing Scheduler, and the existing Publisher. Unattended automation must fail closed when a valid affiliate URL is missing.
- Phase 5B Automation Configuration stores workspace policy intent only. `enabled` is not execution authorization; `execution_available` is server-controlled and remains false until a later explicitly activated execution phase. GET/PATCH policy operations must not invoke discovery, AI, Queue, Celery, or provider APIs.
- The owner replaced the proposed seven-day pilot with a proposed two-day intensive pilot with multiple daily publications. It is not activated. Pilot-specific expiry/closeout and multi-publication run semantics remain DEVELOPMENT REQUIRED.

## Workflow for every task

1. **Inspect**: read relevant code, `AGENTS.md`, roadmap, docs, and tests; check Git status, current branch, `HEAD`, and `origin/main`.
2. **Plan**: state scope, affected files, API/DB impacts, edge cases, and test plan. Flag ambiguities and deviations from the roadmap.
3. **Proceed autonomously** when the user has explicitly authorized the implementation scope. Do not request approval for routine intermediate steps within that scope.
4. **Implement narrowly**: avoid unrelated changes and new dependencies unless justified. Preserve untracked user files, including local tooling metadata such as `.serena/`.
5. **Verify**: run focused tests and broader relevant suites where environment permits. Report exact commands and results; explicitly identify tests that could not run.
6. **Update evidence**: synchronize the authoritative status and relevant roadmap documents when the accepted evidence changes. Preserve historical reports.
7. **Git workflow**: for an authorized change, create a dedicated feature branch from the verified baseline, commit the scoped changes, push the feature branch, and create a draft PR when requested. Never merge into `main`, rebase shared branches, force-push, reset user work, or alter production without explicit owner approval.

### Explicit owner-approval gates

Owner approval remains mandatory for merging into `main`, production deployment or
SSH access, production migrations, live provider/AI/publishing calls, automation
activation or safety-gate changes, credentials/secrets, billing or permissions,
and new product scope. Project backlog maintenance, documentation, branches,
commits, feature-branch pushes, draft PRs, CI monitoring, and fixes within an
approved task may be handled autonomously.

## Phase 0: live Telegram verification gate

Verify with real, authorized credentials and a test channel: login/workspace → default active Telegram channel → AliExpress product with `affiliate_url` → AI generation/edit → queue with image/affiliate CTA → publish now and scheduled publish → actual Telegram delivery → queue status and attempt record → controlled failure → failed state → retry creates a new attempt. Never expose credentials in logs or reports. If live verification cannot run, report it as **pending**, not passed.

## Roadmap Phase 1: Recommendation Engine requirements

- Inspect existing discovery/filter/scoring code before choosing endpoint or component design.
- Filters: keywords, price range, minimum rating/orders/discount, and minimum/maximum commission as supported by actual data.
- Deterministic weighted ranking; suggested **initial** weights: rating 30%, orders 20%, discount 15%, price 10%, commission 25%. Validate normalization and the meaning of price desirability before adopting them.
- Explainable output: score and criterion contributions; explicit missing-value handling and stable tie-breaking.
- Preserve old catalog score behavior and the existing Discovery → AI → Queue handoff.
- Prefer no database migration for initial stateless recommendations; add persistence only when needed and approved.
- Test filters/boundaries, weights, missing values, tie-breaking, Top N, request mapping, UI explanation, and regressions.

## Quality and completion

- Backend: run available lint/type checks and pytest; frontend: typecheck, unit tests, lint/build as relevant; E2E for changed critical flows where supported.
- Mock third-party providers in CI, but keep **live provider verification** as a separate acceptance gate.
- Do not mark a roadmap phase complete without acceptance criteria and evidence. Update `docs/product-a-mvp-roadmap.md` only after verified changes are accepted.
- If environment dependencies are unavailable, do not report tests as passed. Describe the blocker and provide reproducible commands or CI evidence.

## Communication

Respond with concise, concrete implementation plans and results. Distinguish **confirmed facts**, **assumptions**, **proposals**, and **unverified live behavior**. Ask before expanding scope. Default to minimal MVP solutions.

## Documentation maintenance

After each completed implementation or operational phase, update
`docs/PROJECT_STATUS.md`, the relevant roadmap, technical documentation, and
accepted validation evidence in the same PR whenever practical. A phase must
not be declared complete while its authoritative documentation is materially
outdated. Preserve historical reports as historical records and label current
verification limitations explicitly.
