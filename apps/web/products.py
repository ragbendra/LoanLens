"""The one built-in loan product. Editable, versioned products arrive with the product editor."""

from decimal import Decimal

from engine.types import ProductRules

DEFAULT_CODE = "PL-24"
DEFAULT_NAME = "Personal term loan"
PRODUCTS = {DEFAULT_CODE: ProductRules(penal_rate=Decimal("24"), grace_days=3)}
