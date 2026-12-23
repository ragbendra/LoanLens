"""The upload page end to end: files in, findings or row errors out."""

from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from apps.ingestion.book import LOAN_COLUMNS, PAYMENT_COLUMNS, POSTING_COLUMNS
from apps.ingestion.reader import MAX_BYTES

LOAN = "L1,PL-24,120000.00,24,12,2026-01-05,2026-02-05"
PAID_IN_GRACE = "P1,L1,2026-02-07,11347.15,SUCCESS"
INTEREST = "X1,L1,2026-02-05,INTEREST_CHARGE,1,2400.00,,"
WRONG_PENALTY = "X2,L1,2026-02-07,PENAL_CHARGE,1,35.00,,"


def csv_file(name: str, columns: tuple[str, ...], *rows: str) -> SimpleUploadedFile:
    return SimpleUploadedFile(name, "\n".join((",".join(columns), *rows)).encode(), "text/csv")


def form_data(*postings: str, payment: str = PAID_IN_GRACE, **extra: Any) -> dict[str, Any]:
    return {
        "loans": csv_file("loans.csv", LOAN_COLUMNS, LOAN),
        "payments": csv_file("payments.csv", PAYMENT_COLUMNS, payment),
        "postings": csv_file("postings.csv", POSTING_COLUMNS, *postings),
        "as_of": "2026-03-01",
        "tolerance": "1.00",
        **extra,
    }


pytestmark = pytest.mark.django_db


@pytest.fixture
def audit(client: Client, django_capture_on_commit_callbacks):
    """Upload, let the tasks run, and return the run page."""

    def post(data: dict[str, Any]) -> Any:
        with django_capture_on_commit_callbacks(execute=True):
            response = client.post("/upload/", data)
        assert response.status_code == 302
        return client.get(response["Location"])

    return post


def htmx_post(client: Client, data: dict[str, Any]) -> Any:
    return client.post("/upload/", data, headers={"HX-Request": "true"})


def test_upload_page_offers_the_three_files(client: Client) -> None:
    page = client.get("/upload/").content.decode()

    for name in ("loans.csv", "payments.csv", "postings.csv"):
        assert name in page
    assert "Use synthetic data only." in page
    assert 'name="csrfmiddlewaretoken"' in page
    assert 'value="1.00"' in page


def test_a_planted_error_shows_on_screen(audit) -> None:
    response = audit(form_data(INTEREST, WRONG_PENALTY))
    page = response.content.decode()
    report = response.context["report"]

    assert (report.loans_checked, report.loans_with_errors) == (1, 1)
    assert "Penalty in grace period" in page
    assert "+₹35.00" in page
    assert "<!doctype html>" in page


def test_over_and_under_are_shown_apart_never_netted(audit) -> None:
    response = audit(form_data(WRONG_PENALTY))
    report = response.context["report"]

    assert (str(report.overcharged), str(report.undercharged)) == ("35.00", "2400.00")
    assert [str(f.difference) for f in response.context["page"]] == ["-2400.00", "35.00"]


def test_a_clean_book_says_there_is_nothing_to_report(audit) -> None:
    page = audit(form_data(INTEREST)).content.decode()

    assert "No differences above ₹1.00" in page


def test_htmx_success_sends_the_browser_to_the_run(client: Client) -> None:
    response = htmx_post(client, form_data(INTEREST, WRONG_PENALTY))

    assert response.status_code == 204
    assert response["HX-Redirect"].startswith("/runs/")


def test_a_running_run_polls_until_it_is_final(client: Client) -> None:
    location = client.post("/upload/", form_data(INTEREST))[
        "Location"
    ]  # tasks are not delivered here

    page = client.get(location).content.decode()
    fragment = client.get(location, headers={"HX-Request": "true"})

    assert 'hx-trigger="every 2s"' in page
    assert "0 of 1 loans" in page
    assert "HX-Refresh" not in fragment.headers


def test_another_session_cannot_see_the_run(client: Client) -> None:
    location = client.post("/upload/", form_data(INTEREST))["Location"]

    assert Client().get(location).status_code == 404


def test_a_bad_row_is_named_and_nothing_is_processed(client: Client) -> None:
    bad = "P1,L1,2026-02-07,-5,SUCCESS"

    response = client.post("/upload/", form_data(INTEREST, payment=bad))
    page = response.content.decode()

    assert "report" not in response.context
    assert "Nothing was processed." in page
    assert "must be greater than 0" in page
    assert "Has errors (1)" in page
    assert "Checked · 1 row" in page


def test_htmx_errors_update_the_file_badges_without_reloading(client: Client) -> None:
    bad = "P1,L1,2026-02-07,-5,SUCCESS"

    page = htmx_post(client, form_data(INTEREST, payment=bad)).content.decode()

    assert page.count('hx-swap-oob="true"') == 3
    assert "<form" not in page


def test_missing_files_are_asked_for_by_name(client: Client) -> None:
    page = client.post("/upload/", {"as_of": "2026-03-01", "tolerance": "1.00"}).content.decode()

    assert "Choose loans.csv." in page
    assert "Choose postings.csv." in page


@pytest.mark.parametrize("field", [{"tolerance": "-1"}, {"as_of": "not-a-date"}])
def test_bad_settings_are_explained(client: Client, field: dict[str, str]) -> None:
    response = client.post("/upload/", form_data(INTEREST, **field))

    assert response.context["form"].errors
    assert "report" not in response.context


def test_an_oversized_file_is_rejected(client: Client) -> None:
    big = SimpleUploadedFile("loans.csv", b"x" * (MAX_BYTES + 100))

    page = client.post("/upload/", form_data(INTEREST, loans=big)).content.decode()

    assert "is larger than 2 MB" in page


def test_upload_without_a_csrf_token_is_refused() -> None:
    client = Client(enforce_csrf_checks=True)

    assert client.post("/upload/", form_data(INTEREST)).status_code == 403


def test_other_methods_are_refused(client: Client) -> None:
    assert client.delete("/upload/").status_code == 405
