import pytest

from config.celery import app


@pytest.fixture(autouse=True)
def eager_celery():
    """Tasks run inline, so no worker is needed. Delivery is still explicit in the tests."""
    app.conf.task_always_eager = True
    app.conf.task_eager_propagates = True
    yield
    app.conf.task_always_eager = False
