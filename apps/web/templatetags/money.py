from decimal import Decimal

from django import template

from engine.explain import format_date, format_inr

register = template.Library()
register.filter("date_long", format_date)


@register.filter
def inr(amount: Decimal) -> str:
    return format_inr(amount)


@register.filter
def signed_inr(amount: Decimal) -> str:
    return f"+{format_inr(amount)}" if amount > 0 else format_inr(amount)
