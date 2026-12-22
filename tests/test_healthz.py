import pytest
from django.test import Client

from apps.web import health


@pytest.mark.django_db
def test_healthz_is_ok_with_real_services(client: Client) -> None:
    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"database": True, "redis": True}


def test_healthz_returns_503_when_a_service_is_down(
    client: Client, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(health, "database_ok", lambda: True)
    monkeypatch.setattr(health, "redis_ok", lambda: False)

    response = client.get("/healthz")

    assert response.status_code == 503
    assert response.json() == {"database": True, "redis": False}


def test_healthz_rejects_post(client: Client) -> None:
    assert client.post("/healthz").status_code == 405
