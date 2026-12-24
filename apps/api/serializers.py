"""Shapes of what goes in and out. Money is always a string."""

from rest_framework import serializers

from apps.audits.models import AuditRun
from apps.findings.models import Finding, ReviewStatus
from apps.findings.services import MAX_NOTE
from apps.products.models import Product, ProductVersion
from engine.types import AllocationOrder

MONEY = {"max_digits": 20, "decimal_places": 2}


class UploadSerializer(serializers.Serializer):
    loans = serializers.FileField(help_text="loans.csv")
    payments = serializers.FileField(help_text="payments.csv")
    postings = serializers.FileField(help_text="postings.csv")
    as_of = serializers.DateField(required=False, help_text="Defaults to today.")
    tolerance = serializers.DecimalField(required=False, **MONEY)


class RunSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditRun
        fields = [
            "id",
            "status",
            "as_of",
            "tolerance",
            "total_loans",
            "done_loans",
            "failed_loans",
            "created_at",
        ]


class ConsequenceSerializer(serializers.ModelSerializer):
    loan_id = serializers.CharField(source="result.loan.loan_ref")

    class Meta:
        model = Finding
        fields = [
            "id",
            "loan_id",
            "code",
            "severity",
            "installment_no",
            "component",
            "payment_ref",
            "expected",
            "actual",
            "difference",
            "explanation",
            "review_status",
            "note",
            "parent",
        ]


class FindingSerializer(ConsequenceSerializer):
    consequences = ConsequenceSerializer(many=True)

    class Meta(ConsequenceSerializer.Meta):
        fields = [*ConsequenceSerializer.Meta.fields, "consequences"]


class ReviewSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=ReviewStatus.values, required=False)
    note = serializers.CharField(max_length=MAX_NOTE, required=False, allow_blank=True)


class TypeTotalSerializer(serializers.Serializer):
    code = serializers.CharField()
    label = serializers.CharField()
    count = serializers.IntegerField()
    impact = serializers.DecimalField(**MONEY)


class SummarySerializer(serializers.Serializer):
    loans_checked = serializers.IntegerField()
    loans_with_errors = serializers.IntegerField()
    overcharged = serializers.DecimalField(**MONEY)
    undercharged = serializers.DecimalField(**MONEY)
    misallocated = serializers.DecimalField(**MONEY)
    root_count = serializers.IntegerField()
    consequence_count = serializers.IntegerField()
    types = TypeTotalSerializer(many=True)


class LoanDetailSerializer(serializers.Serializer):
    loan_id = serializers.CharField()
    state = serializers.CharField()
    error = serializers.CharField(allow_blank=True)
    schedule = serializers.JSONField()
    trace = serializers.JSONField()
    payments = serializers.ListField(child=serializers.DictField())
    postings = serializers.ListField(child=serializers.DictField())
    findings = ConsequenceSerializer(many=True)


class VersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductVersion
        fields = ["version", "penal_rate", "grace_days", "bounce_fee", "allocation_order"]


class ProductSerializer(serializers.ModelSerializer):
    versions = VersionSerializer(many=True)

    class Meta:
        model = Product
        fields = ["code", "name", "versions"]


class NewVersionSerializer(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    penal_rate = serializers.DecimalField(max_digits=7, decimal_places=4)
    grace_days = serializers.IntegerField()
    bounce_fee = serializers.DecimalField(max_digits=12, decimal_places=2)
    allocation_order = serializers.ChoiceField(choices=[o.value for o in AllocationOrder])
