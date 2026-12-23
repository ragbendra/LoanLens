"""Every run owns a private copy of its data, so a finished run stays reproducible."""

from django.db import models

from apps.products.models import ProductVersion, Workspace


class RunStatus(models.TextChoices):
    UPLOADED = "UPLOADED"
    VALIDATING = "VALIDATING"
    REJECTED = "REJECTED"
    READY = "READY"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    COMPLETED_WITH_ERRORS = "COMPLETED_WITH_ERRORS"
    FAILED = "FAILED"


class AuditRun(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="runs")
    status = models.CharField(max_length=24, choices=RunStatus, default=RunStatus.UPLOADED)
    as_of = models.DateField()
    tolerance = models.DecimalField(max_digits=14, decimal_places=2)
    total_loans = models.PositiveIntegerField(default=0)
    done_loans = models.PositiveIntegerField(default=0)
    failed_loans = models.PositiveIntegerField(default=0)
    input_hash = models.CharField(max_length=64, blank=True)
    heartbeat_at = models.DateTimeField(null=True, blank=True)  # last progress or dispatch
    reap_count = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=RunStatus.values), name="run_status_known"
            )
        ]
        indexes = [models.Index(fields=["status", "heartbeat_at"])]

    def __str__(self) -> str:
        return f"run {self.pk} ({self.status})"

    @property
    def finished(self) -> bool:
        return self.status in (
            RunStatus.COMPLETED,
            RunStatus.COMPLETED_WITH_ERRORS,
            RunStatus.FAILED,
            RunStatus.REJECTED,
        )


class Loan(models.Model):
    run = models.ForeignKey(AuditRun, on_delete=models.CASCADE, related_name="loans")
    loan_ref = models.CharField(max_length=40)
    product_version = models.ForeignKey(ProductVersion, on_delete=models.RESTRICT)
    principal = models.DecimalField(max_digits=14, decimal_places=2)
    annual_rate = models.DecimalField(max_digits=7, decimal_places=4)
    tenure_months = models.PositiveSmallIntegerField()
    disbursement_date = models.DateField()
    first_due_date = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "loan_ref"], name="loan_per_run")]

    def __str__(self) -> str:
        return self.loan_ref


class Payment(models.Model):
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="payments")
    ref = models.TextField()
    value_date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    status = models.CharField(max_length=10)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["loan", "ref"], name="payment_per_loan")]

    def __str__(self) -> str:
        return self.ref


class Posting(models.Model):
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="postings")
    ref = models.TextField()
    date = models.DateField()
    type = models.CharField(max_length=20)
    installment_no = models.PositiveSmallIntegerField(null=True)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    payment_ref = models.TextField(blank=True)
    reverses_ref = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["loan", "ref"], name="posting_per_loan")]

    def __str__(self) -> str:
        return self.ref


class LoanResult(models.Model):
    class State(models.TextChoices):
        DONE = "DONE"
        FAILED = "FAILED"

    run = models.ForeignKey(AuditRun, on_delete=models.CASCADE, related_name="results")
    loan = models.ForeignKey(Loan, on_delete=models.CASCADE, related_name="results")
    state = models.CharField(max_length=8, choices=State)
    expected_schedule = models.JSONField(default=dict)
    trace = models.JSONField(default=dict)
    error = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["run", "loan"], name="one_result_per_loan")]

    def __str__(self) -> str:
        return f"result {self.loan_id} ({self.state})"
