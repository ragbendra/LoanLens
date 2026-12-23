"""The one built-in loan product. Editable, versioned products arrive with the product editor."""

from decimal import Decimal

from engine.types import ProductRules

DEFAULT_CODE = "PL-24"
DEFAULT_NAME = "Personal term loan"
PRODUCTS = {DEFAULT_CODE: ProductRules(Decimal("24"), 3, bounce_fee=Decimal("500.00"))}
