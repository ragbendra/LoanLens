from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_GET

from apps.web import health


@require_GET
def healthz(request: HttpRequest) -> JsonResponse:
    checks = {"database": health.database_ok(), "redis": health.redis_ok()}
    return JsonResponse(checks, status=200 if all(checks.values()) else 503)
