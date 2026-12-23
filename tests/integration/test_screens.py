"""Sample run, dashboard filters, loan page, review, export and products."""

import csv
import io
from typing import Any

import pytest
from django.test import Client

from apps.audits.models import AuditRun, RunStatus
from apps.findings.models import Finding, ReviewStatus
from apps.findings.services import safe_cell
from datagen.__main__ import main as datagen_main
from datagen.generate import generate
from tests.factories import book

pytestmark = pytest.mark.django_db
HX = {"HX-Request": "true"}


@pytest.fixture
def small_sample(monkeypatch):
    """40 loans are enough for every error type and keep the tests quick."""
    from apps.web import sample

    planted = generate(loans=40, seed=3, error_rate=0.5)
    monkeypatch.setattr(sample, "sample_book", lambda: planted)


@pytest.fixture
def run(client: Client, small_sample, django_capture_on_commit_callbacks) -> AuditRun:
    with django_capture_on_commit_callbacks(execute=True):
        response = client.post("/runs/sample/")
    assert response.status_code == 302
    return AuditRun.objects.get()


def test_landing_shows_a_computed_finding_and_the_sample_button(client: Client) -> None:
    page = client.get("/").content.decode()

    assert "Try sample loan book" in page
    assert "Penalty in grace period" in page
    assert "Grace is 3 days" in page


def test_three_steps_from_landing_to_a_finding(client: Client, run: AuditRun) -> None:
    assert run.status == RunStatus.COMPLETED
    dashboard = client.get(f"/runs/{run.pk}/")
    first = dashboard.context["page"].object_list[0]
    loan = client.get(f"/runs/{run.pk}/loans/{first.result.loan.loan_ref}/").content.decode()
    finding = client.get(f"/findings/{first.pk}/", headers=HX).content.decode()

    assert "Variance strip" in dashboard.content.decode()
    assert "Expected schedule and working" in loan
    assert "÷ 12" in finding and "Lender's postings" in finding
    assert "<!doctype" not in finding


def test_filters_and_search_narrow_the_table(client: Client, run: AuditRun) -> None:
    everything = client.get(f"/runs/{run.pk}/").context["page"].paginator.count

    by_type = client.get(f"/runs/{run.pk}/?type=RATE_MISMATCH&severity=LOW")
    none = client.get(f"/runs/{run.pk}/?loan=nope", headers=HX | {"HX-Target": "findings"})

    assert by_type.context["page"].paginator.count < everything
    assert all(f.code == "RATE_MISMATCH" for f in by_type.context["page"])
    assert "No findings match" in none.content.decode()
    assert "<!doctype" not in none.content.decode()


def test_review_saves_status_and_note(client: Client, run: AuditRun) -> None:
    finding = Finding.objects.first()
    url = f"/findings/{finding.pk}/"

    saved = client.post(url, {"status": "CONFIRMED", "note": " checked "}, headers=HX)
    plain = client.post(url, {"status": "EXPLAINED", "note": "x"})
    bad = client.post(url, {"status": "WRONG", "note": ""}, headers=HX)
    long = client.post(url, {"status": "OPEN", "note": "x" * 1001}, headers=HX)

    finding.refresh_from_db()
    assert "✓ Saved" in saved.content.decode()
    assert plain.status_code == 302
    assert "status must be one of" in bad.content.decode()
    assert "at most 1000" in long.content.decode()
    assert (finding.review_status, finding.note) == (ReviewStatus.EXPLAINED, "x")


def test_export_has_a_row_per_finding_and_defuses_formulas(client: Client, run: AuditRun) -> None:
    finding = Finding.objects.filter(difference__lt=0).first()
    finding.note = "=HYPERLINK(1)"
    finding.save()

    response = client.get(f"/runs/{run.pk}/export.csv")
    rows = list(csv.DictReader(io.StringIO(response.content.decode())))

    assert len(rows) == Finding.objects.count()
    assert response["Content-Type"] == "text/csv"
    assert "'=HYPERLINK(1)" in [r["note"] for r in rows]
    assert any(r["difference"].startswith("-") for r in rows)  # numbers stay numbers
    assert [safe_cell(v) for v in ("+a", "@a", "-a", "\ta", "a")] == [
        "'+a",
        "'@a",
        "'-a",
        "'\ta",
        "a",
    ]


@pytest.mark.parametrize("path", ["", "export.csv", "loans/LN-0001/"])
def test_another_session_gets_404(run: AuditRun, path: str) -> None:
    other = Client()

    assert other.get(f"/runs/{run.pk}/{path}").status_code == 404
    assert other.get(f"/findings/{Finding.objects.first().pk}/").status_code == 404


def test_editing_a_product_never_changes_a_finished_run(client: Client, run: AuditRun) -> None:
    before = sorted(Finding.objects.values_list("pk", "difference"))
    form: dict[str, Any] = {
        "code": "PL-24",
        "name": "ignored",
        "penal_rate": "36",
        "grace_days": "0",
        "bounce_fee": "100",
        "allocation_order": "CHARGES_FIRST",
    }

    assert client.post("/products/", form).status_code == 302
    page = client.get("/products/").content.decode()

    assert "v2" in page and "CHARGES_FIRST" in page
    assert sorted(Finding.objects.values_list("pk", "difference")) == before
    assert run.loans.first().product_version.version == 1
    assert "v2" in client.get("/upload/").content.decode()


def test_a_bad_product_is_explained(client: Client) -> None:
    page = client.post("/products/", {"code": "a b"}).content.decode()

    assert "Use letters, digits" in page


def test_method_page_states_the_limits(client: Client) -> None:
    assert "not a compliance certification" in client.get("/method/").content.decode()


def test_a_failed_loan_is_reported_and_the_rest_still_show(
    client: Client, monkeypatch, django_capture_on_commit_callbacks
) -> None:
    from django.core.files.uploadedfile import SimpleUploadedFile

    from apps.audits import services

    real = services.audit_loan

    def poisoned(terms, rules, payments, *rest):
        if payments[0].ref == "P-L2":
            raise ZeroDivisionError
        return real(terms, rules, payments, *rest)

    monkeypatch.setattr(services, "audit_loan", poisoned)
    files = dict(zip(("loans", "payments", "postings"), book(2), strict=True))
    data = {k: SimpleUploadedFile(f"{k}.csv", v) for k, v in files.items()}
    with django_capture_on_commit_callbacks(execute=True):
        location = client.post("/upload/", data | {"as_of": "2026-03-01", "tolerance": "1"})[
            "Location"
        ]

    assert "1 of 2 loans could not be audited" in client.get(location).content.decode()
    assert "could not be audited" in client.get(f"{location}loans/L2/").content.decode()


def test_datagen_writes_the_four_files(tmp_path) -> None:
    datagen_main(["--loans", "20", "--error-rate", "0.5", "--out", str(tmp_path)])

    assert sorted(p.name for p in tmp_path.iterdir()) == [
        "ground_truth.csv",
        "loans.csv",
        "payments.csv",
        "postings.csv",
    ]


def test_the_same_seed_gives_the_same_book() -> None:
    assert generate(10, 1, 0.5) == generate(10, 1, 0.5)
