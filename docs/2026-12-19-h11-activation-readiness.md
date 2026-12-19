# H11 operational acceptance and activation readiness

**Date:** 19 December 2026
**Verdict:** `H11_ACTIVATION_READINESS=PASS`

The accepted deployment remains intact. H11 preparation and operational
acceptance passed, including monitoring and administrator-alert evidence. This
document preserves the former seven-day pilot proposal as historical context;
the owner has now proposed a two-day intensive pilot with multiple daily
publications. Neither pilot is active. This document does not authorize
activation, provider generation, Telegram delivery, or clearing the emergency
stop.

## Confirmed current state

- The saved automation policy is revision 2, disabled, daily at 18:00 in
  `Asia/Jerusalem`, with a 120-minute recovery window, one product, one post,
  Gemini, short Arabic content, and an eligible active Telegram destination.
- The host has one Telegram channel. It is the marketing destination. The
  administrator alert bot and private chat are configured separately from it.
- The deployed runtime has one Worker and one Beat, `AI_MAX_ATTEMPTS=1`,
  `ALIEXPRESS_MAX_RETRIES=0`, `TELEGRAM_MAX_RETRIES=0`, and the execution gate
  and emergency stop remain closed.
- Durable AI budget enforcement is enabled with one workspace request, one
  global request, a 512-token output cap, and 1,049,088-token workspace/global
  reservations. No AI reservations, runs, or publishing attempts exist.

## Gemini provider evidence

The deployed effective model is now `gemini-3.5-flash-lite`. The source has
verified token bounds for that identifier, with a 1,048,576 input-token bound
and a 65,536 output-token bound.

Google documents Free Tier access as model- and project-dependent. Rate limits
are project-scoped and use RPM, TPM, and RPD dimensions. Current project tier,
free-tier eligibility, active quota values, remaining quota, billing account,
and spend-cap settings cannot be established from this host without an
account-specific AI Studio or Cloud Console inspection. No Gemini generation
request was made. The owner waived AliExpress free-quota verification, so that
cost assumption remains explicitly unverified.

The $0 target is therefore not a provider guarantee. A budget reservation is an
internal admission control and cannot prevent provider billing if billing is
enabled. Google also documents project spend caps as experimental and subject
to processing latency. They require owner-side billing-console verification.

## Prepared AI budget

The earlier proposed reservation limit of `1,049,600` tokens was calculated as
the verified model input bound of `1,048,576` plus a `1,024`-token output cap.
It is a conservative admission reservation, not an estimate of normal usage,
and it does not represent a dollar limit. The approved short Arabic Telegram
profile targets 60–120 words. A `512`-token output cap is sufficient for that
profile with practical margin because the affiliate CTA is attached as a
separate Telegram button and the content validator permits up to 3,000
characters. The exact reservation for that cap is `1,049,088` tokens. The
saved production policy is now `short`, targeting 60–120 words. The owner
approved a `512`-token output cap.

The applied activation values are:

```text
GEMINI_MODEL=gemini-3.5-flash-lite
AUTOMATION_AI_BUDGET_ENABLED=true
AUTOMATION_AI_WORKSPACE_DAILY_REQUEST_LIMIT=1
AUTOMATION_AI_GLOBAL_DAILY_REQUEST_LIMIT=1
AUTOMATION_AI_WORKSPACE_DAILY_TOKEN_LIMIT=1049088
AUTOMATION_AI_GLOBAL_DAILY_TOKEN_LIMIT=1049088
AUTOMATION_AI_MAX_OUTPUT_TOKENS=512
```

The request limits enforce one reservation per workspace and globally per UTC
day. The token limits cover the source's conservative input bound plus the
applied 512-token output cap. Account-specific quota and billing safeguards
remain independently unverified.

## Independent administrator alerts

The local monitor is installed and has passed its scheduled acceptance. It
records local health, backup, disk, memory, CPU, and temperature failures. It
cannot detect a host that is completely offline.

The separate private Telegram administrator destination is configured and the
single owner-approved delivery test passed. The marketing channel was not
used. The alert payload contains only service code, UTC time, failure class,
and recovery state.

The separate alert bot credential file was verified as owned by `abedallahj`
with mode `0600`. Telegram `getMe` verified the alert bot, and an in-process
comparison verified that its token and bot identity differ from the marketing
bot. No token was printed or logged. The systemd alert timer now loads that
credential through `LoadCredential`, keeps an empty root-owned `0600` chat-id
file until the owner supplies it, and remains non-sending while the chat ID is
The first read-only `getUpdates` call returned three private updates. The
selected destination was verified as a private chat whose sender ID matched
the chat ID. The chat ID is installed in a root-owned `0600` file.

The prepared alert design uses a separate bot token and chat identifier, an
explicit `ADMIN_ALERT_ENABLED=false` default, a 15-minute per-failure cooldown,
and a persisted alert fingerprint. A recovery notice is emitted once after a
matching failure clears. The alert path is separate from QueueService,
TelegramPublishingService, marketing channel IDs, publication counters, and
automation retry decorators. It must never call the marketing publisher or
change a marketing publish attempt. It must use an allowlisted private chat ID,
redact all credentials and response bodies, and suppress duplicate state
transitions rather than retrying an uncertain alert delivery.

## H11 procedure after approval

1. Owner verifies the Gemini model and project in AI Studio, confirms the
   current tier and quota dashboard, confirms billing is disabled or an approved
   hard spend boundary exists, and supplies the separate alert destination.
2. Operator records a preflight snapshot without secrets. It must show the
   policy revision, closed emergency stop, absent Redis latch, one Worker, one
   Beat, zero pending automation runs, zero reservations, and zero publishing
   attempts.
3. Owner explicitly authorizes one H11 cycle. The operator enables only the
   approved model and budget settings, then uses the existing activation API
   with the policy revision guard. No retry, replay, or manual provider call is
   allowed.
4. The operator watches discovery, recommendation, content admission, queue,
   and publish-attempt evidence. A missing affiliate URL, model/quota failure,
   budget rejection, ambiguous Telegram result, or stale heartbeat fails closed.
5. The operator records the durable run, reservation settlement, queue item,
   provider attempt, final status, and monitoring sample. The operator does not
   resend an uncertain Telegram attempt.
6. The owner decides whether to continue the supervised pilot. Activation stays
   closed unless that decision is explicit.

## Historical seven-day supervised pilot proposal

Each day requires one scheduled slot at 18:00 Asia/Jerusalem and a single
operator review within the 120-minute recovery window. Record the local slot,
run id, policy revision, discovery count, selected product id, affiliate URL
presence, AI reservation and settlement status, queue id, Telegram attempt
status, and monitoring result. Do not record tokens, credentials, message
content, or provider secrets in the evidence file.

Acceptance requires seven consecutive supervised slots, at most one run and one
publication per local date, one AI reservation per run, zero external retries,
zero uncertain automatic replays, valid affiliate URLs on every candidate sent
to content, no cross-workspace evidence, healthy Worker and Beat heartbeats,
successful local monitoring, and no unexplained provider or billing event.
Any ambiguous delivery, budget mismatch, missing heartbeat, provider charge,
policy drift, or unauthorized retry pauses the pilot and keeps the emergency
stop enabled.

## Current pilot decision

The seven-day proposal is retired. The owner proposes a two-day intensive pilot
with multiple daily publications, but the implementation does not yet provide
pilot-specific expiration, automatic safe closeout, or a complete multi-slot
acceptance contract. See [the current automation roadmap](12-current-state-and-automation-roadmap.md)
for the read-only feasibility assessment. Keep execution disabled until the
required implementation, tests, provider-quota review, and explicit approval
are complete.

## Emergency stop, interruption, and recovery

- To stop, set the emergency stop through the existing operator control and
  verify the Redis execution latch is absent or closed, then verify no new run
  claims occur.
- On a Worker, Beat, database, Redis, provider, or monitor failure, do not
  restart the business task or retry a provider request automatically. Preserve
  the durable run, reservation, queue, and publish-attempt records.
- Treat an uncertain Telegram result as requiring operator resolution. Do not
  release its accounting or resubmit it automatically.
- Reuse the accepted backup and isolated-restore procedure for recovery. No
  production restore, destructive cleanup, migration, or rollback is part of
  H11 without separate owner approval.
- Resume only after the owner reviews the failure evidence and explicitly
  authorizes the next supervised cycle.

## Required owner actions

1. Keep account-specific Gemini quota and billing safeguards under owner
   observation. They remain independently unverified and are not represented
   as a zero-cost guarantee.
2. Explicitly authorize H11 execution. Seven-day pilot continuation is a
   separate decision after the first cycle.
