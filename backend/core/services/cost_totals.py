from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class CostTotal:
    currency: str
    period: str
    amount: Decimal
    partial: bool


def cost_totals(amounts):
    """Суммировать только сопоставимые цены, сохраняя признак неполноты."""
    grouped = defaultdict(Decimal)
    partial = False
    for amount, currency, period in amounts:
        if amount is None or not currency or not period:
            partial = True
        else:
            grouped[currency, period] += Decimal(amount)
    return [
        CostTotal(currency, period, amount, partial)
        for (currency, period), amount in sorted(grouped.items())
    ]
