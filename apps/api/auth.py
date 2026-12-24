"""CSRF for a session API with no logins (PRD 13).

DRF only checks CSRF for signed-in users. Visitors here are never signed in, so this
checks every write itself, and hands out the cookie on every read.
"""

from typing import Any

from django.middleware.csrf import CsrfViewMiddleware, get_token
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import SAFE_METHODS
from rest_framework.request import Request


class AnonymousCsrf(BaseAuthentication):
    def authenticate(self, request: Request) -> None:
        raw = request._request
        if request.method in SAFE_METHODS:
            get_token(raw)
            return None
        check = CsrfViewMiddleware(lambda _: None)
        check.process_request(raw)
        if check.process_view(raw, None, (), {}):
            raise PermissionDenied("CSRF token missing or incorrect.", code="csrf_failed")
        return None


class AnonymousCsrfSchema(OpenApiAuthenticationExtension):
    """Tells the API docs which header a write needs."""

    target_class = "apps.api.auth.AnonymousCsrf"
    name = "csrfToken"

    def get_security_definition(self, auto_schema: Any) -> dict[str, str]:
        return {"type": "apiKey", "in": "header", "name": "X-CSRFToken"}
