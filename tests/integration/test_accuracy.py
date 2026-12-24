from decimal import Decimal

import pytest
from django.test import Client

from apps.products.models import ProductVersion, Workspace
from apps.products.services import add_version
from apps.web.sample import create_sample_run
from datagen import evaluate
from engine.types import ProductRules
from tests.factories import workspace


def test_committed_results_match_a_fresh_evaluation() -> None:
    # If this fails after an engine change, run `make evaluate` and review the difference.
    assert evaluate.RESULTS.read_text(encoding="utf-8") == evaluate.render(evaluate.evaluate())


def test_accuracy_page_shows_the_measured_figures(client: Client) -> None:
    response = client.get("/accuracy/")
    results = response.context["r"]
    page = response.content.decode()

    assert f"{results['recall']}%" in page
    assert "partly show the code agrees with itself" in page
    assert results["clean_false_alarms"] == 0


def test_a_missed_error_within_tolerance_is_explained() -> None:
    results = evaluate.evaluate(seeds=(42,))

    assert any("tolerance" in m["reason"] for m in results["missed"])


@pytest.mark.django_db
def test_editing_the_product_does_not_change_the_sample() -> None:
    owner: Workspace = workspace()
    add_version(owner, "PL-24", "Changed", ProductRules(Decimal("36"), 0))

    run = create_sample_run(owner)

    used = set(run.loans.values_list("product_version__version", flat=True))
    assert used == {1}
    assert ProductVersion.objects.filter(product__workspace=owner).count() == 2
