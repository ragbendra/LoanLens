from celery import shared_task
from django.db import InterfaceError, OperationalError

from apps.audits import services


@shared_task(
    autoretry_for=(OperationalError, InterfaceError),  # transient only (PRD 10)
    retry_backoff=True,
    max_retries=3,
)
def audit_loan_task(run_id: int, loan_id: int) -> None:
    services.audit_one(run_id, loan_id)


@shared_task
def reap_stuck_runs_task() -> int:
    return services.reap_stuck_runs()


@shared_task
def delete_expired_workspaces_task() -> int:
    return services.delete_expired_workspaces()
