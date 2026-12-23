from decimal import Decimal

from django.db import transaction

from apps.products.models import Product, ProductVersion, Workspace
from engine.types import AllocationOrder, ProductRules

DEFAULT_CODE = "PL-24"
DEFAULT_NAME = "Personal term loan"
DEFAULT_RULES = ProductRules(Decimal("24"), 3, bounce_fee=Decimal("500.00"))


def plain(value: Decimal) -> Decimal:
    """24.0000 from the database reads as 24, without switching to 2.4E+1."""
    return Decimal(format(value.normalize(), "f"))


def rules_of(version: ProductVersion) -> ProductRules:
    return ProductRules(
        plain(version.penal_rate),
        version.grace_days,
        version.bounce_fee,
        AllocationOrder(version.allocation_order),
    )


@transaction.atomic
def add_version(workspace: Workspace, code: str, name: str, rules: ProductRules) -> ProductVersion:
    """Creates the product on first use. The row lock stops two equal version numbers."""
    Product.objects.get_or_create(workspace=workspace, code=code, defaults={"name": name})
    product = Product.objects.select_for_update().get(workspace=workspace, code=code)
    latest = product.versions.first()
    return ProductVersion.objects.create(
        product=product,
        version=latest.version + 1 if latest else 1,
        penal_rate=rules.penal_rate,
        grace_days=rules.grace_days,
        bounce_fee=rules.bounce_fee,
        allocation_order=rules.allocation_order.value,
    )


@transaction.atomic
def ensure_default_product(workspace: Workspace) -> None:
    Workspace.objects.select_for_update().get(pk=workspace.pk)
    if not workspace.products.filter(code=DEFAULT_CODE).exists():
        add_version(workspace, DEFAULT_CODE, DEFAULT_NAME, DEFAULT_RULES)


def latest_versions(workspace: Workspace) -> dict[str, ProductVersion]:
    versions = (
        ProductVersion.objects.filter(product__workspace=workspace)
        .select_related("product")
        .order_by("product__code", "version")
    )
    return {v.product.code: v for v in versions}  # later versions overwrite earlier ones
