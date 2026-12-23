# Archived Documentation

Current documentation authorities:

- [`PROJECT_STATUS.md`](../PROJECT_STATUS.md) — current project status.
- [`OPERATIONS.md`](../OPERATIONS.md) — current operational procedures.
- [`PROJECT_AUDIT.md`](../PROJECT_AUDIT.md) — audit findings and cleanup plan.

Archived documents preserve historical decisions and evidence. They are not
current runtime or operational authorities unless a current document links to
them for a specific historical record.

On **2026-07-29**, root-level `ARCHITECTURE.md` and `HANDOFF.md` were consolidated into the standard `01`–`10` documentation suite under `/docs`.

Content migration map:

| Legacy file | Primary destination |
| --- | --- |
| `ARCHITECTURE.md` | `01-project-overview.md`, `02-frontend-architecture.md`, `10-production-readiness.md` |
| `HANDOFF.md` | `01-project-overview.md`, `06-api-integration.md`, `08-implementation-roadmap.md`, `10-production-readiness.md` |

Do not recreate standalone architecture/handoff files — update the numbered suite instead.

---

On **2026-07-29**, the `docs/planning/publishing-reliability-status-truth-roadmap.md` milestone proposal was reviewed, approved, and merged into `08-implementation-roadmap.md` §3 (replacing the Phase A/B/C ordering with `A.1 → A.2 → B → C' → D → E`). The original proposal is archived here as [`publishing-reliability-status-truth-roadmap.md`](./publishing-reliability-status-truth-roadmap.md) for historical reference only — `08-implementation-roadmap.md` is the source of truth for this milestone going forward.

## C1 relocation register

| Original path | New path | Reason | Status |
| --- | --- | --- | --- |
| `docs/backend/queue-publish-attempt-design.md` | `docs/archive/completed-phases/queue-publish-attempt-design.md` | Historical Phase A.1 design; no repository-wide references; current contract is documented elsewhere | Archived and retained |
| `docs/planning/phase-e-platform-expansion-design.md` | `docs/archive/future-proposals/phase-e-platform-expansion-design.md` | Inactive V2/future proposal; no repository-wide references; owner deferred future roadmap | Archived and retained |

Other planning, validation, deployment, API, and architecture documents remain
in place because repository documentation, tests, CI, or operational records
reference them, or because they remain useful current references.
