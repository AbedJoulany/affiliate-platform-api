"""Run only the bounded automation dispatch task on Celery Beat."""

import os

from celery.apps.beat import Beat

from app.worker.celery_app import celery_app

celery_app.conf.beat_schedule = {
    "protected-bounded-dispatch": {
        "task": "app.worker.tasks.automation.dispatch_due_automations",
        "schedule": 1.0,
    }
}
Beat(
    app=celery_app,
    loglevel="INFO",
    pidfile=None,
    schedule=os.environ.get("CELERY_BEAT_SCHEDULE_FILE", "/tmp/protected-live-beat"),
    max_interval=0.5,
).run()
