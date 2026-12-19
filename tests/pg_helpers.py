from __future__ import annotations

import os

import psycopg
import pytest


def test_database_url() -> str:
    return os.environ.get(
        "CONTROL_PLANE_TEST_DATABASE_URL",
        "postgresql://test:test@127.0.0.1:55432/test",
    )


def require_database() -> str:
    url = test_database_url()
    try:
        with psycopg.connect(url, connect_timeout=2):
            pass
    except Exception as exc:  # noqa: BLE001 - explicit integration skip condition
        pytest.skip(
            f"PostgreSQL test database unavailable at {url}: {exc}"
        )
    return url
