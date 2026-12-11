"""Linux integration coverage for the real Beat -> worker automation path."""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import textwrap
import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from alembic.config import Config
from redis import Redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from alembic import command
from app.auth.models import User
from app.core.enums import BotPermissionStatus, ProductStatus, UserRole, WorkspaceMembershipRole
from app.models.automation_activation import WorkspaceAutomationActivation
from app.models.automation_ai_usage import AutomationAIUsageReservation
from app.models.automation_policy import AutomationPolicy
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.models.channel import TelegramChannel
from app.models.product import Product
from app.models.queue import QueueItem
from app.models.workspace import Workspace, WorkspaceMembership
from app.models.workspace_settings import WorkspaceSettings
from app.services.automation_execution_gate import (
    AUTOMATION_EXECUTION_LATCH_KEY,
    AUTOMATION_EXECUTION_LATCH_VALUE,
)
from app.worker.celery_app import celery_app

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL", "")
pytestmark = pytest.mark.skipif(
    not POSTGRES_URL,
    reason="Requires the disposable PostgreSQL/Redis integration services",
)


async def _query_state(session_factory, workspace_id):
    async with session_factory() as session:
        run = await session.scalar(
            select(AutomationRun)
            .where(AutomationRun.workspace_id == workspace_id)
            .order_by(AutomationRun.created_at.desc())
        )
        item = await session.scalar(
            select(AutomationRunItem).where(AutomationRunItem.run_id == run.id)
        ) if run else None
        queue = await session.scalar(
            select(QueueItem).where(QueueItem.id == item.queue_item_id)
        ) if item and item.queue_item_id else None
        reservations = list(
            await session.scalars(
                select(AutomationAIUsageReservation).where(
                    AutomationAIUsageReservation.run_id == run.id
                )
            )
        ) if run else []
        return run, item, queue, reservations


@pytest.mark.asyncio
async def test_scheduled_automation_runs_through_beat_worker_and_stops_safely(monkeypatch):
    """Exercise scheduling, orchestration, queueing, publishing, and stop checks."""

    await asyncio.to_thread(command.upgrade, Config("alembic.ini"), "025")
    engine = create_async_engine(POSTGRES_URL, pool_size=4, max_overflow=4)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    redis_client = Redis.from_url(
        os.environ.get("CELERY_BROKER_URL", "redis://127.0.0.1:6379/0"),
        decode_responses=True,
    )
    redis_client.delete(AUTOMATION_EXECUTION_LATCH_KEY)

    import app.services.automation_execution_gate as gate
    import app.services.automation_orchestration as orchestration
    import app.worker.tasks.automation as automation_task

    monkeypatch.setattr(gate, "WORKSPACE_ACTIVATION_IMPLEMENTED", True)
    monkeypatch.setattr(gate, "automation_execution_available", lambda *_: True)
    monkeypatch.setattr(orchestration, "automation_execution_available", lambda *_: True)
    monkeypatch.setattr(automation_task, "automation_execution_available", lambda *_: True)

    async def seed():
        async with session_factory() as session:
            owner = User(
                email=f"scheduled-{uuid4().hex}@example.com",
                hashed_password="test-hash",
                full_name="Scheduled Test Owner",
                role=UserRole.USER,
            )
            workspace = Workspace(name=f"scheduled-{uuid4().hex}", created_by=owner)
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
                title="Synthetic scheduled destination",
                username="scheduled_test",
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
                    timezone="UTC",
                    default_ai_provider="openai",
                    default_content_type="telegram",
                )
            )
            now = datetime.now(UTC)
            policy = AutomationPolicy(
                workspace_id=workspace.id,
                enabled=True,
                provider="telegram",
                telegram_channel_id=channel.id,
                products_per_run=1,
                posts_per_day=1,
                preferred_time_local=now.time().replace(
                    second=0, microsecond=0
                ),
            )
            session.add(policy)
            session.add(
                WorkspaceAutomationActivation(
                    workspace_id=workspace.id,
                    policy_revision=1,
                    active=True,
                    changed_by_id=owner.id,
                    changed_at=now,
                    reason="isolated integration activation",
                )
            )
            product = Product(
                aliexpress_product_id=f"scheduled-{uuid4().hex}",
                title="Synthetic scheduled product",
                description="Disposable integration product",
                price=Decimal("12.00"),
                discount=Decimal("10.00"),
                rating=Decimal("4.50"),
                sales=10,
                reviews=2,
                image_url="https://example.test/scheduled.png",
                product_url="https://example.test/product",
                affiliate_url="https://affiliate.example/scheduled-canonical",
                status=ProductStatus.ACTIVE,
                currency="USD",
            )
            session.add(product)
            await session.commit()
            return workspace.id

    workspace_id = await seed()
    redis_client.set(AUTOMATION_EXECUTION_LATCH_KEY, AUTOMATION_EXECUTION_LATCH_VALUE)
    celery_app.conf.beat_schedule = {
        "integration-dispatch": {
            "task": "app.worker.tasks.automation.dispatch_due_automations",
            "schedule": 0.5,
        },
        "integration-publish": {
            "task": "app.worker.tasks.publishing.process_publish_queue",
            "schedule": 0.5,
        },
    }
    celery_app.conf.beat_schedule_filename = os.path.join(
        tempfile.gettempdir(), f"step2-celerybeat-{uuid4().hex}"
    )

    ai_call_key = f"step2:ai:{uuid4().hex}"
    publish_call_key = f"step2:publish:{uuid4().hex}"
    redis_client.delete(ai_call_key, publish_call_key)
    worker_code = textwrap.dedent(
        """
        import os
        from datetime import UTC, datetime
        from redis import Redis
        from sqlalchemy import select

        import app.services.automation_execution_gate as gate
        import app.services.automation_content as automation_content
        import app.services.automation_orchestration as orchestration
        import app.worker.tasks.automation as automation_task
        import app.worker.tasks.publishing
        from app.ai.usage import ProviderUsage
        from app.schemas.ai_content import GenerateContentResponse
        from app.services.ai_content import AIContentService
        from app.services.automation_content import AutomationContentGenerationService
        from app.services.automation_orchestration import AutomationOrchestrationService
        from app.repositories.automation_run import AutomationRunRepository
        from app.models.automation_run import AutomationRun
        from app.telegram.publisher import TelegramPublisher
        from app.telegram.types import TelegramPublishResult
        from app.worker.celery_app import celery_app

        gate.WORKSPACE_ACTIVATION_IMPLEMENTED = True
        gate.automation_execution_available = lambda *_: True
        orchestration.automation_execution_available = lambda *_: True
        automation_task.automation_execution_available = lambda *_: True
        class SyntheticConfiguredProvider:
            model = "gpt-4o-mini-2024-07-18"
            is_configured = True

        automation_content.get_ai_provider = lambda *_args, **_kwargs: (
            SyntheticConfiguredProvider()
        )
        redis_client = Redis.from_url(os.environ["CELERY_BROKER_URL"])

        async def fake_ai(self, product, **kwargs):
            redis_client.incr(os.environ["STEP2_AI_CALL_KEY"])
            try:
                return (
                    GenerateContentResponse(
                        product_id=product.id,
                        source_url=None,
                        provider="openai",
                        content="Synthetic scheduled marketing content",
                        content_type="telegram",
                        tone="persuasive",
                        language="en",
                        length="short",
                    ),
                    ProviderUsage(
                        provider="openai",
                        requested_model="gpt-4o-mini-2024-07-18",
                        actual_model="gpt-4o-mini-2024-07-18",
                        input_tokens=20,
                        output_tokens=30,
                        total_tokens=50,
                        complete=True,
                    ),
                )
            except Exception as exc:
                print(f"STEP2 fake AI diagnostic: {type(exc).__name__}: {exc!r}", flush=True)
                raise

        async def fake_publish(
            self, chat_id, text, *, image_url=None, button=None, parse_mode=None
        ):
            redis_client.incr(os.environ["STEP2_PUBLISH_CALL_KEY"])
            return TelegramPublishResult(
                chat_id=str(chat_id), message_id=990001, message_type="text"
            )

        AIContentService.generate_for_product_with_usage = fake_ai
        TelegramPublisher.publish = fake_publish
        original_preview = AutomationContentGenerationService.preview_for_run

        async def diagnostic_preview(self, *args, **kwargs):
            result = await original_preview(self, *args, **kwargs)
            print(
                "STEP2 preview diagnostic:",
                [
                    (item.status, item.error_category, item.product_id)
                    for item in result.results
                ],
                flush=True,
            )
            return result

        AutomationContentGenerationService.preview_for_run = diagnostic_preview
        original_dispatch_due = AutomationOrchestrationService.dispatch_due

        async def diagnostic_dispatch(self, *args, **kwargs):
            policies = await self.policies.list_enabled(limit=100)
            print(
                "STEP2 policy diagnostic:",
                [
                    (str(policy.workspace_id), str(policy.id), policy.preferred_time_local)
                    for policy in policies
                ],
                flush=True,
            )
            return await original_dispatch_due(self, *args, **kwargs)

        AutomationOrchestrationService.dispatch_due = diagnostic_dispatch
        original_execute_claimed = AutomationOrchestrationService.execute_claimed_run

        async def diagnostic_execute(self, *args, **kwargs):
            try:
                result = await original_execute_claimed(self, *args, **kwargs)
                print(f"STEP2 execution diagnostic: result={result!r}", flush=True)
                return result
            except Exception as exc:
                print(
                    "STEP2 execution diagnostic: "
                    f"error={type(exc).__name__}: {exc!r}",
                    flush=True,
                )
                raise

        AutomationOrchestrationService.execute_claimed_run = diagnostic_execute
        original_claim_daily_run = AutomationRunRepository.claim_daily_run

        async def diagnostic_claim(self, **kwargs):
            existing = await self.session.scalar(
                select(AutomationRun).where(
                    AutomationRun.workspace_id == kwargs["workspace_id"],
                    AutomationRun.policy_id == kwargs["policy_id"],
                    AutomationRun.local_date == kwargs["local_date"],
                )
            )
            result = await original_claim_daily_run(self, **kwargs)
            print(
                "STEP2 claim diagnostic: "
                f"workspace={kwargs['workspace_id']} "
                f"local_date={kwargs['local_date']} "
                f"scheduled_for={kwargs['scheduled_for']} "
                f"now={datetime.now(UTC)} "
                f"initial_status={kwargs['initial_status']} "
                f"existing={existing.id if existing else None} "
                f"existing_created_at={existing.created_at if existing else None} "
                f"existing_status={existing.status if existing else None} "
                f"existing_error={existing.error_category if existing else None}:"
                f"{existing.error_summary if existing else None} "
                f"claimed={result is not None}",
                flush=True,
            )
            return result

        AutomationRunRepository.claim_daily_run = diagnostic_claim
        celery_app.worker_main([
            "worker",
            "--pool=solo",
            "--loglevel=INFO",
            "--without-gossip",
            "--without-mingle",
            "--without-heartbeat",
        ])
        """
    )
    worker_env = os.environ.copy()
    worker_env["DATABASE_URL"] = POSTGRES_URL
    worker_env["TEST_POSTGRES_URL"] = POSTGRES_URL
    worker_env["STEP2_AI_CALL_KEY"] = ai_call_key
    worker_env["STEP2_PUBLISH_CALL_KEY"] = publish_call_key
    worker_env["AUTOMATION_AI_BUDGET_ENABLED"] = "true"
    worker_env["AUTOMATION_AI_WORKSPACE_DAILY_REQUEST_LIMIT"] = "10"
    worker_env["AUTOMATION_AI_GLOBAL_DAILY_REQUEST_LIMIT"] = "20"
    worker_env["AUTOMATION_AI_WORKSPACE_DAILY_TOKEN_LIMIT"] = "2000"
    worker_env["AUTOMATION_AI_GLOBAL_DAILY_TOKEN_LIMIT"] = "4000"
    worker_env["AUTOMATION_AI_MAX_OUTPUT_TOKENS"] = "100"
    worker_process = subprocess.Popen(
        [sys.executable, "-c", worker_code],
        env=worker_env,
        cwd=os.getcwd(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    beat_code = (
        "import os;"
        "import app.services.automation_execution_gate as gate;"
        "import app.services.automation_orchestration as orchestration;"
        "import app.worker.tasks.automation as automation_task;"
        "from celery.apps.beat import Beat;"
        "from app.worker.celery_app import celery_app;"
        "gate.WORKSPACE_ACTIVATION_IMPLEMENTED = True;"
        "gate.automation_execution_available = lambda *_: True;"
        "orchestration.automation_execution_available = lambda *_: True;"
        "automation_task.automation_execution_available = lambda *_: True;"
        "celery_app.conf.beat_schedule = {"
        "'integration-dispatch': {"
        "'task': 'app.worker.tasks.automation.dispatch_due_automations', 'schedule': 0.5},"
        "'integration-publish': {"
        "'task': 'app.worker.tasks.publishing.process_publish_queue', 'schedule': 0.5}};"
        "celery_app.conf.beat_schedule_filename = os.environ['STEP2_BEAT_SCHEDULE_FILE'];"
        "Beat(app=celery_app, loglevel='INFO', pidfile=None, "
        "schedule=os.environ['STEP2_BEAT_SCHEDULE_FILE'], max_interval=0.2).run()"
    )
    beat_env = os.environ.copy()
    beat_env["DATABASE_URL"] = POSTGRES_URL
    beat_env["TEST_POSTGRES_URL"] = POSTGRES_URL
    beat_env["STEP2_BEAT_SCHEDULE_FILE"] = celery_app.conf.beat_schedule_filename
    beat_env["STEP2_AI_CALL_KEY"] = ai_call_key
    beat_env["STEP2_PUBLISH_CALL_KEY"] = publish_call_key
    beat_process = subprocess.Popen(
        [sys.executable, "-c", beat_code],
        env=beat_env,
        cwd=os.getcwd(),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if worker_process.poll() is not None:
            stdout, stderr = worker_process.communicate(timeout=5)
            pytest.fail(
                f"Worker process exited with {worker_process.returncode}: "
                f"stdout={stdout[-4000:]} stderr={stderr[-4000:]}"
            )
        if beat_process.poll() is not None:
            stdout, stderr = beat_process.communicate(timeout=5)
            pytest.fail(
                f"Beat process exited with {beat_process.returncode}: "
                f"stdout={stdout[-4000:]} stderr={stderr[-4000:]}"
            )
        run, item, queue, reservations = await _query_state(session_factory, workspace_id)
        if run and (
            run.status in {"needs_operator_review", "failed"}
            or (run.status in {"completed", "completed_with_errors"} and queue)
        ):
            break
        await asyncio.sleep(0.25)
    else:
        for process in (worker_process, beat_process):
            if process.poll() is None:
                process.terminate()
        worker_stdout, worker_stderr = worker_process.communicate(timeout=5)
        beat_stdout, beat_stderr = beat_process.communicate(timeout=5)
        async with session_factory() as session:
            policy_state = await session.scalar(
                select(AutomationPolicy).where(
                    AutomationPolicy.workspace_id == workspace_id
                )
            )
        policy_diagnostic = (
            "missing"
            if policy_state is None
            else (
                f"enabled={policy_state.enabled} "
                f"preferred={policy_state.preferred_time_local} "
                f"revision={policy_state.revision}"
            )
        )
        pytest.fail(
            "Beat/worker did not complete a durable automation run. "
            f"Parent policy: {policy_diagnostic}. "
            f"Observed state: run={run.status if run else None} "
            f"run_error={run.error_category if run else None} "
            f"item={item.status if item else None} "
            f"generation={item.generation_state if item else None} "
            f"item_error={item.failure_category if item else None} "
            f"queue_id={item.queue_item_id if item else None}. "
            f"Worker stdout: {worker_stdout[-4000:]} "
            f"Worker stderr: {worker_stderr[-4000:]} "
            f"Beat stdout: {beat_stdout[-4000:]} "
            f"Beat stderr: {beat_stderr[-4000:]}"
        )

    if run.status != "completed":
        for process in (worker_process, beat_process):
            if process.poll() is None:
                process.terminate()
        worker_stdout, worker_stderr = worker_process.communicate(timeout=5)
        beat_stdout, beat_stderr = beat_process.communicate(timeout=5)
        pytest.fail(
            f"Scheduled run ended as {run.status}; item={item.status}/"
            f"{item.generation_state}/{item.failure_category}. "
            f"Worker stderr: {worker_stderr[-4000:]} "
            f"Beat stderr: {beat_stderr[-4000:]}"
        )
    assert run.lease_owner is None
    assert run.lease_expires_at is None
    assert [run.selected_count, run.generated_count, run.queued_count] == [1, 1, 1]
    assert item.generation_state == "succeeded"
    assert queue.automation_owned is True
    assert queue.button_url == "https://affiliate.example/scheduled-canonical"
    assert reservations and reservations[0].status == "settled"
    assert int(redis_client.get(ai_call_key) or 0) == 1

    redis_client.delete(AUTOMATION_EXECUTION_LATCH_KEY)
    publish_deadline = time.monotonic() + 5
    while time.monotonic() < publish_deadline:
        await asyncio.sleep(0.25)
    assert int(redis_client.get(publish_call_key) or 0) == 0
    _, _, stopped_queue, _ = await _query_state(session_factory, workspace_id)
    assert stopped_queue.status == "scheduled"

    redis_client.set(AUTOMATION_EXECUTION_LATCH_KEY, AUTOMATION_EXECUTION_LATCH_VALUE)
    publish_deadline = time.monotonic() + 15
    while time.monotonic() < publish_deadline:
        if int(redis_client.get(publish_call_key) or 0) > 0:
            break
        await asyncio.sleep(0.25)
    assert int(redis_client.get(publish_call_key) or 0) == 1

    async def create_expired_run():
        async with session_factory() as session:
            policy = await session.scalar(
                select(AutomationPolicy).where(
                    AutomationPolicy.workspace_id == workspace_id
                )
            )
            product = await session.scalar(
                select(Product).where(
                    Product.affiliate_url == "https://affiliate.example/scheduled-canonical"
                )
            )
            expired_run = AutomationRun(
                workspace_id=workspace_id,
                policy_id=policy.id,
                policy_revision=policy.revision,
                local_date=date.today() - timedelta(days=1),
                scheduled_for=datetime.now(UTC) - timedelta(days=1),
                status="running",
                lease_owner="interrupted-worker",
                lease_expires_at=datetime.now(UTC) - timedelta(seconds=1),
            )
            session.add(expired_run)
            await session.flush()
            session.add(
                AutomationRunItem(
                    run_id=expired_run.id,
                    product_id=product.id,
                    selection_rank=1,
                    status="generating",
                    generation_state="started",
                    generation_started_at=datetime.now(UTC) - timedelta(minutes=1),
                )
            )
            await session.commit()
            return expired_run.id

    expired_run_id = await create_expired_run()

    async def expired_status():
        async with session_factory() as session:
            recovered = await session.get(AutomationRun, expired_run_id)
            return recovered.status if recovered else None

    recovery_deadline = time.monotonic() + 15
    while time.monotonic() < recovery_deadline:
        if await expired_status() == "needs_operator_review":
            break
        await asyncio.sleep(0.25)
    assert await expired_status() == "needs_operator_review"
    assert int(redis_client.get(ai_call_key) or 0) == 1

    for process in (worker_process, beat_process):
        if process.poll() is None:
            process.terminate()
    for process in (worker_process, beat_process):
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
    redis_client.delete(AUTOMATION_EXECUTION_LATCH_KEY, ai_call_key, publish_call_key)
    redis_client.close()
    await engine.dispose()
