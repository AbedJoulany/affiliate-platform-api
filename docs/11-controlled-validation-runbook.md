# Phase 11.2A — Controlled Validation Runbook (Historical)

**Status:** Historical runbook. The connected non-live validation was later
recorded in `records/phase-11-2b-validation-record.md`; live-provider checks and
deployment evidence were handled by later Phase 11 records.

**Baseline:** `e366c8ffa724e7fc67726d126b8c23e776ab4bed`<br>
**Preparation-time Alembic source head:** `023` (current main is `024`)<br>
**Execution gate:** closed; `WORKSPACE_ACTIVATION_IMPLEMENTED = False`

This runbook is for supervised validation only. It does not authorize live
provider calls, publishing, worker execution, scheduler activation, database
migrations against an application database, or unattended automation.

## 1. Test isolation

Use a disposable workspace containing:

- One active owner and one global administrator.
- One ordinary member and, where needed, an inactive owner.
- Synthetic products with valid affiliate URLs and products intentionally
  missing affiliate URLs.
- Disposable PostgreSQL and Redis resources created for the validation run.
- A private Telegram test destination and a test Facebook Page only for the
  separately authorized live-provider checklist.
- Synthetic content clearly marked as test content.

Record resource identifiers, not credentials. Store credentials only in the
approved secret mechanism and revoke them after testing.

The test database must be created from the reviewed application image and
migrated only if a disposable database is being validated. Do not point any
test at an application or production database.

## 2. Controlled non-live workflow

Run the following with provider boundaries mocked or disabled:

1. Authenticate as the owner and select the isolated workspace.
2. Run the existing bounded discovery preview.
3. Apply recommendation filters and verify deterministic ordering and
   explainable selection.
4. Generate content through the existing AI preview path using the approved
   mock provider boundary.
5. Verify affiliate CTA behavior: a valid `affiliate_url` is preserved;
   `product_url` is never silently substituted.
6. Prepare Queue items through the existing Queue preparation path.
7. Verify duplicate prevention, workspace isolation, budget admission,
   reservation retention, and read-only operational summaries.
8. Exercise mocked publishing outcomes, including safe retry and ambiguous
   outcomes. Do not invoke Telegram or Facebook.
9. Inspect Dashboard and Operations views for run status, counts, failures,
   budget state, uncertain reservations, publishing attention, worker/event
   health, and unavailable values.
10. Repeat selected read requests and confirm no duplicate mutation,
    provider, Queue, Celery, or scheduler side effects occur.

Expected outcomes:

- Missing affiliate URLs fail closed for unattended preparation.
- Budget limits reject requests before provider submission.
- Uncertain AI reservations remain retained and are not retried or released.
- Unresolved Telegram attempts remain blocked and read-only.
- Queued, published, failed, and unavailable values remain distinct.
- Cross-workspace identifiers disclose no operational data.
- The execution gate remains closed throughout.

## 3. API and UI checkpoints

Capture sanitized request/response references for:

- Authentication and workspace selection.
- Discovery and recommendation preview.
- AI generation preview and usage accounting.
- Queue preparation and item detail.
- Dashboard observability summary.
- Automation Operations reservation, run, and audit reads.
- Mocked release/review and ambiguous-outcome handling where applicable.

For each checkpoint verify authorization for owner, administrator, member, and
missing-workspace cases. Confirm loading, empty, unavailable, conflict, and
error states in the UI, including Arabic RTL and desktop/mobile layouts.

## 4. Separate live-provider checklist

This checklist requires explicit approval immediately before execution and is
performed one provider at a time:

### AliExpress

- Client-owned credentials with the required discovery permissions.
- Bounded request count and a disposable/test catalog scope.
- Successful discovery response and controlled rate-limit/error behavior.
- No credential or signed request data in logs or artifacts.

### OpenAI or Gemini

- A separately approved API account and model allowlist.
- Provider billing alerts and a maximum planned allocation of `$10`.
- One supervised generation using synthetic content.
- Trusted usage recorded; no live retry experiment.
- Stop on malformed, ambiguous, unexpected, or over-budget responses.

### Telegram

- Bot permission to post to a private test channel.
- One supervised test message with synthetic content and a valid affiliate URL.
- Verify persisted attempt state and destination receipt.
- Do not deliberately induce a live ambiguous failure.
- Any unresolved `started` attempt remains blocked; do not retry or release it.

### Facebook

- A test Page and server-side Page Access Token with only required permissions.
- One supervised text or image post using synthetic content.
- Verify Page ownership, destination, receipt, and persisted attempt state.
- Ambiguous outcomes require operator inspection and explicit confirmation;
  never automatic retry.

Live validation proves only the specific provider, destination, content type,
and permission set tested. It does not establish exactly-once delivery or
general provider permission readiness.

## 5. Recovery and release procedures

Before any controlled run, document:

- Database backup target and restore owner.
- Application image and configuration version.
- Rollback image and reviewed Alembic procedure.
- Worker and scheduler stop commands, without executing them as part of this
  documentation task.
- Emergency stop owner and escalation path.
- Provider credential revocation procedure.

If a transaction, Redis, worker, or provider boundary fails, stop the run,
preserve sanitized evidence, prevent retries of ambiguous requests, and obtain
operator review. Restore only disposable resources during validation.

## 6. Affiliate and compliance checks

For every test item verify:

- The affiliate URL belongs to the intended affiliate configuration.
- The CTA does not use an ordinary product URL as a substitute.
- Provider destination and content rules are satisfied.
- Test content is clearly non-production.
- No personal data, credentials, raw provider payloads, or sensitive errors
  appear in logs, screenshots, or reports.

## 7. Cost controls

Planning limits:

| Category | Target | Enforcement status |
| --- | ---: | --- |
| Infrastructure | `$30/month` | Planning target; provider billing dependent |
| AI validation | `$10` | Planned allocation; must be backed by provider billing controls |
| Domain/backups | `$10` | Planning target; not enforced by the application |
| Contingency | `$10` | Reserve only |
| Total initial target | `$60` | Below the `$100` planning ceiling |

The application’s request/token budgets are not monetary spending caps. Provider
billing alerts, account limits, and manual stop procedures are required; the
application cannot reliably enforce the total-dollar ceiling by itself.

No infrastructure purchase or paid provider usage is authorized by this
runbook.

## 8. Cleanup

After each run:

1. Stop test clients and any explicitly approved disposable services.
2. Delete only synthetic database rows and resources created for the run.
3. Revoke temporary provider credentials or remove test destinations.
4. Confirm no Queue, Celery, scheduler, or provider process remains active.
5. Retain sanitized evidence and the validation record; remove secrets and raw
   provider payloads.

## 9. Pass/fail and stop conditions

Mark a checkpoint **pass** only when its evidence was actually executed and
reviewed. Mark it **not run** when authorization, credentials, or environment
were unavailable. Never infer live-provider success from mocked CI.

Stop immediately for:

- Cross-workspace data exposure.
- Affiliate URL substitution or attribution ambiguity.
- Budget over-admission or double accounting.
- Duplicate provider submission risk.
- Any uncertain request treated as safe to retry.
- Credential, token, or sensitive-payload exposure.
- Unapproved worker, scheduler, Queue, publishing, or activation activity.
- Cost control failure or unexpected provider billing.

## 10. Validation record template

```text
Validation run ID:
Baseline / image:
Date (UTC):
Workspace identifier:
Reviewer:

Checkpoint | Layer | Evidence reference | Status (pass/fail/not run) | Notes
-----------|-------|-------------------|---------------------------|------
Discovery |       |                   |                           |
Recommendation |   |                   |                           |
AI preview and accounting | |            |                           |
Queue preparation |   |                   |                           |
Mocked publishing safety | |            |                           |
Dashboard / operations visibility | |    |                           |
Authorization and isolation | |           |                           |
Affiliate URL integrity | |              |                           |
Backup / restore rehearsal | |           |                           |
Live AliExpress check | |                |                           |
Live AI check | |                       |                           |
Live Telegram check | |                 |                           |
Live Facebook check | |                 |                           |

Provider credentials approved by:
Cleanup completed by:
Open incidents or limitations:
Reviewer approval:
Approval date:
```

The reviewer must complete and approve the record; this document does not
sign on behalf of any operator.

## 11. Required inputs before execution

- Approval to execute the controlled non-live checklist.
- Disposable environment details and cleanup owner.
- Named reviewer and incident contact.
- Explicit decision on whether to perform any live-provider checks.
- Provider credentials and permissions supplied through the approved secret
  channel, never in chat or documentation.
- Confirmed billing alerts and manual spending limits.
- Backup/restore and emergency-stop owners.

## 12. First controlled validation

The first execution should be the non-live, disposable workflow in Section 2,
followed by authorization, budget, affiliate-URL, duplicate-prevention, and
observability checkpoints. Live provider testing should remain a separate,
later approval after the non-live record is complete.
