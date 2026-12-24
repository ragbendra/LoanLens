"""HTTPS settings and the pages shown when something goes wrong."""

from typing import Any

import pytest
from django.template.loader import render_to_string
from django.test import Client

pytestmark = pytest.mark.django_db


def test_https_only_redirects_pages_but_not_the_health_check(settings: Any) -> None:
    settings.SECURE_SSL_REDIRECT = True

    assert Client().get("/method/").status_code == 301
    assert Client().get("/healthz").status_code == 200


def test_a_missing_page_is_explained(client: Client) -> None:
    response = client.get("/runs/999999/")

    assert response.status_code == 404
    assert b"deleted after 24 hours" in response.content


@pytest.mark.parametrize("template", ["403.html", "500.html"])
def test_error_pages_render_without_any_context(template: str) -> None:
    assert "Back to the start" in render_to_string(template)
