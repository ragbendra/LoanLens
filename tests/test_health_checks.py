"""The real checks behind /healthz, including what happens when a service is down."""

from typing import Any

import pytest
from django.db import OperationalError

from apps.web import health


@pytest.mark.django_db
def test_database_check_passes_with_a_real_database() -> None:
    assert health.database_ok() is True


def test_database_check_fails_and_logs_when_the_database_is_unreachable(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse() -> None:
        raise OperationalError("connection refused")

    monkeypatch.setattr(health.connection, "cursor", refuse)

    assert health.database_ok() is False
    assert "Database health check failed" in caplog.text


def test_redis_check_passes_with_a_real_server() -> None:
    assert health.redis_ok() is True


def test_redis_check_fails_and_logs_when_redis_is_unreachable(
    settings: Any, caplog: pytest.LogCaptureFixture
) -> None:
    settings.REDIS_URL = "redis://127.0.0.1:1/0"  # nothing listens on port 1

    assert health.redis_ok() is False
    assert "Redis health check failed" in caplog.text
