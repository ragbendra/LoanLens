from django.db import models

from apps.audits.models import LoanResult
from engine.types import FindingCode, Severity


class ReviewStatus(models.TextChoices):
    OPEN = "OPEN", "Open"
    CONFIRMED = "CONFIRMED", "Confirmed"
    FALSE_POSITIVE = "FALSE_POSITIVE", "False positive"
    EXPLAINED = "EXPLAINED", "Explained"


class Finding(models.Model):
    result = models.ForeignKey(LoanResult, on_delete=models.CASCADE, related_name="findings")
    code = models.CharField(max_length=24, choices=[(c.value, c.label) for c in FindingCode])
    severity = models.CharField(max_length=8, choices=[(s.value, s.title()) for s in Severity])
    installment_no = models.PositiveSmallIntegerField()
    component = models.CharField(max_length=10)
    payment_ref = models.TextField(blank=True)
    # Wider than input money: these can be sums of many postings.
    expected = models.DecimalField(max_digits=20, decimal_places=2)
    actual = models.DecimalField(max_digits=20, decimal_places=2)
    difference = models.DecimalField(max_digits=20, decimal_places=2)
    explanation = models.TextField()
    parent = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.CASCADE, related_name="consequences"
    )
    review_status = models.CharField(max_length=16, choices=ReviewStatus, default=ReviewStatus.OPEN)
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["result", "code"]), models.Index(fields=["severity"])]

    def __str__(self) -> str:
        return f"{self.code} installment {self.installment_no}"
