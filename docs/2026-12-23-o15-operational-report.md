# O1.5A/O1.5B/O1.6 operational report

**Date:** 23 December 2026  
**Host:** `affiliate-server`  
**Execution state:** recurring preparation accepted with execution closed; no
automation activation, provider call, AI generation, publishing, migration, or
Git mutation was performed.

## O1.5A — production preparation

The preparation bundle is present in `ops/` and is fail-closed. It pins the
accepted backend image and schema, preserves rollback images, validates the
closed execution gates, checks the Redis latch, verifies the existing six-
service topology, and requires a fresh Worker heartbeat after any service
recreation. Its broker accepts only fixed operations over a peer-checked Unix
socket and keeps credentials out of command arguments and operational output.

Offline validation passed all 14 recovery/preparation cases, including API and
Worker timeout, stale heartbeat, bad budget, wrong target, present latch,
missing Compose fields, unexpected containers, partial recreation, and a safe
retry after a failed preparation.

Owner-authenticated direct preparation subsequently completed with exit code
`0`. Its protected postflight path passed the recurring Compose render,
approved image identity, schema, topology, closed-gate, Redis-latch,
runtime-health, operator-state, and effective-settings checks. No preparation
was rerun during final acceptance.

## O1.5B — activation readiness

Current read-only runtime checks passed:

- `/health`: `status=ok`
- `/ready`: database and Redis `up`
- `/worker/health`: `healthy`, heartbeat age 24 seconds at inspection
- `affiliate-backup.timer`: loaded, active, result `success`
- `affiliate-monitor.timer`: loaded, active, result `success`
- `affiliate-monitor.service`: loaded, inactive after its successful oneshot

The owner-authenticated preparation evidence confirms the protected checks:

- approved backend image `affiliate-platform-backend:50abd93408c4ba040f2485991eab4c9eaadf49be` and accepted image identity
- database revision `027`
- exactly one Worker and one Beat; Worker concurrency `1`
- AI budget enabled, one workspace/global request per day, and
  `1,049,088` workspace/global daily reservation tokens
- execution flags false, emergency stop true, recurring bounded mode enabled
- Redis execution latch absent
- workspace policy disabled, activation inactive, execution unavailable
- no unsafe active runs/reservations/queue states and no unresolved Telegram attempts

The current shell cannot independently query the Docker socket without a new
sudo authentication, so the protected evidence above is recorded from the
owner-authenticated exit-0 preparation rather than re-running any operation.

## O1.6 — operational documentation

This report records the current evidence boundary and preserves the rule that
historical H11/closed-deployment evidence is not fresh production evidence.
The automation execution state remains disabled by repository and production
policy defaults. The two-day intensive pilot remains proposed, not active.

## Security and cost

No credentials or tokens were printed, committed, or stored in frontend state.
No provider, AI, Telegram, Facebook, database migration, or automation call was
made. Incremental cost is `$0`.

## Remaining blockers

1. Account-specific provider quota/billing safeguards and encrypted off-disk
   backup retention remain previously documented external verification items.
2. No activation approval exists; the Redis latch and all activation gates must
   remain closed.
