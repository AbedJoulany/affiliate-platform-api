"""Linux integration coverage for the real Beat -> worker automation path."""

from __future__ import annotations

import asyncio
import json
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
from sqlalchemy import select, update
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
from app.models.queue import QueueItem, QueuePublishAttempt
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

    await asyncio.to_thread(command.upgrade, Config("alembic.ini"), "head")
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
            product_marker = f"scheduled-{uuid4().hex}"
            policy = AutomationPolicy(
                workspace_id=workspace.id,
                enabled=True,
                keywords=product_marker,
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
                aliexpress_product_id=product_marker,
                title=f"Synthetic scheduled product {product_marker}",
                description="Disposable integration product",
                price=Decimal("12.00"),
                discount=Decimal("10.00"),
                rating=Decimal("4.50"),
                sales=10,
                reviews=2,
                image_url="https://example.test/scheduled.png",
                product_url="https://example.test/product",
                affiliate_url=(
                    "https://affiliate.example/scheduled-canonical?tag=phase%204b"
                    "&ref=a%2Bb&order=two%26one"
                ),
                status=ProductStatus.ACTIVE,
                currency="USD",
            )
            session.add(product)
            await session.commit()
            return workspace.id, str(channel.telegram_channel_id)

    workspace_id, target_chat_id = await seed()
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
    publish_payload_key = f"step2:publish-payload:{uuid4().hex}"
    redis_client.delete(ai_call_key, publish_call_key, publish_payload_key)
    worker_code = textwrap.dedent(
        """
        import os
        import json
        import sys
        from redis import Redis

        import app.services.automation_execution_gate as gate
        import app.services.automation_content as automation_content
        import app.services.automation_orchestration as orchestration
        import app.worker.tasks.automation as automation_task
        import app.worker.tasks.publishing as publishing_task
        from app.ai.usage import ProviderUsage
        from app.schemas.ai_content import GenerateContentResponse
        from app.services.ai_content import AIContentService
        from app.telegram.publisher import TelegramPublisher
        from app.telegram.types import TelegramPublishResult
        from app.worker.celery_app import celery_app
        gate.WORKSPACE_ACTIVATION_IMPLEMENTED = True
        gate.automation_execution_available = lambda *_: True
        orchestration.automation_execution_available = lambda *_: True
        automation_task.automation_execution_available = lambda *_: True
        publishing_task.automation_execution_available = lambda *_: True
        class SyntheticConfiguredProvider:
            model = "gpt-4o-mini-2024-07-18"
            is_configured = True

        automation_content.get_ai_provider = lambda *_args, **_kwargs: (
            SyntheticConfiguredProvider()
        )

        redis_client = Redis.from_url(os.environ["CELERY_BROKER_URL"])

        async def fake_ai(self, product, **kwargs):
            redis_client.incr(os.environ["STEP2_AI_CALL_KEY"])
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

        async def fake_publish(
            self, chat_id, text, *, image_url=None, button=None, parse_mode=None
        ):
            if str(chat_id) == os.environ["STEP2_TARGET_CHAT_ID"]:
                redis_client.incr(os.environ["STEP2_PUBLISH_CALL_KEY"])
                redis_client.set(
                    os.environ["STEP2_PUBLISH_PAYLOAD_KEY"],
                    json.dumps(
                        {
                            "chat_id": str(chat_id),
                            "button_url": getattr(button, "url", None),
                            "text": text,
                        },
                        sort_keys=True,
                    ),
                )
            return TelegramPublishResult(
                chat_id=str(chat_id), message_id=990001, message_type="text"
            )

        AIContentService.generate_for_product_with_usage = fake_ai
        TelegramPublisher.publish = fake_publish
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
    worker_env["DATABASE_USE_NULL_POOL"] = "true"
    worker_env["STEP2_AI_CALL_KEY"] = ai_call_key
    worker_env["STEP2_PUBLISH_CALL_KEY"] = publish_call_key
    worker_env["STEP2_PUBLISH_PAYLOAD_KEY"] = publish_payload_key
    worker_env["STEP2_TARGET_CHAT_ID"] = target_chat_id
    worker_env["AUTOMATION_EXECUTION_ENABLED"] = "true"
    worker_env["AUTOMATION_EMERGENCY_STOP"] = "false"
    worker_env["AUTOMATION_WORKSPACE_ACTIVATION_ENABLED"] = "true"
    worker_env["AUTOMATION_AI_BUDGET_ENABLED"] = "true"
    # The PostgreSQL job runs this scenario after other budget tests against
    # the same disposable database. Keep this workflow isolated from their
    # daily usage while dedicated budget tests assert the actual ceilings.
    worker_env["AUTOMATION_AI_WORKSPACE_DAILY_REQUEST_LIMIT"] = "1000000"
    worker_env["AUTOMATION_AI_GLOBAL_DAILY_REQUEST_LIMIT"] = "1000000"
    worker_env["AUTOMATION_AI_WORKSPACE_DAILY_TOKEN_LIMIT"] = "1000000000"
    worker_env["AUTOMATION_AI_GLOBAL_DAILY_TOKEN_LIMIT"] = "1000000000"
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
    beat_env["DATABASE_USE_NULL_POOL"] = "true"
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
        if run and run.status in {"completed", "completed_with_errors"} and queue:
            break
        await asyncio.sleep(0.25)
    else:
        for process in (worker_process, beat_process):
            if process.poll() is None:
                process.terminate()
        worker_stdout, worker_stderr = worker_process.communicate(timeout=5)
        beat_stdout, beat_stderr = beat_process.communicate(timeout=5)
        pytest.fail(
            "Beat/worker did not complete a durable automation run. "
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
    affiliate_url = (
        "https://affiliate.example/scheduled-canonical?tag=phase%204b"
        "&ref=a%2Bb&order=two%26one"
    )
    assert queue.button_url == affiliate_url
    assert item.affiliate_url_snapshot == affiliate_url
    assert item.affiliate_url_fingerprint == queue.affiliate_url_fingerprint
    assert item.affiliate_url_continuity_status == "generated_match"
    assert reservations and reservations[0].status == "settled"
    assert reservations[0].actual_input_tokens == 20
    assert reservations[0].actual_output_tokens == 30
    assert reservations[0].actual_total_tokens == 50
    assert int(redis_client.get(ai_call_key) or 0) == 1

    async with session_factory() as session:
        due_queue = await session.get(QueueItem, queue.id)
        assert due_queue is not None
        due_queue.scheduled_at = datetime.now(UTC) - timedelta(seconds=1)
        await session.commit()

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
    published_payload = json.loads(redis_client.get(publish_payload_key))
    assert published_payload["chat_id"] == target_chat_id
    assert published_payload["button_url"] == affiliate_url

    async with session_factory() as session:
        published_queue = await session.get(QueueItem, queue.id)
        attempt = await session.scalar(
            select(QueuePublishAttempt).where(QueuePublishAttempt.queue_id == queue.id)
        )
        assert published_queue is not None
        assert published_queue.workspace_id == workspace_id
        assert published_queue.channel_id is not None
        assert published_queue.status.value == "published", (
            f"queue_status={published_queue.status.value} "
            f"attempt_status={attempt.status if attempt else None} "
            f"attempt_error={attempt.error_code if attempt else None}"
        )
        assert published_queue.telegram_message_id == 990001
        assert attempt is not None
        assert attempt.status == "succeeded"
        assert attempt.provider_chat_id == target_chat_id
        assert attempt.provider_message_id == 990001
        assert attempt.error_code is None

    async def create_expired_run():
        async with session_factory() as session:
            policy = await session.scalar(
                select(AutomationPolicy).where(
                    AutomationPolicy.workspace_id == workspace_id
                )
            )
            product = await session.scalar(
                select(Product).where(
                    Product.affiliate_url
                    == (
                        "https://affiliate.example/scheduled-canonical?tag=phase%204b"
                        "&ref=a%2Bb&order=two%26one"
                    )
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
    redis_client.delete(
        AUTOMATION_EXECUTION_LATCH_KEY,
        ai_call_key,
        publish_call_key,
        publish_payload_key,
    )
    redis_client.close()
    await engine.dispose()


@pytest.mark.asyncio
async def test_worker_crash_after_ai_submission_recovers_without_resubmission():
    """A killed worker leaves the AI outcome protected for operator review."""

    await asyncio.to_thread(command.upgrade, Config("alembic.ini"), "head")
    engine = create_async_engine(POSTGRES_URL, pool_size=4, max_overflow=4)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    redis_client = Redis.from_url(
        os.environ.get("CELERY_BROKER_URL", "redis://127.0.0.1:6379/0"),
        decode_responses=True,
    )
    redis_client.delete(AUTOMATION_EXECUTION_LATCH_KEY)

    async with session_factory() as session:
        owner = User(
            email=f"restart-{uuid4().hex}@example.com",
            hashed_password="test-hash",
            full_name="Restart Test Owner",
            role=UserRole.USER,
        )
        workspace = Workspace(name=f"restart-{uuid4().hex}", created_by=owner)
        session.add_all([owner, workspace])
        await session.flush()
        session.add(WorkspaceMembership(
            workspace_id=workspace.id,
            user_id=owner.id,
            role=WorkspaceMembershipRole.OWNER,
        ))
        channel = TelegramChannel(
            workspace_id=workspace.id,
            telegram_channel_id=f"-100{uuid4().int % 10**8}",
            title="Synthetic restart destination",
            username="restart_test",
            bot_permission_status=BotPermissionStatus.GRANTED,
            can_post_messages=True,
            is_active=True,
        )
        session.add(channel)
        await session.flush()
        session.add(WorkspaceSettings(
            workspace_id=workspace.id,
            timezone="UTC",
            default_ai_provider="openai",
            default_content_type="telegram",
        ))
        marker = f"restart-{uuid4().hex}"
        now = datetime.now(UTC)
        policy = AutomationPolicy(
            workspace_id=workspace.id,
            enabled=True,
            keywords=marker,
            provider="telegram",
            telegram_channel_id=channel.id,
            products_per_run=1,
            posts_per_day=1,
            preferred_time_local=(now - timedelta(minutes=1)).time().replace(microsecond=0),
        )
        session.add(policy)
        session.add(WorkspaceAutomationActivation(
            workspace_id=workspace.id,
            policy_revision=1,
            active=True,
            changed_by_id=owner.id,
            changed_at=now,
            reason="isolated restart validation",
        ))
        product = Product(
            aliexpress_product_id=marker,
            title=f"Synthetic restart product {marker}",
            description="Disposable restart validation product",
            price=Decimal("12.00"),
            rating=Decimal("4.50"),
            sales=10,
            image_url="https://example.test/restart.png",
            product_url="https://example.test/restart-product",
            affiliate_url="https://affiliate.example/restart-canonical",
            status=ProductStatus.ACTIVE,
            currency="USD",
        )
        session.add(product)
        await session.commit()
        workspace_id = workspace.id

    redis_client.set(AUTOMATION_EXECUTION_LATCH_KEY, AUTOMATION_EXECUTION_LATCH_VALUE)
    ai_call_key = f"step3:restart-ai:{uuid4().hex}"
    checkpoint_key = f"step3:restart-checkpoint:{uuid4().hex}"
    redis_client.delete(ai_call_key, checkpoint_key)
    schedule_file = os.path.join(tempfile.gettempdir(), f"step3-celerybeat-{uuid4().hex}")
    worker_code = textwrap.dedent(
        """
        import asyncio
        import os
        from redis import Redis
        import app.services.automation_execution_gate as gate
        import app.services.automation_content as automation_content
        import app.services.automation_orchestration as orchestration
        import app.worker.tasks.automation as automation_task
        from app.ai.usage import ProviderUsage
        from app.schemas.ai_content import GenerateContentResponse
        from app.services.ai_content import AIContentService
        from app.worker.celery_app import celery_app

        gate.WORKSPACE_ACTIVATION_IMPLEMENTED = True
        gate.automation_execution_available = lambda *_: True
        orchestration.automation_execution_available = lambda *_: True
        automation_task.automation_execution_available = lambda *_: True
        class SyntheticConfiguredProvider:
            model = "gpt-4o-mini-2024-07-18"
            is_configured = True
        automation_content.get_ai_provider = lambda *_args, **_kwargs: SyntheticConfiguredProvider()
        redis_client = Redis.from_url(os.environ["CELERY_BROKER_URL"], decode_responses=True)

        async def fake_ai(self, product, **kwargs):
            redis_client.incr(os.environ["STEP3_AI_CALL_KEY"])
            redis_client.set(os.environ["STEP3_CHECKPOINT_KEY"], "provider-submitted")
            while True:
                await asyncio.sleep(0.05)

        AIContentService.generate_for_product_with_usage = fake_ai
        celery_app.worker_main([
            "worker", "--pool=solo", "--loglevel=INFO",
            "--without-gossip", "--without-mingle", "--without-heartbeat",
        ])
        """
    )
    env = os.environ.copy()
    env.update({
        "DATABASE_URL": POSTGRES_URL,
        "TEST_POSTGRES_URL": POSTGRES_URL,
        "DATABASE_USE_NULL_POOL": "true",
        "STEP3_AI_CALL_KEY": ai_call_key,
        "STEP3_CHECKPOINT_KEY": checkpoint_key,
        "AUTOMATION_EXECUTION_ENABLED": "true",
        "AUTOMATION_EMERGENCY_STOP": "false",
        "AUTOMATION_WORKSPACE_ACTIVATION_ENABLED": "true",
        "AUTOMATION_AI_BUDGET_ENABLED": "true",
        "AUTOMATION_AI_WORKSPACE_DAILY_REQUEST_LIMIT": "1000000",
        "AUTOMATION_AI_GLOBAL_DAILY_REQUEST_LIMIT": "1000000",
        "AUTOMATION_AI_WORKSPACE_DAILY_TOKEN_LIMIT": "1000000000",
        "AUTOMATION_AI_GLOBAL_DAILY_TOKEN_LIMIT": "1000000000",
        "AUTOMATION_AI_MAX_OUTPUT_TOKENS": "100",
    })
    worker = subprocess.Popen(
        [sys.executable, "-c", worker_code], env=env, cwd=os.getcwd(),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    beat_code = textwrap.dedent(
        f"""
        import os
        from celery.apps.beat import Beat
        from app.worker.celery_app import celery_app
        celery_app.conf.beat_schedule = {{
            'restart-dispatch': {{
                'task': 'app.worker.tasks.automation.dispatch_due_automations',
                'schedule': 0.5,
            }},
        }}
        Beat(app=celery_app, loglevel='INFO', pidfile=None,
             schedule={schedule_file!r}, max_interval=0.2).run()
        """
    )
    beat = subprocess.Popen(
        [sys.executable, "-c", beat_code], env=env, cwd=os.getcwd(),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    restart_worker = None
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if redis_client.get(checkpoint_key) == "provider-submitted":
                break
            if worker.poll() is not None:
                pytest.fail(f"worker exited before checkpoint: {worker.returncode}")
            await asyncio.sleep(0.2)
        assert redis_client.get(checkpoint_key) == "provider-submitted"
        assert int(redis_client.get(ai_call_key) or 0) == 1

        worker.kill()
        worker.wait(timeout=5)
        async with session_factory() as session:
            run = await session.scalar(
                select(AutomationRun)
                .where(AutomationRun.workspace_id == workspace_id)
                .order_by(AutomationRun.created_at.desc())
            )
            assert run is not None
            await session.execute(
                update(AutomationRun)
                .where(AutomationRun.id == run.id)
                .values(lease_expires_at=datetime.now(UTC) - timedelta(seconds=1))
            )
            await session.commit()
            run_id = run.id

        restart_worker = subprocess.Popen(
            [sys.executable, "-c", worker_code], env=env, cwd=os.getcwd(),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        recovery_deadline = time.monotonic() + 30
        while time.monotonic() < recovery_deadline:
            async with session_factory() as session:
                recovered = await session.get(AutomationRun, run_id)
                item = await session.scalar(
                    select(AutomationRunItem).where(AutomationRunItem.run_id == run_id)
                )
                reservations = list(await session.scalars(
                    select(AutomationAIUsageReservation).where(
                        AutomationAIUsageReservation.run_id == run_id
                    )
                ))
                queue_items = list(await session.scalars(
                    select(QueueItem).where(QueueItem.workspace_id == workspace_id)
                ))
                attempts = list(await session.scalars(
                    select(QueuePublishAttempt)
                    .join(QueueItem, QueuePublishAttempt.queue_id == QueueItem.id)
                    .where(QueueItem.workspace_id == workspace_id)
                ))
            if recovered and recovered.status == "needs_operator_review":
                break
            await asyncio.sleep(0.25)
        assert recovered.status == "needs_operator_review"
        assert item.generation_state == "uncertain"
        assert reservations and reservations[0].status == "uncertain"
        assert not queue_items
        assert not attempts
        assert int(redis_client.get(ai_call_key) or 0) == 1
    finally:
        for process in (worker, restart_worker, beat):
            if process is not None and process.poll() is None:
                process.terminate()
        for process in (worker, restart_worker, beat):
            if process is not None:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
        redis_client.delete(AUTOMATION_EXECUTION_LATCH_KEY, ai_call_key, checkpoint_key)
        redis_client.close()
        await engine.dispose()
