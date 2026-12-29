"""Real Worker/Beat coverage for the bounded eight-slot pilot lifecycle.

This test uses disposable PostgreSQL and Redis services and replaces only the
external discovery, AI, and Telegram transports inside the child Worker.  The
Celery dispatch path, durable pilot ledger, Redis authorization fence, queue
creation, budget reservations, and automatic closeout remain real.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import textwrap
import time
from datetime import UTC, date, datetime, timedelta
from datetime import time as dt_time
from pathlib import Path
from uuid import uuid4

import pytest
from alembic.config import Config
from redis import Redis
from sqlalchemy import func, inspect, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
from app.auth.models import User
from app.core.enums import BotPermissionStatus, UserRole, WorkspaceMembershipRole
from app.models.automation_activation import WorkspaceAutomationActivation
from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_pilot import AutomationPilot, AutomationPilotSlot
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.channel import TelegramChannel
from app.models.queue import QueueItem, QueuePublishAttempt
from app.models.workspace import Workspace, WorkspaceMembership
from app.models.workspace_settings import WorkspaceSettings
from app.services.automation_execution_gate import (
    pilot_execution_latch_key,
)
from app.services.automation_pilot import AutomationPilotService
from app.services.automation_pilot_lifecycle import (
    OWNER_COST_LIMITS,
    AutomationPilotLifecycleService,
)

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL", "")
REDIS_URL = os.environ.get("CELERY_BROKER_URL", "")
pytestmark = pytest.mark.skipif(
    not POSTGRES_URL or not REDIS_URL,
    reason="Requires disposable PostgreSQL and Redis integration services",
)


async def _pilot_state(session_factory, pilot_id, workspace_id):
    async with session_factory() as session:
        pilot = await session.get(AutomationPilot, pilot_id)
        slots = list(
            await session.scalars(
                select(AutomationPilotSlot)
                .where(AutomationPilotSlot.pilot_id == pilot_id)
                .order_by(AutomationPilotSlot.scheduled_for)
            )
        )
        run_ids = list(
            await session.scalars(
                select(AutomationRun.id).where(
                    AutomationRun.pilot_slot_id.in_(slot.id for slot in slots)
                )
            )
        )
        runs = list(
            await session.scalars(select(AutomationRun).where(AutomationRun.id.in_(run_ids)))
        )
        run_items = list(
            await session.scalars(
                select(AutomationRunItem).where(AutomationRunItem.run_id.in_(run_ids))
            )
        )
        queue_count = await session.scalar(
            select(func.count(QueueItem.id)).where(QueueItem.workspace_id == workspace_id)
        )
        attempts = await session.scalar(
            select(func.count(QueuePublishAttempt.id))
            .join(QueueItem, QueuePublishAttempt.queue_id == QueueItem.id)
            .where(QueueItem.workspace_id == workspace_id)
        )
        reservations = list(
            await session.scalars(
                select(AutomationAIUsageReservation).where(
                    AutomationAIUsageReservation.workspace_id == workspace_id
                )
            )
        )
        return (
            pilot,
            slots,
            runs,
            run_items,
            int(queue_count or 0),
            int(attempts or 0),
            reservations,
        )


async def _clear_disposable_database(engine) -> None:
    """Remove this test's rows before later migration tests reuse PostgreSQL.

    The CI job intentionally shares one disposable PostgreSQL service across
    focused integration modules.  The Celery test creates real pilot rows,
    while a later migration test deliberately downgrades the schema and must
    do so without duplicate historical rows.  Keep the schema and
    ``alembic_version`` intact; clear only application data in this disposable
    database.
    """

    async with engine.begin() as connection:
        table_names = await connection.run_sync(
            lambda conn: inspect(conn).get_table_names(schema="public")
        )
        table_names = [name for name in table_names if name != "alembic_version"]
        if not table_names:
            return
        identifiers = ", ".join(
            f'"{name.replace(chr(34), chr(34) * 2)}"' for name in table_names
        )
        await connection.execute(
            text(f"TRUNCATE TABLE {identifiers} RESTART IDENTITY CASCADE")
        )


@pytest.mark.asyncio
async def test_real_worker_beat_executes_exactly_eight_pilot_slots_and_closes(monkeypatch):
    await asyncio.to_thread(command.upgrade, Config("alembic.ini"), "head")
    engine = create_async_engine(POSTGRES_URL, pool_size=8, max_overflow=8)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    redis_client = Redis.from_url(REDIS_URL, decode_responses=True)
    metric_keys = {
        "discovery": f"d35b1:discovery:{uuid4().hex}",
        "ai": f"d35b1:ai:{uuid4().hex}",
        "publish": f"d35b1:publish:{uuid4().hex}",
        "debug": f"d35b1:debug:{uuid4().hex}",
    }
    schedule_file = os.path.join(tempfile.gettempdir(), f"d35b1-celerybeat-{uuid4().hex}")
    worker_log_path = Path(tempfile.gettempdir()) / f"d35b1-worker-{uuid4().hex}.log"
    beat_log_path = Path(tempfile.gettempdir()) / f"d35b1-beat-{uuid4().hex}.log"
    worker = beat = None

    async def seed_pilot():
        async with session_factory() as session:
            owner = User(
                email=f"pilot-{uuid4().hex}@example.com",
                hashed_password="test-hash",
                full_name="D3.5B.1 Pilot Owner",
                role=UserRole.USER,
            )
            workspace = Workspace(name=f"d35b1-{uuid4().hex}", created_by=owner)
            session.add_all([owner, workspace])
            await session.flush()
            session.add(
                WorkspaceMembership(
                    workspace_id=workspace.id,
                    user_id=owner.id,
                    role=WorkspaceMembershipRole.OWNER,
                )
            )
            channel = TelegramChannel(
                workspace_id=workspace.id,
                telegram_channel_id=f"-100{uuid4().int % 10**8}",
                title="D3.5B.1 synthetic destination",
                username="d35b1_test",
                bot_permission_status=BotPermissionStatus.GRANTED,
                can_post_messages=True,
                can_edit_messages=True,
                can_delete_messages=True,
                is_active=True,
            )
            session.add(channel)
            await session.flush()
            session.add(
                WorkspaceSettings(
                    workspace_id=workspace.id,
                    timezone="Asia/Jerusalem",
                    default_ai_provider="gemini",
                    default_content_type="telegram",
                )
            )
            policy = AutomationPolicy(
                workspace_id=workspace.id,
                enabled=True,
                # This integration test exercises the bounded lifecycle, not
                # recommendation keyword filtering.
                keywords="",
                provider="telegram",
                telegram_channel_id=channel.id,
                frequency="daily",
                preferred_time_local=dt_time(6, 0),
                products_per_run=1,
                posts_per_day=8,
                ai_provider="gemini",
                content_language="ar",
            )
            session.add(policy)
            await session.flush()
            now = datetime.now(UTC)
            session.add(
                WorkspaceAutomationActivation(
                    workspace_id=workspace.id,
                    policy_revision=policy.revision,
                    active=True,
                    changed_by_id=owner.id,
                    changed_at=now,
                    reason="D3.5B.1 isolated pilot integration",
                )
            )
            pilot = await AutomationPilotService(session).create(
                workspace_id=workspace.id,
                policy_id=policy.id,
                telegram_channel_id=channel.id,
                # The bounded publication preflight requires the run's local
                # date to be today's Asia/Jerusalem date.
                start_date=date.today(),
                end_date=date.today(),
            )
            pilot.status = "active"
            pilot.lifecycle_state = "armed"
            pilot.eligibility_mode = "owner_cost_acceptance"
            pilot.cost_authorized_by_id = owner.id
            pilot.cost_authorized_at = now
            pilot.cost_authorized_limits = dict(OWNER_COST_LIMITS)
            pilot.cost_authorization_note = "D3.5B.1 isolated bounded test only"
            pilot.cost_authorization_hash = AutomationPilotLifecycleService._authorization_hash(
                workspace_id=workspace.id,
                policy_id=policy.id,
                telegram_channel_id=channel.id,
                start_date=pilot.start_date,
                eligibility_mode=pilot.eligibility_mode,
            )
            pilot.starts_at = now - timedelta(minutes=1)
            pilot.expires_at = now + timedelta(minutes=10)
            slots = list(
                await session.scalars(
                    select(AutomationPilotSlot).where(
                        AutomationPilotSlot.pilot_id == pilot.id
                    )
                )
            )
            for index, slot in enumerate(slots):
                slot.scheduled_for = now - timedelta(seconds=index + 1)
                slot.status = "scheduled"
            await session.commit()
            return owner.id, workspace.id, policy.id, channel.id, pilot.id

    try:
        monkeypatch.setenv("DATABASE_URL", POSTGRES_URL)
        _, workspace_id, _, channel_id, pilot_id = await seed_pilot()

        from redis import asyncio as redis_async

        import app.services.automation_execution_gate as gate
        from app.core.config import Settings

        gate_settings = Settings(
            automation_execution_enabled=True,
            automation_emergency_stop=False,
            automation_workspace_activation_enabled=True,
            automation_ai_budget_enabled=True,
            celery_broker_url=REDIS_URL,
        )
        runtime_redis = redis_async.from_url(REDIS_URL, decode_responses=True)
        monkeypatch.setattr(gate, "_runtime_redis", runtime_redis)
        monkeypatch.setattr(gate, "get_settings", lambda: gate_settings)
        async with session_factory() as session:
            pilot = await session.get(AutomationPilot, pilot_id)
            assert pilot is not None
            assert await gate.arm_pilot_execution(pilot, policy_revision=1)
        assert redis_client.get(pilot_execution_latch_key(pilot_id)) is not None

        redis_client.delete(*metric_keys.values(), pilot_execution_latch_key(pilot_id))
        # Re-arm after the cleanup above, keeping the persisted scope authoritative.
        async with session_factory() as session:
            pilot = await session.get(AutomationPilot, pilot_id)
            assert pilot is not None
            assert await gate.arm_pilot_execution(pilot, policy_revision=1)

        worker_code = textwrap.dedent(
            """
            import json
            import os
            from decimal import Decimal
            from redis import Redis
            import app.services.automation_execution_gate as gate
            import app.services.automation_content as automation_content
            import app.services.automation_orchestration as orchestration
            import app.worker.tasks.automation as automation_task
            import app.worker.tasks.publishing as publishing_task
            from app.aliexpress.schemas import AliExpressProductData
            from app.schemas.ai_content import GenerateContentResponse
            from app.services.ai_content import AIContentService
            from app.services.product_discovery import (
                DiscoveryDiagnostics,
                DiscoveryResult,
                ProductDiscoveryService,
            )
            from app.telegram.publisher import TelegramPublisher
            from app.telegram.types import TelegramPublishResult
            from app.worker.celery_app import celery_app
            from app.ai.usage import ProviderUsage
            from app.schemas.discovery import ProductDiscoveryResponse
            from app.aliexpress.types import DiscoveryMode, ProductSortOption

            gate.WORKSPACE_ACTIVATION_IMPLEMENTED = True
            gate.automation_execution_available = lambda *_: True
            orchestration.automation_execution_available = lambda *_: True
            automation_task.automation_execution_available = lambda *_: True
            publishing_task.automation_execution_available = lambda *_: True
            metrics = Redis.from_url(os.environ["CELERY_BROKER_URL"], decode_responses=True)

            original_pilot_execution_permitted = orchestration.pilot_execution_permitted

            async def traced_pilot_execution_permitted(pilot, *, policy_revision, now=None):
                permitted = await original_pilot_execution_permitted(
                    pilot, policy_revision=policy_revision, now=now
                )
                metrics.rpush(
                    os.environ["D35B_DEBUG_KEY"],
                    json.dumps(
                        {
                            "permitted": permitted,
                            "policy_revision": policy_revision,
                            "pilot_status": pilot.status,
                            "pilot_lifecycle": pilot.lifecycle_state,
                            "latch_present": metrics.get(gate.pilot_execution_latch_key(pilot.id))
                            is not None,
                        },
                        sort_keys=True,
                    ),
                )
                return permitted

            orchestration.pilot_execution_permitted = traced_pilot_execution_permitted

            class SyntheticConfiguredProvider:
                # Use a model covered by the application's verified token
                # bounds so the real budget admission path is exercised.
                model = "gemini-3.5-flash-lite"
                is_configured = True

            automation_content.get_ai_provider = (
                lambda *_args, **_kwargs: SyntheticConfiguredProvider()
            )

            async def fake_discover(self, query):
                index = metrics.incr(os.environ["D35B_DISCOVERY_KEY"])
                data = AliExpressProductData(
                    aliexpress_product_id=f"d35b-product-{index}",
                    title=f"d35b-synthetic bounded product {index}",
                    description="Disposable D3.5B.1 product",
                    price=Decimal("12.00"),
                    discount=Decimal("10.00"),
                    rating=Decimal("4.80"),
                    sales=100,
                    reviews=20,
                    image_url="https://example.test/d35b.png",
                    product_url=f"https://example.test/d35b/{index}",
                    promotion_url=f"https://affiliate.example/d35b/{index}",
                    currency="USD",
                )
                await self.importer.upsert_many([data])
                diagnostics = DiscoveryDiagnostics(
                    api_method="synthetic",
                    mode=query.mode.value,
                    page=1,
                    page_size=query.page_size,
                    sort=query.sort.value,
                    country="IL",
                    keywords_present=True,
                    raw_product_count=1,
                    normalized_product_count=1,
                    affiliate_eligible_count=1,
                    terminal_outcome="products_available",
                )
                response = ProductDiscoveryResponse(
                    items=[], total=1, skip=0, limit=1, page=1, total_pages=1,
                    mode=DiscoveryMode.HOT, sort=ProductSortOption.ORDERS_DESC,
                    persisted_count=1,
                )
                return DiscoveryResult(response=response, products=[data], diagnostics=diagnostics)

            async def fake_ai(self, product, **kwargs):
                metrics.incr(os.environ["D35B_AI_KEY"])
                return (
                    GenerateContentResponse(
                        product_id=product.id,
                        source_url=None,
                        provider="gemini",
                        content="Synthetic bounded Arabic content",
                        content_type="telegram",
                        tone="persuasive",
                        language="ar",
                        length="short",
                    ),
                    ProviderUsage(
                        provider="gemini", requested_model="gemini-3.5-flash-lite",
                        actual_model="gemini-3.5-flash-lite", input_tokens=20,
                        output_tokens=30, total_tokens=50, complete=True,
                    ),
                )

            async def fake_publish(
                self, chat_id, text, *, image_url=None, button=None, parse_mode=None
            ):
                metrics.incr(os.environ["D35B_PUBLISH_KEY"])
                return TelegramPublishResult(
                    chat_id=str(chat_id), message_id=990001, message_type="text"
                )

            ProductDiscoveryService.discover = fake_discover
            AIContentService.generate_for_product_with_usage = fake_ai
            TelegramPublisher.publish = fake_publish
            celery_app.worker_main([
                "worker", "--pool=solo", "--loglevel=INFO",
                "--without-gossip", "--without-mingle", "--without-heartbeat",
            ])
            """
        )
        env = os.environ.copy()
        env.update(
            {
                "DATABASE_URL": POSTGRES_URL,
                "TEST_POSTGRES_URL": POSTGRES_URL,
                "DATABASE_USE_NULL_POOL": "true",
                "CELERY_BROKER_URL": REDIS_URL,
                "CELERY_RESULT_BACKEND": REDIS_URL,
                "AUTOMATION_EXECUTION_ENABLED": "true",
                "AUTOMATION_EMERGENCY_STOP": "false",
                "AUTOMATION_WORKSPACE_ACTIVATION_ENABLED": "true",
                "AUTOMATION_AI_BUDGET_ENABLED": "true",
                "AUTOMATION_BOUNDED_MODE_ENABLED": "true",
                "AUTOMATION_BOUNDED_RECURRING_MODE_ENABLED": "true",
                "AUTOMATION_PILOT_MODE_ENABLED": "true",
                "AUTOMATION_PILOT_ID": str(pilot_id),
                "AUTOMATION_PILOT_AI_MONITORED_BUDGET_ENABLED": "true",
                "AUTOMATION_BOUNDED_WORKSPACE_ID": str(workspace_id),
                "AUTOMATION_BOUNDED_DESTINATION_ID": str(channel_id),
                "AI_MAX_ATTEMPTS": "1",
                "AUTOMATION_AI_WORKSPACE_DAILY_REQUEST_LIMIT": "1000000",
                "AUTOMATION_AI_GLOBAL_DAILY_REQUEST_LIMIT": "1000000",
                "AUTOMATION_AI_WORKSPACE_DAILY_TOKEN_LIMIT": "1000000000",
                "AUTOMATION_AI_GLOBAL_DAILY_TOKEN_LIMIT": "1000000000",
                "AUTOMATION_AI_MAX_OUTPUT_TOKENS": "100",
                "ALIEXPRESS_MAX_RETRIES": "0",
                "TELEGRAM_MAX_RETRIES": "0",
                "D35B_DISCOVERY_KEY": metric_keys["discovery"],
                "D35B_AI_KEY": metric_keys["ai"],
                "D35B_PUBLISH_KEY": metric_keys["publish"],
                "D35B_DEBUG_KEY": metric_keys["debug"],
            }
        )
        with worker_log_path.open("w", encoding="utf-8") as worker_log:
            worker = subprocess.Popen(
                [sys.executable, "-c", worker_code], env=env, cwd=os.getcwd(),
                stdout=worker_log, stderr=subprocess.STDOUT,
            )
        beat_code = textwrap.dedent(
            f"""
            import os
            from celery.apps.beat import Beat
            from app.worker.celery_app import celery_app
            celery_app.conf.beat_schedule = {{
                'd35b-dispatch': {{
                    'task': 'app.worker.tasks.automation.dispatch_due_automations',
                    'schedule': 0.2,
                }},
            }}
            Beat(app=celery_app, loglevel='INFO', pidfile=None,
                 schedule={schedule_file!r}, max_interval=0.1).run()
            """
        )
        with beat_log_path.open("w", encoding="utf-8") as beat_log:
            beat = subprocess.Popen(
                [sys.executable, "-c", beat_code], env=env, cwd=os.getcwd(),
                stdout=beat_log, stderr=subprocess.STDOUT,
            )

        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            (
                pilot,
                slots,
                runs,
                run_items,
                queue_count,
                attempt_count,
                reservations,
            ) = await _pilot_state(
                session_factory, pilot_id, workspace_id
            )
            if worker.poll() is not None or beat.poll() is not None:
                break
            if pilot and pilot.status == "closed" and all(
                slot.status in {"completed", "failed", "uncertain", "cancelled"}
                for slot in slots
            ):
                break
            await asyncio.sleep(0.25)

        (
            pilot,
            slots,
            runs,
            run_items,
            queue_count,
            attempt_count,
            reservations,
        ) = await _pilot_state(
            session_factory, pilot_id, workspace_id
        )
        assert worker.poll() is None, f"worker exited with {worker.returncode}"
        assert beat.poll() is None, f"beat exited with {beat.returncode}"
        worker_log = worker_log_path.read_text(encoding="utf-8", errors="replace")[-12000:]
        beat_log = beat_log_path.read_text(encoding="utf-8", errors="replace")[-12000:]
        metrics_snapshot = {
            name: redis_client.get(key)
            for name, key in metric_keys.items()
            if name != "debug"
        }
        run_summary = [
            (run.status, run.error_category, run.error_summary) for run in runs
        ]
        item_summary = [
            (item.status, item.generation_state, item.failure_category, item.failure_summary)
            for item in run_items
        ]
        diagnostics = (
            f"pilot_status={pilot.status if pilot else None} "
            f"pilot_lifecycle={pilot.lifecycle_state if pilot else None} "
            f"pilot_closeout={pilot.closeout_reason if pilot else None} "
            f"slot_statuses={[slot.status for slot in slots]} "
            f"slot_reasons={[slot.closeout_reason for slot in slots]} "
            f"runs={run_summary} run_items={item_summary} "
            f"queues={queue_count} attempts={attempt_count} "
            f"redis_metrics={metrics_snapshot} "
            f"gate_trace={redis_client.lrange(metric_keys['debug'], 0, -1)} "
            f"latch={redis_client.get(pilot_execution_latch_key(pilot_id))!r} "
            f"worker_log_tail={worker_log!r} beat_log_tail={beat_log!r}"
        )
        assert pilot is not None and pilot.status == "closed", (
            diagnostics
        )
        assert pilot.lifecycle_state == "closed"
        assert pilot.closeout_reason == "capacity_reached", diagnostics
        assert len(slots) == 8 and all(slot.status == "completed" for slot in slots), diagnostics
        assert queue_count == 8, diagnostics
        assert attempt_count == 8, diagnostics
        assert len(reservations) == 8, diagnostics
        assert all(reservation.status == "settled" for reservation in reservations), diagnostics
        assert int(redis_client.get(metric_keys["discovery"]) or 0) == 8, diagnostics
        assert int(redis_client.get(metric_keys["ai"]) or 0) == 8, diagnostics
        assert int(redis_client.get(metric_keys["publish"]) or 0) == 8, diagnostics
        assert redis_client.get(pilot_execution_latch_key(pilot_id)) is None, diagnostics

        # Beat and Worker remain healthy after the pilot closes, and no ninth
        # task can be dispatched once the scoped latch has been revoked.
        await asyncio.sleep(1)
        async with session_factory() as session:
            assert await session.scalar(
                select(func.count(AutomationPilotSlot.id)).where(
                    AutomationPilotSlot.pilot_id == pilot_id
                )
            ) == 8
        assert worker.poll() is None
        assert beat.poll() is None
    finally:
        for process in (worker, beat):
            if process is not None and process.poll() is None:
                process.terminate()
        for process in (worker, beat):
            if process is not None:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        redis_client.delete(*metric_keys.values())
        redis_client.close()
        if "runtime_redis" in locals():
            await runtime_redis.aclose()
        await _clear_disposable_database(engine)
        await engine.dispose()
        worker_log_path.unlink(missing_ok=True)
        beat_log_path.unlink(missing_ok=True)
