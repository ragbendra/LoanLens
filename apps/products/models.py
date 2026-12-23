"""Workspaces own products. A product's rules live in immutable versions."""

from typing import Any

from django.db import models

from engine.types import AllocationOrder


class Workspace(models.Model):
    session_key = models.CharField(max_length=40, unique=True)
    expires_at = models.DateTimeField(db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"workspace {self.pk}"


class Product(models.Model):
    workspace = models.ForeignKey(Workspace, on_delete=models.CASCADE, related_name="products")
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=80)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.UniqueConstraint(fields=["workspace", "code"], name="product_code_per_workspace")
        ]

    def __str__(self) -> str:
        return self.code


class ProductVersion(models.Model):
    """Never edited: a finished run must keep the rules it was computed with."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    penal_rate = models.DecimalField(max_digits=7, decimal_places=4)
    grace_days = models.PositiveIntegerField()
    bounce_fee = models.DecimalField(max_digits=14, decimal_places=2)
    allocation_order = models.CharField(
        max_length=24, choices=[(o.value, o.value) for o in AllocationOrder]
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version"]
        constraints = [
            models.UniqueConstraint(fields=["product", "version"], name="version_per_product")
        ]

    def __str__(self) -> str:
        return f"{self.product.code} v{self.version}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("A product version cannot be changed. Create a new one.")
        super().save(*args, **kwargs)
