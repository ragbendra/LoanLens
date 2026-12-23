"""Ties a browser session to its own workspace. There are no accounts."""

from datetime import timedelta

from django.http import HttpRequest
from django.utils import timezone

from apps.products.models import Workspace
from apps.products.services import ensure_default_product

LIFETIME = timedelta(hours=24)


def current_workspace(request: HttpRequest) -> Workspace:
    if not request.session.session_key:
        request.session.create()
    key = request.session.session_key
    now = timezone.now()
    Workspace.objects.filter(session_key=key, expires_at__lte=now).delete()
    workspace, _ = Workspace.objects.get_or_create(
        session_key=key, defaults={"expires_at": now + LIFETIME}
    )
    ensure_default_product(workspace)
    return workspace
