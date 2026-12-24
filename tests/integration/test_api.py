"""The REST API: the full flow, ownership, CSRF and the error shape."""

from typing import Any

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client

from apps.audits import services
from apps.findings.models import Finding
from tests.factories import book

pytestmark = pytest.mark.django_db
API = "/api/v1"


@pytest.fixture
def run_now(django_capture_on_commit_callbacks) -> Any:
    def start(client: Client, run_id: int) -> Any:
        with django_capture_on_commit_callbacks(execute=True):
            return client.post(f"{API}/runs/{run_id}/start/")

    return start


def files(loans: int = 2, payments: bytes | None = None) -> dict[str, SimpleUploadedFile]:
    loan_csv, payment_csv, posting_csv = book(loans)
    return {
        "loans": SimpleUploadedFile("loans.csv", loan_csv),
        "payments": SimpleUploadedFile("payments.csv", payments or payment_csv),
        "postings": SimpleUploadedFile("postings.csv", posting_csv),
    }


def upload(client: Client, **extra: Any) -> Any:
    return client.post(f"{API}/runs/", {**files(), "as_of": "2026-03-01", **extra})


@pytest.fixture
def finished(client: Client, run_now: Any) -> int:
    run_id = upload(client).json()["id"]
    run_now(client, run_id)
    return run_id


def test_upload_start_and_read_results(client: Client, run_now: Any) -> None:
    created = upload(client)
    assert (created.status_code, created.json()["status"]) == (201, "READY")
    run_id = created.json()["id"]

    assert run_now(client, run_id).status_code == 200
    assert run_now(client, run_id).json()["status"] == "COMPLETED"  # a repeat changes nothing

    assert client.get(f"{API}/runs/{run_id}/").json()["done_loans"] == 2
    totals = client.get(f"{API}/runs/{run_id}/summary/").json()
    assert (totals["overcharged"], totals["undercharged"]) == ("70.00", "0.00")
    found = client.get(f"{API}/runs/{run_id}/findings/", {"loan": "L2"}).json()
    assert found["count"] == 1
    assert found["results"][0]["difference"] == "35.00"
    loan = client.get(f"{API}/runs/{run_id}/loans/L1/").json()
    assert loan["schedule"]["emi"] == "11347.15"
    assert loan["payments"][0]["amount"] == "11347.15"
    export = client.get(f"{API}/runs/{run_id}/export.csv")
    assert export["Content-Type"] == "text/csv"
    assert b"PENAL_IN_GRACE" in export.content


def test_defaults_apply_when_date_and_tolerance_are_left_out(client: Client) -> None:
    response = client.post(f"{API}/runs/", files())

    assert response.json()["tolerance"] == "1.00"


def test_bad_rows_come_back_in_the_error_shape(client: Client) -> None:
    bad = b"payment_ref,loan_id,value_date,amount,status\nP1,L1,2026-02-07,-5,SUCCESS\n"

    response = client.post(f"{API}/runs/", {**files(), "payments": files(2, bad)["payments"]})

    error = response.json()["error"]
    assert (response.status_code, error["code"]) == (400, "VALIDATION_FAILED")
    assert error["details"] == [
        {"file": "payments.csv", "row": 2, "column": "amount", "reason": "must be greater than 0"}
    ]


def test_missing_files_are_named(client: Client) -> None:
    error = client.post(f"{API}/runs/", {}).json()["error"]

    assert {d["field"] for d in error["details"]} == {"loans", "payments", "postings"}


def test_sample_run_is_created_ready(client: Client) -> None:
    response = client.post(f"{API}/runs/sample/")

    assert (response.status_code, response.json()["total_loans"]) == (201, 200)


def test_results_wait_for_the_run_to_finish(client: Client) -> None:
    run_id = upload(client).json()["id"]

    response = client.get(f"{API}/runs/{run_id}/summary/")

    assert (response.status_code, response.json()["error"]["code"]) == (409, "NOT_READY")


def test_a_rejected_run_cannot_be_started(client: Client) -> None:
    from apps.audits.models import AuditRun

    client.post(f"{API}/runs/", {**files(), "payments": SimpleUploadedFile("p.csv", b"x")})

    response = client.post(f"{API}/runs/{AuditRun.objects.get().pk}/start/")

    assert (response.status_code, response.json()["error"]["code"]) == (409, "CONFLICT")


def test_review_status_and_note_can_be_changed_separately(client: Client, finished: int) -> None:
    finding = Finding.objects.filter(result__run_id=finished).first()
    url = f"{API}/findings/{finding.pk}/"

    client.patch(url, {"status": "CONFIRMED"}, content_type="application/json")
    response = client.patch(url, {"note": "checked"}, content_type="application/json")

    assert (response.json()["review_status"], response.json()["note"]) == ("CONFIRMED", "checked")
    bad = client.patch(url, {"status": "NOPE"}, content_type="application/json")
    assert bad.json()["error"]["details"][0]["field"] == "status"


def test_another_visitor_sees_nothing(client: Client, finished: int) -> None:
    finding = Finding.objects.filter(result__run_id=finished).first()
    other = Client()
    paths = ["", "summary/", "findings/", "loans/L1/", "export.csv"]

    for path in paths:
        response = other.get(f"{API}/runs/{finished}/{path}")
        assert response.status_code == 404, path
        assert response.json()["error"]["code"] == "NOT_FOUND"
    assert other.post(f"{API}/runs/{finished}/start/").status_code == 404
    patched = other.patch(
        f"{API}/findings/{finding.pk}/", {"note": "x"}, content_type="application/json"
    )
    assert patched.status_code == 404


def test_products_are_listed_and_versioned(client: Client) -> None:
    body = {
        "code": "PL-24",
        "name": "Personal term loan",
        "penal_rate": "18",
        "grace_days": 5,
        "bounce_fee": "250",
        "allocation_order": "CHARGES_FIRST",
    }

    created = client.post(f"{API}/products/", body, content_type="application/json")

    assert (created.status_code, created.json()["version"]) == (201, 2)
    (product,) = client.get(f"{API}/products/").json()
    assert [v["version"] for v in product["versions"]] in ([1, 2], [2, 1])
    bad = client.post(f"{API}/products/", {}, content_type="application/json")
    assert bad.status_code == 400


@pytest.mark.parametrize(
    "path", ["runs/", "runs/sample/", "runs/1/start/", "products/", "findings/1/"]
)
def test_every_write_needs_a_csrf_token(path: str) -> None:
    strict = Client(enforce_csrf_checks=True)
    method = strict.patch if path.startswith("findings") else strict.post

    response = method(f"{API}/{path}")

    assert (response.status_code, response.json()["error"]["code"]) == (403, "CSRF_FAILED")


def test_a_write_with_the_token_from_a_read_is_accepted(monkeypatch) -> None:
    monkeypatch.setattr(services, "_dispatch", lambda *_: None)
    strict = Client(enforce_csrf_checks=True)
    strict.get(f"{API}/products/")
    token = strict.cookies["csrftoken"].value

    response = strict.post(f"{API}/runs/sample/", headers={"X-CSRFToken": token})

    assert response.status_code == 201


def test_health_and_docs(client: Client) -> None:
    assert client.get(f"{API}/healthz").json() == {"database": True, "redis": True}
    schema = client.get(f"{API}/schema/")
    assert schema.status_code == 200
    assert b"/api/v1/runs/" in schema.content
    assert b"swagger" in client.get(f"{API}/docs/").content.lower()
