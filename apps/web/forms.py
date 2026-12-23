from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from apps.ingestion.reader import MAX_BYTES
from engine.compare import DEFAULT_TOLERANCE
from engine.money import PAISA
from engine.types import AllocationOrder, ProductRules


def _file_field(name: str) -> forms.FileField:
    return forms.FileField(
        label=name,
        allow_empty_file=True,  # the validator explains empty files itself
        error_messages={"required": f"Choose {name}."},
    )


class UploadForm(forms.Form):
    loans = _file_field("loans.csv")
    payments = _file_field("payments.csv")
    postings = _file_field("postings.csv")
    as_of = forms.DateField(label="As-of date", initial=timezone.localdate)
    tolerance = forms.DecimalField(
        label="Rounding tolerance",
        min_value=0,
        max_value=1_000_000,
        decimal_places=2,
        initial=DEFAULT_TOLERANCE,
    )

    def contents(self, name: str) -> bytes:
        """At most one byte over the limit, so an oversized file is never read whole."""
        upload: UploadedFile = self.cleaned_data[name]
        return upload.read(MAX_BYTES + 1)


class ProductForm(forms.Form):
    code = forms.RegexField(
        r"^[A-Za-z0-9][A-Za-z0-9_-]{0,39}$",
        label="Product code",
        error_messages={"invalid": "Use letters, digits, - or _ (up to 40)."},
    )
    name = forms.CharField(label="Name", max_length=80)
    penal_rate = forms.DecimalField(
        label="Penal rate (% a year)", min_value=0, max_value=100, max_digits=7, decimal_places=4
    )
    grace_days = forms.IntegerField(label="Grace days", min_value=0, max_value=365)
    bounce_fee = forms.DecimalField(
        label="Bounce fee (₹)", min_value=0, max_digits=12, decimal_places=2
    )
    allocation_order = forms.ChoiceField(
        label="Allocation order",
        choices=[
            (AllocationOrder.DUES_THEN_CHARGES.value, "Dues, then charges"),
            (AllocationOrder.CHARGES_FIRST.value, "Charges first"),
        ],
    )

    def rules(self) -> ProductRules:
        data = self.cleaned_data
        return ProductRules(
            data["penal_rate"],
            data["grace_days"],
            data["bounce_fee"].quantize(PAISA),
            AllocationOrder(data["allocation_order"]),
        )
