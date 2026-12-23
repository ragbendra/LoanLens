"""The only code allowed to change a run's status (PRD 3.3)."""

from apps.audits.models import AuditRun, RunStatus

ALLOWED: dict[str, frozenset[str]] = {
    RunStatus.UPLOADED: frozenset({RunStatus.VALIDATING}),
    RunStatus.VALIDATING: frozenset({RunStatus.REJECTED, RunStatus.READY}),
    RunStatus.READY: frozenset({RunStatus.RUNNING}),
    RunStatus.RUNNING: frozenset(
        {RunStatus.COMPLETED, RunStatus.COMPLETED_WITH_ERRORS, RunStatus.FAILED}
    ),
}


class IllegalTransition(Exception):
    pass


def transition(run: AuditRun, to: RunStatus) -> None:
    if to not in ALLOWED.get(run.status, frozenset()):
        raise IllegalTransition(f"run {run.pk} cannot go from {run.status} to {to}")
    run.status = to
    run.save(update_fields=["status"])
