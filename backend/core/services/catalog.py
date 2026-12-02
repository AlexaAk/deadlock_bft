from collections import defaultdict
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db.models import Prefetch
from django.utils import timezone

from core.models import CostMethod, Resource, Tariff
from core.display_numbers import grouped_number


def catalog_groups(*, include_archived, category_id):
    resources = Resource.objects.select_related("category", "parent").prefetch_related(
        Prefetch("tariffs", queryset=Tariff.objects.order_by("-valid_from", "-pk"))
    )
    if category_id is not None:
        resources = resources.filter(category_id=category_id)
    if not include_archived:
        resources = resources.filter(is_active=True)
    today = timezone.localdate()
    groups, children = {}, defaultdict(list)
    resources = list(resources)
    for resource in resources:
        current_prices = [tariff for tariff in resource.tariffs.all()
            if tariff.superseded_at is None and tariff.valid_from <= today
            and (tariff.valid_to is None or today <= tariff.valid_to)]
        resource.current_price = current_prices[0] if len(current_prices) == 1 else None
        resource.other_prices = [tariff for tariff in resource.tariffs.all()
                                 if tariff != resource.current_price]
    for resource in resources:
        if resource.parent_id:
            children[resource.parent_id].append(resource)
    for resource in resources:
        if resource.parent_id:
            continue
        group = groups.setdefault(
            resource.category_id, {"category": resource.category, "objects": []}
        )
        variants = children[resource.pk]
        active_variants = [variant for variant in variants if variant.is_active]
        group["objects"].append(
            {
                "resource": resource,
                "variants": variants,
                "active_count": len(active_variants),
                "price": _price_summary(
                    active_variants if resource.has_variants else [resource], today
                ),
            }
        )
    return list(groups.values())


def _price_summary(resources, today):
    keys, rates = set(), []
    complete = True
    for resource in resources:
        current = [
            tariff
            for tariff in resource.tariffs.all()
            if tariff.superseded_at is None
            and tariff.valid_from <= today
            and (tariff.valid_to is None or today <= tariff.valid_to)
        ]
        complete &= len(current) == 1
        for tariff in current:
            keys.add((tariff.currency, tariff.billing_period, resource.unit))
            rates.append(tariff.rate)
    if not rates:
        return "Стоимость не задана"
    if len(keys) != 1:
        return "Разные тарифы — раскрыть"
    currency, period, unit = keys.pop()
    period = {"once": "разово", "year": "год", "month": "месяц"}.get(period, period)
    low, high = (grouped_number(rate) for rate in (min(rates), max(rates)))
    price = f"от {low}" if not complete else low if low == high else f"{low}–{high}"
    return f"{price} {currency} / {unit} · {period}"


def save_tariff_version(tariff):
    """Записывает новую версию под блокировкой ресурса в вызывающей транзакции."""
    versions = tariff.resource.tariffs.filter(superseded_at__isnull=True)
    if tariff.rate is None:
        current = [
            row
            for row in versions
            if row.valid_from <= tariff.valid_from
            and (row.valid_to is None or row.valid_to >= tariff.valid_from)
        ]
        if not current:
            return False
        if len(current) != 1:
            raise ValidationError(
                "Эту ставку нельзя завершить указанной датой без потери истории."
            )
        _end_tariff(current[0], tariff.valid_from)
        return True
    overlaps = [
        row
        for row in versions
        if (row.valid_to is None or row.valid_to >= tariff.valid_from)
        and (tariff.valid_to is None or row.valid_from <= tariff.valid_to)
    ]
    if overlaps:
        if len(overlaps) != 1 or overlaps[0].valid_from > tariff.valid_from:
            raise ValidationError("Период пересекается с другой версией ставки.")
        previous = overlaps[0]
        if (
            previous.valid_from < tariff.valid_from
            and tariff.valid_to
            and (previous.valid_to is None or previous.valid_to > tariff.valid_to)
        ):
            raise ValidationError(
                "Новая версия должна покрывать конец заменяемой ставки. "
                "Иначе задайте отдельный непересекающийся период."
            )
        _end_tariff(previous, tariff.valid_from)
    tariff.save()
    if (
        tariff.billing_period in ("once", "year")
        and tariff.resource.cost_method == CostMethod.MANUAL
    ):
        tariff.resource.cost_method = CostMethod.TARIFF
        tariff.resource.save(update_fields=["cost_method"])
    return True


def _end_tariff(tariff, replacement_date):
    if tariff.valid_from == replacement_date:
        tariff.superseded_at = timezone.now()
        tariff.save(update_fields=["superseded_at"])
    else:
        tariff.valid_to = replacement_date - timedelta(days=1)
        tariff.save(update_fields=["valid_to"])
