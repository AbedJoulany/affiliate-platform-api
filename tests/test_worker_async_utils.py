from __future__ import annotations

import asyncio

from app.worker import async_utils


async def _current_loop_id():
    return id(asyncio.get_running_loop())


def test_run_async_reuses_one_worker_loop(monkeypatch):
    async def dispose_async_engine():
        return None

    async def dispose_runtime_redis():
        return None

    monkeypatch.setattr(
        "app.core.database.dispose_async_engine", dispose_async_engine
    )
    monkeypatch.setattr(
        "app.services.automation_execution_gate.dispose_runtime_redis",
        dispose_runtime_redis,
    )
    async_utils.close_async_runner()

    try:
        first_loop_id = async_utils.run_async(_current_loop_id())
        second_loop_id = async_utils.run_async(_current_loop_id())
        assert second_loop_id == first_loop_id
    finally:
        async_utils.close_async_runner()


def test_worker_loop_can_be_closed_and_recreated(monkeypatch):
    async def dispose_async_engine():
        return None

    async def dispose_runtime_redis():
        return None

    monkeypatch.setattr(
        "app.core.database.dispose_async_engine", dispose_async_engine
    )
    monkeypatch.setattr(
        "app.services.automation_execution_gate.dispose_runtime_redis",
        dispose_runtime_redis,
    )
    async_utils.close_async_runner()

    try:
        first_loop_id = async_utils.run_async(_current_loop_id())
        async_utils.close_async_runner()
        second_loop_id = async_utils.run_async(_current_loop_id())
        assert second_loop_id != first_loop_id
    finally:
        async_utils.close_async_runner()
