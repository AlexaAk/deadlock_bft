from decimal import Decimal

from django import template

from workspace.demo import STATUS_TONES

register = template.Library()


@register.filter
def money(value):
    if value is None:
        return "—"
    if isinstance(value, Decimal):
        value = float(value)
    formatted = f"{value:,.2f}".rstrip("0").rstrip(".")
    integer, _, decimals = formatted.partition(".")
    integer = integer.replace(",", " ")
    if decimals:
        return f"{integer},{decimals} ₽"
    return f"{integer} ₽"


@register.filter
def status_tone(value):
    return STATUS_TONES.get(value, "neutral")


@register.filter
def percent(value):
    return f"{value:g}%"


@register.filter
def ru_plural(value, forms):
    one, few, many = forms.split(",")
    number = abs(int(value))
    tail = number % 100
    if 11 <= tail <= 14:
        return many
    tail %= 10
    if tail == 1:
        return one
    if 2 <= tail <= 4:
        return few
    return many
