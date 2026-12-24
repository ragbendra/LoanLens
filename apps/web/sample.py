"""The built-in demo book: the same 200 loans and planted errors every time."""

from functools import lru_cache

from apps.audits import services
from apps.audits.models import AuditRun
from apps.products.models import ProductVersion, Workspace
from apps.products.services import DEFAULT_CODE
from datagen.generate import AS_OF, PRODUCT_CODE, GeneratedBook, generate
from engine.compare import DEFAULT_TOLERANCE

assert PRODUCT_CODE == DEFAULT_CODE


@lru_cache(maxsize=1)
def sample_book() -> GeneratedBook:
    return generate(loans=200, seed=42, error_rate=0.3)


def create_sample_run(workspace: Workspace) -> AuditRun:
    book = sample_book()
    # Version 1 is the built-in product. Later edits must not change what the sample means.
    original = ProductVersion.objects.select_related("product").get(
        product__workspace=workspace, product__code=DEFAULT_CODE, version=1
    )
    run, result = services.ingest(
        workspace,
        book.loans_csv,
        book.payments_csv,
        book.postings_csv,
        AS_OF,
        DEFAULT_TOLERANCE,
        versions={DEFAULT_CODE: original},
    )
    if not result.ok:  # the visitor redefined PL-24 away, or the generator is broken
        raise ValueError("The sample book did not validate")
    return run
