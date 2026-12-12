"""Fail-closed Redis latch operations for the protected live-cycle workflow."""

from __future__ import annotations

import argparse
import os

import redis


LATCH_KEY = "product-a:automation:execution-enabled"
LATCH_VALUE = "enabled"


def client() -> redis.Redis:
    return redis.Redis.from_url(
        os.environ["CELERY_BROKER_URL"],
        decode_responses=True,
        socket_connect_timeout=5,
        socket_timeout=5,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("set", "delete", "assert-absent"))
    operation = parser.parse_args().operation
    redis_client = client()
    try:
        if operation == "set":
            if not redis_client.set(LATCH_KEY, LATCH_VALUE):
                raise SystemExit("Redis latch was not created")
            if redis_client.get(LATCH_KEY) != LATCH_VALUE:
                raise SystemExit("Redis latch value could not be verified")
            print("latch=enabled")
        elif operation == "delete":
            redis_client.delete(LATCH_KEY)
        elif redis_client.get(LATCH_KEY) is not None:
            raise SystemExit("Redis latch remains present")
        if operation == "delete":
            print("latch=deleted")
        elif operation == "assert-absent":
            print("latch=absent")
    finally:
        redis_client.close()


if __name__ == "__main__":
    main()
