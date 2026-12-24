"""Fixed-window limits per session and per IP, counted in Redis (PRD 13)."""

import logging
from collections.abc import Callable
from functools import wraps
from typing import Any

import redis
from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

logger = logging.getLogger(__name__)

WINDOW_SECONDS = 3600


def client_ip(request: HttpRequest) -> str:
    """Behind proxies, only the address added by our own proxy can be trusted."""
    hops = settings.TRUSTED_PROXY_HOPS
    if hops:
        forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")
        chain = [part.strip() for part in forwarded if part.strip()]
        if len(chain) >= hops:
            return chain[-hops]
    return request.META.get("REMOTE_ADDR", "")


def seconds_to_wait(scope: str, request: HttpRequest) -> int | None:
    """Counts this request. Returns how long to wait if it is over either limit."""
    if not settings.RATE_LIMITS_ENABLED:
        return None
    if not request.session.session_key:
        request.session.create()
    per_session, per_ip = settings.RATE_LIMITS[scope]
    limits = (
        (f"ratelimit:{scope}:session:{request.session.session_key}", per_session),
        (f"ratelimit:{scope}:ip:{client_ip(request)}", per_ip),
    )
    try:
        with redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2) as client:
            for key, limit in limits:
                pipe = client.pipeline()
                pipe.set(key, 0, ex=WINDOW_SECONDS, nx=True)  # the expiry is set only once
                pipe.incr(key)
                if pipe.execute()[1] > limit:
                    return max(client.ttl(key), 1)
    except redis.RedisError:
        # A demo stays usable if the counter is down; the failure is logged.
        logger.exception("Rate limit check failed")
    return None


def limited(scope: str) -> Callable[..., Any]:
    """Limits the POSTs of a web view."""

    def decorate(view: Callable[..., HttpResponse]) -> Callable[..., HttpResponse]:
        @wraps(view)
        def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
            wait = seconds_to_wait(scope, request) if request.method == "POST" else None
            if wait is None:
                return view(request, *args, **kwargs)
            context = {"minutes": -(-wait // 60)}
            response = render(request, "web/429.html", context, status=429)
            response["Retry-After"] = str(wait)
            return response

        return wrapper

    return decorate
