# Closed deployment acceptance · 19 December 2026

The maintenance checkout was detached at `c2ec3e1`. The host used staged
source `50abd93408c4ba040f2485991eab4c9eaadf49be`. API, Worker and Beat
shared Docker image ID
`sha256:64ae1712ac50d37a06b745b91403ccdf3ee831304f54b162ab9498b91fec8a92`.
No build or migration ran. The three rollback tags matched the recorded IDs.

## Service evidence

The Worker was on the rollback image and Beat was stopped. HTTP 503 had a
null heartbeat. Both deployment paths required that heartbeat before
starting its scheduler. After checking empty active, reserved and scheduled
task lists, maintenance replaced the Worker once and started the existing
Beat. The first fresh heartbeat arrived at 13:59:27 UTC. Both deployment
scripts now use bounded Celery ping before Beat and require a timestamp
from the new startup window afterward. The ping check consumes all output
to avoid an early pipe close under pipefail.

The frontend root, API health, readiness and Worker health returned 200.
Docker reported healthy PostgreSQL and Redis. One Worker ran at concurrency
one with one Beat. Storage matched the recorded mounts. All three backend
containers resolved the same Redis and used broker DB 0. The execution
latch was absent. Both execution flags, recurring mode and AI budgeting
were off. Emergency stop was on.

## Disabled policy

The sole workspace timezone changed from UTC to Asia/Jerusalem. Revision 1
passed the deployed bounded policy check with the active default Telegram
channel, daily 18:00, one selection, one post, Gemini and Arabic. Existing
workspace content defaults supplied tone, type and length. Runtime settings
showed 120 minutes of recovery, one discovery request, page size 20, one AI
attempt and zero AliExpress and Telegram retries. Deployed source contains
seven-day published-product checks. The live workspace and destination
execution selectors remain unset. No activation or pilot took place.

## Recovery and monitoring

The existing pre-deployment dump checksum matched. A separate local
post-policy dump was checksummed and restored to network-isolated temporary
storage on the recorded PostgreSQL image. Schema 027, index and foreign key
validation, expected relationships and workspace integrity checks passed.

The three installed monitor artifacts matched the reviewed hashes. Dynamic
users could not query systemd backup state on this host. A companion
oneshot reads only backup unit properties into a root-owned runtime file.
The monitor drop-in uses sample.py to reject stale or writable status and
supply those properties to the original check. The dynamic monitor retains
its private state and the initial failure record. The reader uses nobody
with no capabilities and Unix sockets only. systemd-analyze warns about
this shared identity. No account or permission grant was added.

Independent notification delivery, encrypted off-disk recovery and provider
billing or overage controls remain unverified. Live delivery, external retry
behavior and the supervised pilot require separate acceptance.

## Scheduled acceptance and checks

The timer recorded three consecutive successes at 16:05:44, 16:10:50 and
16:15:52 Jerusalem time. The last sample reported no issues, 4.2% CPU,
30.5% memory use, 91.8% disk free and 49 °C. Private directory and sample
modes were 0700 and 0600.

The following checks passed during maintenance.

```bash
(cd /home/abedallahj/affiliate-readiness && runuser -u abedallahj -- /usr/bin/python3.12 -ISB test_monitor.py)
bash -n ops/deploy-worker-beat.sh
bash -n ops/direct-final-deployment.sh
python3 /var/lib/affiliate-direct-deployment/accept-closed.py
systemctl is-enabled affiliate-monitor.timer affiliate-backup.timer
systemctl is-active affiliate-monitor.timer affiliate-backup.timer
git diff --check
```

All three monitor tests passed. Both scripts' readiness functions passed
against the running services and rejected a simulated stale heartbeat.
Full deployment scripts were not rerun. The production image lacked pytest.
