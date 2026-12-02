from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, localcontext

from django.db.models import Q
from django.utils import timezone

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
class ManualPrice:
    rate: Decimal
    currency: str
    billing_period: str
    source_ref: str


@dataclass(frozen=True)
class Estimate:
    resource: Resource
    requested_qty: Decimal
    allocated: Decimal | None
    annual: Decimal | None
    to_provide: Decimal | None
    additional: Decimal | None
    balance: Decimal | None
    deficit: Decimal | None
    tariff: Tariff | ManualPrice | None
    provided_cost: Decimal | None
    additional_cost: Decimal | None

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
            if isinstance(self.tariff, Tariff):
                fields["tariff"] = self.tariff
            fields.update(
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
                    if isinstance(self.tariff, ManualPrice):
                        fields[f"{prefix}_estimate_stage"] = "dit_estimated"
        return fields


def _year_tariffs(year):
    start, end = date(year, 1, 1), date(year, 12, 31)
    # Новая заявка текущего года использует сегодняшнюю цену.
    # Для иных лет прежняя проверка полного периода сохранена.
    if year == timezone.localdate().year:
        start = end = timezone.localdate()
    return (
        Tariff.objects.filter(
            Q(valid_to__isnull=True) | Q(valid_to__gte=end),
            valid_from__lte=start,
            superseded_at__isnull=True,
            billing_period__in=("once", "year"),
            resource__cost_method=CostMethod.TARIFF,
        )
        .exclude(source_ref="")
        .exclude(currency="")
    )


def resource_tariff(resource, year):
    candidates = list(_year_tariffs(year).filter(resource=resource)[:2])
    return candidates[0] if len(candidates) == 1 else None


def resource_prices(resource_ids, years):
    prices = defaultdict(dict)
    for year in years:
        tariffs = defaultdict(list)
        for tariff in _year_tariffs(year).filter(resource_id__in=resource_ids):
            tariffs[tariff.resource_id].append(tariff)
        for resource_id, candidates in tariffs.items():
            if len(candidates) == 1:
                tariff = candidates[0]
                prices[resource_id][year] = {
                    "rate": str(tariff.rate),
                    "currency": tariff.currency,
                    "period": tariff.billing_period,
                }
    return prices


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


def quantity_above_allocation(quantity, allocated, previous_total):
    remaining = max(ZERO, allocated - previous_total)
    return max(ZERO, quantity - remaining)


def estimate_component(
    department_id, kind, year, row, *, pending=ZERO, previous_total=ZERO
):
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
    if kind == RequestKind.OPERATIONAL:
        to_provide = (
            quantity
            if not total
            else (
                quantity_above_allocation(quantity, allocated, previous_total)
                if allocated is not None
                else None
            )
        )
        if to_provide is not None:
            if balance is not None:
                deficit = max(ZERO, to_provide - max(ZERO, balance - pending))
            if allocated is not None and annual is not None:
                covered = min(to_provide, max(ZERO, annual - allocated - pending))
                additional = to_provide - covered
    tariff = None
    if kind != RequestKind.RELEASE:
        tariff = row.get("manual_price")
        if tariff is None and not resource.has_variants:
            tariff = resource_tariff(resource, year)
    priced_qty = quantity if kind == RequestKind.ANNUAL else to_provide
    return Estimate(
        resource,
        quantity,
        allocated,
        annual,
        to_provide,
        additional,
        balance,
        deficit,
        tariff,
        _cost(priced_qty, tariff),
        _cost(additional, tariff),
    )


def estimate_positions(department_id, kind, year, positions):
    pending = defaultdict(lambda: ZERO)
    previous_totals = defaultdict(lambda: ZERO)
    for position in positions:
        estimates = []
        for row in position.get("components", [position]):
            resource_id = row["resource"].pk
            estimate = estimate_component(
                department_id,
                kind,
                year,
                row,
                pending=pending[resource_id],
                previous_total=previous_totals[resource_id],
            )
            estimates.append(estimate)
            pending[resource_id] += estimate.to_provide or ZERO
            if row["basis"] == QuantityBasis.TOTAL:
                previous_totals[resource_id] += row["quantity"]
        yield estimates
