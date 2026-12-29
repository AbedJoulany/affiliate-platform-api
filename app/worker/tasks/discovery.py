from app.aliexpress.client import AliExpressAffiliateClient
from app.core.config import get_settings
from app.core.database import get_async_session_maker
from app.services.automation_execution_gate import (
    automation_execution_available,
    automation_execution_permitted,
)
from app.services.product_discovery_persistence import ProductDiscoveryPersistenceService
from app.worker.async_utils import run_async
from app.worker.celery_app import celery_app


async def _scheduler_execution_permitted() -> bool:
    return automation_execution_available() and await automation_execution_permitted(True)


async def _refresh_hot_products() -> dict:
    session_maker = get_async_session_maker()
    client = AliExpressAffiliateClient()

    async with session_maker() as session:
        service = ProductDiscoveryPersistenceService(session, client)
        result = await service.refresh_hot_products()
        await session.commit()
    return result


async def _refresh_trending_products() -> dict:
    session_maker = get_async_session_maker()
    client = AliExpressAffiliateClient()

    async with session_maker() as session:
        service = ProductDiscoveryPersistenceService(session, client)
        result = await service.refresh_trending_products()
        await session.commit()
    return result


async def _refresh_categories() -> dict:
    session_maker = get_async_session_maker()
    client = AliExpressAffiliateClient()

    async with session_maker() as session:
        service = ProductDiscoveryPersistenceService(session, client)
        result = await service.refresh_categories()
        await session.commit()
    return result


@celery_app.task(name="app.worker.tasks.discovery.refresh_hot_products")
def refresh_hot_products() -> dict:
    current = get_settings()
    if current.automation_bounded_mode_enabled:
        return {"status": "disabled_bounded_mode"}
    if getattr(current, "automation_pilot_mode_enabled", False):
        return {"status": "disabled_scheduler_separation"}
    if not run_async(_scheduler_execution_permitted()):
        return {"status": "disabled_execution_gate"}
    return run_async(_refresh_hot_products())


@celery_app.task(name="app.worker.tasks.discovery.refresh_trending_products")
def refresh_trending_products() -> dict:
    current = get_settings()
    if current.automation_bounded_mode_enabled:
        return {"status": "disabled_bounded_mode"}
    if getattr(current, "automation_pilot_mode_enabled", False):
        return {"status": "disabled_scheduler_separation"}
    if not run_async(_scheduler_execution_permitted()):
        return {"status": "disabled_execution_gate"}
    return run_async(_refresh_trending_products())


@celery_app.task(name="app.worker.tasks.discovery.refresh_categories")
def refresh_categories() -> dict:
    current = get_settings()
    if current.automation_bounded_mode_enabled:
        return {"status": "disabled_bounded_mode"}
    if getattr(current, "automation_pilot_mode_enabled", False):
        return {"status": "disabled_scheduler_separation"}
    if not run_async(_scheduler_execution_permitted()):
        return {"status": "disabled_execution_gate"}
    return run_async(_refresh_categories())
