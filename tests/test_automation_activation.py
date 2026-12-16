from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.enums import QueueStatus
from app.services.automation_orchestration import automation_execution_available
from app.services.exceptions import ConflictError
from app.services.queue import TelegramPublishingService

pytestmark = pytest.mark.asyncio


async def test_recorded_activation_cannot_open_closed_execution_gate():
    settings = Settings(automation_execution_enabled=True, automation_emergency_stop=False)
    assert automation_execution_available(settings) is False


async def test_explicit_activation_capability_can_open_shared_gate():
    settings = Settings(
        automation_execution_enabled=True,
        automation_emergency_stop=False,
        automation_workspace_activation_enabled=True,
        automation_ai_budget_enabled=True,
    )
    assert automation_execution_available(settings) is True


async def test_activation_capability_defaults_closed():
    settings = Settings(
        automation_execution_enabled=True,
        automation_emergency_stop=False,
        automation_ai_budget_enabled=True,
    )
    assert settings.automation_workspace_activation_enabled is False
    assert automation_execution_available(settings) is False


async def test_automation_owned_queue_item_is_blocked_at_publish_boundary(session, monkeypatch):
    service = TelegramPublishingService(session)
    item = SimpleNamespace(
        id=uuid4(),
        automation_owned=True,
        status=QueueStatus.SCHEDULED,
    )

    async def locked_item(_queue_id):
        return item

    async def stopped_gate():
        return False

    monkeypatch.setattr(service.queue_repo, "get_with_relations_for_update", locked_item)
    monkeypatch.setattr("app.services.queue.automation_side_effect_permitted", stopped_gate)

    with pytest.raises(ConflictError, match="Automation publishing is stopped"):
        await service._claim_publish(item.id)


async def test_automation_owned_queue_item_without_evidence_is_blocked_before_provider(
    session, monkeypatch
):
    service = TelegramPublishingService(session)
    item = SimpleNamespace(
        id=uuid4(),
        automation_owned=True,
        automation_run_item_id=None,
        affiliate_url_fingerprint=None,
        status=QueueStatus.SCHEDULED,
    )

    async def locked_item(_queue_id):
        return item

    async def open_gate():
        return True

    monkeypatch.setattr(service.queue_repo, "get_with_relations_for_update", locked_item)
    monkeypatch.setattr("app.services.queue.automation_side_effect_permitted", open_gate)

    with pytest.raises(ConflictError, match="Automation publishing evidence is incomplete"):
        await service._claim_publish(item.id)
