import json
from datetime import UTC, datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import ValidationError

import iop
from app.ai.gemini_provider import GeminiProvider
from app.aliexpress.client import AliExpressAffiliateClient
from app.aliexpress.exceptions import AliExpressRateLimitError
from app.aliexpress.schemas import AliExpressProductData
from app.core.config import Settings
from app.models.automation_activation import WorkspaceAutomationActivation
from app.models.automation_run import AutomationRun, AutomationRunItem
from app.schemas.discovery import ProductDiscoveryQuery
from app.services.automation_evidence import affiliate_url_fingerprint
from app.services.automation_orchestration import bounded_policy_matches
from app.services.exceptions import AIProviderError, ConflictError, TelegramPublishError
from app.services.product_discovery import ProductDiscoveryService
from app.services.queue import TelegramPublishingService
from tests.factories.queue_publishing import create_attempt, create_publishable_queue_item

CTA = "https://affiliate.example/offer?tracking=a%2Bb&source=x%26y"


def test_policy_drift_fails_closed():
    policy = SimpleNamespace(
        frequency="daily",
        preferred_time_local=time(18),
        products_per_run=1,
        posts_per_day=1,
        ai_provider="gemini",
        content_language="ar",
        provider="telegram",
    )
    assert bounded_policy_matches(policy, "Asia/Jerusalem")
    assert not bounded_policy_matches(policy, "UTC")
    for key, value in dict(
        preferred_time_local=time(19),
        products_per_run=2,
        posts_per_day=2,
        ai_provider="openai",
        content_language="en",
        provider="facebook",
    ).items():
        changed = SimpleNamespace(**{**vars(policy), key: value})
        assert not bounded_policy_matches(changed, "Asia/Jerusalem")
    with pytest.raises(ValidationError):
        Settings(automation_bounded_discovery_page_size=21)


@pytest.mark.parametrize("bounded,expected", [(True, 20), (False, 21)])
async def test_cap_before_persistence(bounded, expected):
    products = [
        AliExpressProductData(
            aliexpress_product_id=str(i),
            title=f"Product {i}",
            image_url="https://example.com/item.jpg",
            promotion_url=CTA,
            sales=i,
        )
        for i in range(21)
    ]
    client = SimpleNamespace(settings=Settings())
    importer = AsyncMock()
    importer.upsert_many.return_value = (expected, 0)
    service = ProductDiscoveryService(client, importer, bounded=bounded)
    meta = SimpleNamespace(
        current_count=21,
        http_status=200,
        total_count=21,
        total_pages=2,
        current_page=1,
        page_size=20,
        is_finished=False,
    )
    service._fetch_by_mode = AsyncMock(return_value=(products, meta))
    result = await service.discover(ProductDiscoveryQuery(persist=True))
    service._fetch_by_mode.assert_awaited_once()
    imported = importer.upsert_many.await_args.args[0]
    assert len(result.products) == len(imported) == expected
    assert {p.aliexpress_product_id for p in imported} == {str(i) for i in range(expected)}
    assert result.diagnostics.raw_product_count == 21


async def test_provider_failures_are_single_attempt(monkeypatch):
    settings = Settings(automation_bounded_mode_enabled=True, aliexpress_max_retries=3)
    client = AliExpressAffiliateClient(settings=settings)
    client._execute_once = AsyncMock(side_effect=AliExpressRateLimitError("synthetic"))
    with pytest.raises(AliExpressRateLimitError):
        await client._execute_with_retries(object())
    client._execute_once.assert_awaited_once()
    send = AsyncMock(side_effect=httpx.ReadTimeout("synthetic"))
    monkeypatch.setattr(httpx.AsyncClient, "post", send)
    with pytest.raises(AIProviderError):
        await GeminiProvider(api_key="synthetic").generate_content_with_usage(
            "fixture", max_output_tokens=32
        )
    send.assert_awaited_once()


@pytest.mark.parametrize("method", ["GET", "POST"])
def test_signed_discovery_does_not_follow_redirects_or_log_keys(method, monkeypatch, caplog):
    calls = []

    def redirect(*args, **kwargs):
        calls.append(kwargs["allow_redirects"])
        return SimpleNamespace(status_code=307)

    monkeypatch.setattr("iop.base.requests." + method.lower(), redirect)
    client = iop.IopClient("https://example.invalid", "private-marker", "synthetic")
    with pytest.raises(ValueError, match="redirect"):
        client.execute(iop.IopRequest("synthetic", method))
    assert calls == [False]
    assert "private-marker" not in caplog.text


@pytest.fixture
async def delivery(session, monkeypatch):
    item = await create_publishable_queue_item(session)
    now = datetime.now(UTC)
    run = AutomationRun(
        workspace_id=item.workspace_id,
        policy_id=uuid4(),
        policy_revision=1,
        local_date=now.astimezone(ZoneInfo("Asia/Jerusalem")).date(),
        scheduled_for=now,
        status="running",
        bounded_mode=True,
        selected_count=1,
    )
    session.add(run)
    await session.flush()
    checkpoint = AutomationRunItem(
        run_id=run.id,
        selection_rank=1,
        queue_item_id=item.id,
        affiliate_url_snapshot=CTA,
        affiliate_url_fingerprint=affiliate_url_fingerprint(CTA),
    )
    session.add(checkpoint)
    session.add(
        WorkspaceAutomationActivation(
            workspace_id=item.workspace_id,
            policy_revision=1,
            active=True,
            changed_by_id=uuid4(),
            changed_at=now,
            reason="test",
        )
    )
    await session.flush()
    item.automation_owned = True
    item.automation_run_item_id = checkpoint.id
    item.button_url = CTA
    item.affiliate_url_fingerprint = checkpoint.affiliate_url_fingerprint
    await session.flush()
    settings = Settings(
        automation_bounded_mode_enabled=True,
        automation_workspace_activation_enabled=True,
        automation_bounded_workspace_id=item.workspace_id,
        automation_bounded_destination_id=item.channel_id,
        telegram_max_retries=3,
    )
    monkeypatch.setattr("app.services.queue.get_settings", lambda: settings)
    monkeypatch.setattr("app.telegram.publisher.get_settings", lambda: settings)
    monkeypatch.setattr(
        "app.services.queue.automation_side_effect_permitted", AsyncMock(return_value=True)
    )
    service = TelegramPublishingService(session)
    service.publisher.bot_token = "synthetic"
    send = AsyncMock(
        return_value=httpx.Response(
            200,
            json={
                "ok": True,
                "result": {"message_id": 123, "chat": {"id": 456}},
            },
        )
    )
    monkeypatch.setattr(httpx.AsyncClient, "post", send)
    return item, service, send, checkpoint


@pytest.mark.parametrize("photo,limit", [(False, 4096), (True, 1024)])
async def test_one_physical_send_with_exact_cta(delivery, session, photo, limit):
    item, service, send, _ = delivery
    item.image_url = "https://example.org/photo" if photo else None
    item.content = "ض" * (limit + 1)
    await session.flush()
    with pytest.raises(ConflictError, match="one Telegram"):
        await service.publish_queue_item(item.id)
    send.assert_not_called()
    item.content = "ض" * limit
    await session.flush()
    await service.publish_queue_item(item.id)
    send.assert_awaited_once()
    payload = send.await_args.kwargs["json"]
    assert payload["caption" if photo else "text"] == "ض" * limit
    assert json.loads(payload["reply_markup"])["inline_keyboard"][0][0]["url"] == CTA


@pytest.mark.parametrize("status", ["started", "failed", "succeeded"])
async def test_no_replay_even_after_hash_and_ttl_change(delivery, session, status):
    item, service, send, _ = delivery
    await create_attempt(
        session, item.id, status=status, expires_at=datetime.now(UTC) - timedelta(days=1)
    )
    with pytest.raises(ConflictError, match="already has"):
        await service.publish_queue_item(item.id)
    send.assert_not_called()


async def test_telegram_timeout_is_terminal(delivery):
    item, service, send, _ = delivery
    send.side_effect = httpx.ReadTimeout("uncertain")
    with pytest.raises(TelegramPublishError):
        await service.publish_queue_item(item.id, mark_transport_failure_terminal=True)
    attempt = await service.attempt_repo.latest_attempt(item.id)
    assert attempt.status == "started"
    with pytest.raises(ConflictError):
        await service.publish_queue_item(item.id)
    send.assert_awaited_once()


async def test_queue_cannot_replace_original_affiliate_link(delivery, session):
    item, service, send, _ = delivery
    item.button_url = "https://example.org/replaced"
    item.affiliate_url_fingerprint = affiliate_url_fingerprint(item.button_url)
    await session.flush()
    with pytest.raises(ConflictError):
        await service.publish_queue_item(item.id)
    send.assert_not_called()


async def test_second_queue_record_cannot_consume_the_same_run(delivery, session):
    item, service, send, checkpoint = delivery
    other = await create_publishable_queue_item(session, channel=item.channel)
    sibling = AutomationRunItem(
        run_id=checkpoint.run_id, selection_rank=2, queue_item_id=other.id
    )
    session.add(sibling)
    await session.flush()
    other.automation_run_item_id = sibling.id
    other.automation_owned = True
    await create_attempt(session, other.id, status="succeeded")
    with pytest.raises(ConflictError, match="already has"):
        await service.publish_queue_item(item.id)
    send.assert_not_called()
