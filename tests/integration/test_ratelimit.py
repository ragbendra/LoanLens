"""Uploads and run starts are limited per session and per IP (PRD 13)."""

from typing import Any

import pytest
import redis
from django.test import Client, RequestFactory

from apps.audits import services
from apps.web import ratelimit

pytestmark = pytest.mark.django_db


@pytest.fixture
def limits(settings: Any) -> Any:
    settings.RATE_LIMITS_ENABLED = True
    settings.RATE_LIMITS = {"upload": (2, 100), "start": (1, 100)}
    with redis.Redis.from_url(settings.REDIS_URL) as client:
        for key in client.scan_iter("ratelimit:*"):
            client.delete(key)
    return settings


@pytest.fixture(autouse=True)
def no_workers(monkeypatch) -> None:
    monkeypatch.setattr(services, "_dispatch", lambda *_: None)


def test_the_sample_button_is_limited(client: Client, limits: Any) -> None:
    assert client.post("/runs/sample/").status_code != 429

    response = client.post("/runs/sample/")

    assert response.status_code == 429
    assert int(response["Retry-After"]) > 0
    assert b"Too many audits" in response.content


def test_reading_the_upload_page_is_never_limited(client: Client, limits: Any) -> None:
    assert [client.get("/upload/").status_code for _ in range(5)] == [200] * 5
    assert [client.post("/upload/").status_code for _ in range(3)] == [200, 200, 429]


def test_the_api_answers_in_the_error_shape(client: Client, limits: Any) -> None:
    client.post("/api/v1/runs/sample/")

    response = client.post("/api/v1/runs/sample/")

    assert (response.status_code, response.json()["error"]["code"]) == (429, "THROTTLED")


def test_dropping_cookies_does_not_escape_the_ip_limit(limits: Any) -> None:
    limits.RATE_LIMITS = {"upload": (100, 2), "start": (100, 100)}

    codes = [Client().post("/upload/").status_code for _ in range(3)]

    assert codes == [200, 200, 429]


@pytest.mark.parametrize(
    ("hops", "forwarded", "expected"),
    [(0, "1.1.1.1", "127.0.0.1"), (1, "6.6.6.6, 2.2.2.2", "2.2.2.2"), (1, "", "127.0.0.1")],
)
def test_forwarded_addresses_are_trusted_only_from_our_proxy(
    settings: Any, hops: int, forwarded: str, expected: str
) -> None:
    settings.TRUSTED_PROXY_HOPS = hops
    request = RequestFactory().get("/", HTTP_X_FORWARDED_FOR=forwarded)

    assert ratelimit.client_ip(request) == expected


def test_a_broken_counter_does_not_block_visitors(client: Client, limits: Any) -> None:
    limits.REDIS_URL = "redis://127.0.0.1:1/0"

    assert client.post("/upload/").status_code == 200
