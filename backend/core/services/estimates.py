from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from django.db.models import Q

from core.models import (
    Allocation,
    AnnualLimit,
    CostMethod,
    QuantityBasis,
    RequestKind,
    Resource,
    ResourceBalance,
    Tariff,
)

ZERO = Decimal(0)


@dataclass(frozen=True)
class Estimate:
    resource: Resource
    allocated: Decimal | None
    annual: Decimal | None
    to_provide: Decimal | None
    additional: Decimal | None
    balance: Decimal | None
    deficit: Decimal | None
    tariff: Tariff | None
    provided_cost: Decimal | None
    additional_cost: Decimal | None
    below_current: bool

    def component_fields(self):
        fields = {
            "base_allocated_qty": self.allocated,
            "annual_qty_at_calc": self.annual,
            "additional_approval_qty": self.additional,
            "provided_estimate_amount": self.provided_cost,
            "additional_estimate_amount": self.additional_cost,
            "provided_estimate_stage": "estimated"
            if self.provided_cost is not None
            else "unknown",
            "additional_estimate_stage": "estimated"
            if self.additional_cost is not None
            else "unknown",
        }
        if self.tariff:
            fields.update(
                tariff=self.tariff,
                tariff_rate=self.tariff.rate,
                tariff_unit=self.resource.unit,
                tariff_currency=self.tariff.currency,
                tariff_period=self.tariff.billing_period,
            )
            for prefix in ("provided", "additional"):
                if fields[f"{prefix}_estimate_amount"] is not None:
                    fields[f"{prefix}_estimate_currency"] = self.tariff.currency
                    fields[f"{prefix}_estimate_period"] = self.tariff.billing_period
                    fields[f"{prefix}_estimate_source"] = self.tariff.source_ref
        return fields


def _tariff(resource, year):
    if resource.cost_method != CostMethod.TARIFF:
        return None
    start, end = date(year, 1, 1), date(year, 12, 31)
    candidates = list(
        Tariff.objects.filter(
            Q(valid_to__isnull=True) | Q(valid_to__gte=end),
            resource=resource,
            valid_from__lte=start,
            billing_period__in=("once", "year"),
        )
        .exclude(source_ref="")
        .exclude(currency="")[:2]
    )
    return candidates[0] if len(candidates) == 1 else None


def _cost(qty, tariff):
    if qty is None or tariff is None:
        return None
    with localcontext() as context:
        context.prec = 36  # До 18 значащих цифр у каждого множителя в модели.
        amount = qty * tariff.rate
    if amount >= Decimal("1e16"):
        return None
    cents = amount.quantize(Decimal("0.01"))
    # Не выбираем правило округления за владельца тарифа.
    return cents if amount == cents else None


def estimate_component(department_id, kind, year, row):
    resource = row["resource"]
    quantity = row["quantity"]
    total = row["basis"] == QuantityBasis.TOTAL
    allocated = (
        Allocation.objects.filter(
            department_id=department_id,
            resource=resource,
        )
        .values_list("quantity", flat=True)
        .first()
    )
    annual = (
        AnnualLimit.objects.filter(
            department_id=department_id,
            resource=resource,
            year=year,
        )
        .values_list("approved_qty", flat=True)
        .first()
    )
    balance = None
    if kind == RequestKind.OPERATIONAL and resource.check_free_balance:
        balance = (
            ResourceBalance.objects.filter(resource=resource)
            .values_list(
                "quantity",
                flat=True,
            )
            .first()
        )

    to_provide = additional = deficit = None
    below_current = total and allocated is not None and quantity < allocated
    if kind == RequestKind.OPERATIONAL:
        to_provide = (
            quantity
            if not total
            else (max(ZERO, quantity - allocated) if allocated is not None else None)
        )
        if to_provide is not None:
            if balance is not None:
                deficit = max(ZERO, to_provide - balance)
            if allocated is not None and annual is not None:
                covered = min(to_provide, max(ZERO, annual - allocated))
                additional = to_provide - covered
    tariff = None if kind == RequestKind.RELEASE else _tariff(resource, year)
    priced_qty = quantity if kind == RequestKind.ANNUAL else to_provide
    return Estimate(
        resource,
        allocated,
        annual,
        to_provide,
        additional,
        balance,
        deficit,
        tariff,
        _cost(priced_qty, tariff),
        _cost(additional, tariff),
        below_current,
    )
