"""Formatting for visible labels only; never use for input or calculations."""
from decimal import Decimal, InvalidOperation


def grouped_number(value):
    if value is None or value == "":
        return "—"
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return str(value)
    if not number.is_finite():
        return "—"
    # Fixed-point formatting is exact and independent of Decimal context precision.
    fixed = format(number, "f")
    integer, dot, fraction = fixed.partition(".")
    sign = "-" if integer.startswith("-") else ""
    integer = integer.lstrip("-")
    groups = []
    while integer:
        groups.append(integer[-3:])
        integer = integer[:-3]
    result = sign + "\u00a0".join(reversed(groups))
    fraction = fraction.rstrip("0")
    return result + ("," + fraction if fraction else "")
