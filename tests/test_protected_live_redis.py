import os
from uuid import uuid4

import pytest
from redis import Redis
from redis.exceptions import RedisError


def test_python_redis_client_can_set_verify_and_remove_latch():
    url = os.environ.get("PHASE7B_REDIS_URL", "redis://127.0.0.1:6379/15")
    client = Redis.from_url(url, decode_responses=True)
    key = f"protected-live-test:{uuid4()}"
    try:
        try:
            client.ping()
        except RedisError:
            pytest.skip("Disposable Redis service is unavailable")
        assert client.set(key, "enabled") is True
        assert client.get(key) == "enabled"
        assert client.delete(key) == 1
        assert client.get(key) is None
    finally:
        client.delete(key)
        client.close()
