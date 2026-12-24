import pytest

from config.celery import app


@pytest.fixture(autouse=True)
def no_rate_limits(settings):
    """Off by default, so tests do not share counters; the rate limit tests switch it on."""
    settings.RATE_LIMITS_ENABLED = False


@pytest.fixture(autouse=True)
def eager_celery():
    """Tasks run inline, so no worker is needed. Delivery is still explicit in the tests."""
    app.conf.task_always_eager = True
    app.conf.task_eager_propagates = True
    yield
    app.conf.task_always_eager = False
