from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.utils import timezone

from apps.ingestion.reader import MAX_BYTES
from engine.compare import DEFAULT_TOLERANCE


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
