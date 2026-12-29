# 2026-12-29 MP.4C / MP.4D Operational Closeout

## Verified production results

- Approved release `1c3978860432b4ff9af160dbace0d76e03183134` deployed.
- Database migration `027 -> 028` completed; live Alembic revision is `028`.
- API and frontend images were built from the approved release and are healthy/reachable.
- API `/health` and `/ready` returned `200`; the frontend root was reachable.
- The deployment backup and isolated restore completed successfully.
- Redis database `0` was verified and the execution latch returned `0` (absent).
- Beat remains stopped and the scheduler count is `0`.
- The approved API and frontend rollback references still resolve to the preserved
  pre-deployment image IDs.
- The existing Celery Worker was started without recreation, rebuild, or pull; it
  is running with zero restarts and responds to a bounded Celery control-plane
  ping. Beat remains stopped and no scheduler is running.

## Deployment contract correction

The immutable release defines the `migrate` service under the Compose `migration`
profile, while the approved source helper enabled only `automation`. The source
correction adds the existing `migration` profile and has a focused regression
assertion. The protected production tool remains at its approved checksum; it
was not changed after deployment. Linux `bash -n` validation of the corrected
source passed using a temporary transferred copy, and the focused Python safety
tests passed. Creating a feature branch/draft PR is currently blocked by the
managed checkout's inability to create `.git/refs` lock files.

## Monitoring status

The state-aware monitor is installed under protected root-owned paths and the
effective systemd service completed successfully. Its sanitized state contains
no issues, and both `affiliate-monitor.timer` and `affiliate-backup.timer` are
active. The pre-existing `nobody` systemd warning remains a warning only and
was not changed. Monitoring is `PASS` for the intentionally closed baseline;
Beat was not started.

## MP.4D preparation

Migration 028 created the pilot tables. The accepted evidence records zero pilots
and zero slots, so the pilot is inactive. Database constraints verify the approved
six-slot, three-publications-per-day, six-total-publications, Asia/Jerusalem,
token-ceiling, uniqueness, and fail-closed status contract. Provider configuration
was not used to claim quota or billing eligibility; that eligibility remains
`UNVERIFIED` without a provider call. No provider calls or publication occurred.

## UI acceptance

The production UI was reachable through a temporary SSH loopback tunnel and
redirected to the login page. No authenticated browser session or credentials
were available to this execution, so authenticated UI acceptance remains
`BLOCKED_OWNER_AUTH` rather than being reported as passed.

## Authorization and limitations

The temporary root-equivalent sudo authorization was used only for the bounded
closeout checks and was revoked at closeout; a fresh SSH verification then
required authentication again. No permanent sudo membership or SSH policy was
changed.

`OFFHOST_BACKUP=DEFERRED_BY_OWNER` remains in force. No automation or pilot was
activated, and no external provider activity occurred. Deployment and migration
are complete; no repeat deployment or migration is authorized by this record.
