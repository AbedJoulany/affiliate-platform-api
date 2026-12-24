# H12 production daily automation activation

**Date:** 23 December 2026  
**Status:** activation pending protected gate execution; automation remains safely closed.

## H12.1 activation

`H12_1_ACTIVATION=PENDING_PRIVILEGED_GATE_EXECUTION`.

The deployed policy remains revision 2, disabled, with inactive durable
activation and `execution_available=false`. The approved destination is the
active, ready Telegram channel `P4U`. The activation order is:

1. Confirm the unchanged policy, healthy Worker/Beat, closed gates, and absent
   Redis latch.
2. Enable the saved policy through the existing automation configuration API.
3. Record durable workspace activation with the existing activation endpoint
   and revision guard.
4. Recreate the existing API/Worker/Beat services with the approved bounded
   runtime gates: execution enabled, workspace activation enabled, emergency
   stop still enabled, recurring mode enabled, and all approved limits intact.
5. Set the existing Redis execution latch and verify its value.
6. Disable the emergency stop only after all preceding checks pass, then verify
   the full runtime state.

The protected Compose/Redis transition could not be run from this session
without a new owner `sudo` authentication. No partial activation was performed.

At inspection time, local time was 23:46 Asia/Jerusalem. The 18:00 slot for
23 December is outside the 120-minute recovery window, so enabling the system
now would not catch up that publication; the next eligible slot is
**24 December 2026 at 18:00 Asia/Jerusalem**.

## H12.2 manual control

The website supports saving/disabling the workspace policy and recording or
disabling durable workspace activation. Disabling the policy prevents new
scheduled claims. The website does not manage the server execution gates,
emergency stop, or Redis latch; those remain protected server-level controls.
Already-started external provider requests are not cancelled by a stop. An
uncertain Telegram result remains blocked for explicit operator resolution and
is never automatically retried.

## H12.3 first scheduled execution

`PENDING_SCHEDULE`. No live run was forced and no provider, AI, or publishing
call was made. First-run evidence will require discovery/selection,
affiliate-URL continuity, Arabic content, reservation settlement, Telegram
attempt, duplicate prevention, completion, and available provider-cost data.

## H12.4 operational acceptance

Read-only checks passed: API health, database/Redis readiness, Worker
heartbeat, operator-state safety, backup timer, and monitoring timer. Current
policy values are daily 18:00 Asia/Jerusalem, one product, one post, Arabic
short Gemini content, one daily publication, and the approved P4U destination.

Remaining risks are deferred encrypted off-disk backup and independent
provider quota/billing verification. The $0 target remains an operating
constraint, not a provider guarantee.
