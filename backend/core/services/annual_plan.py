from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from core.access import director_annual_requests
from core.models import (
    Department,
    Request,
    RequestComponent,
    RequestItem,
    RequestStatus,
)
from core.queries import submitted_for_summary, with_current_items
from core.services.dashboard import BudgetAmount

APPROVED_STATUSES = (
    RequestStatus.APPROVED,
    RequestStatus.IN_PROGRESS,
    RequestStatus.AWAITING_CONFIRMATION,
    RequestStatus.CLOSED,
)
PLAN_BUCKETS = {
    "all": (RequestStatus.ON_APPROVAL, *APPROVED_STATUSES),
    "approval": (RequestStatus.ON_APPROVAL,),
    "approved": APPROVED_STATUSES,
}


@dataclass(frozen=True)
class Contribution:
    entry: Request
    item: RequestItem
    component: RequestComponent | None
    amount: Decimal | None
    currency: str
    period: str
    source: str
    stage: str
    unknown_reason: str


def _annual_amount(amount, currency, period):
    # Сумма за весь объём целевого года; месячные ставки экран не конвертирует.
    try:
        amount = Decimal(str(amount))
    except InvalidOperation:
        return None
    if (
        amount.is_finite()
        and amount >= 0
        and isinstance(currency, str)
        and currency.strip()
        and period in ("year", "once")
    ):
        return amount
    return None


def _contributions(entry):
    submission = entry.submission
    if not isinstance(submission, dict) or submission.get("version") != entry.version:
        return
    stored_components = submission.get("components")
    saved = (
        {
            row["component_id"]: row
            for row in stored_components
            if isinstance(row, dict)
            if row.get("component_id") is not None
        }
        if isinstance(stored_components, list)
        else {}
    )
    updates = {
        event.after_data.get("component_id"): event.after_data
        for event in entry.price_revisions
        if event.after_data.get("version") == entry.version
    }
    for item in entry.current_items:
        components = []
        for component in item.components.all():
            row = updates.get(component.pk, saved.get(component.pk, {}))
            currency = row.get("tariff_currency") or ""
            period = row.get("tariff_period") or ""
            amount = _annual_amount(row.get("provided_cost"), currency, period)
            components.append(
                Contribution(
                    entry,
                    item,
                    component,
                    amount,
                    currency,
                    period,
                    row.get("tariff_source") or "",
                    "dit_estimated"
                    if component.pk in updates
                    else component.provided_estimate_stage,
                    "Годовая оценка не подтверждена" if amount is None else "",
                )
            )
        item_amount = _annual_amount(
            item.estimate_amount, item.estimate_currency, item.estimate_period
        )
        if components and (
            item_amount is None or any(row.amount is not None for row in components)
        ):
            yield from components
        else:
            yield Contribution(
                entry,
                item,
                None,
                item_amount,
                item.estimate_currency,
                item.estimate_period,
                item.estimate_source,
                item.estimate_stage,
                "Нет цены или распределения по ресурсам" if item_amount is None else "",
            )


def _total(rows):
    return BudgetAmount.from_rows([(row.amount, row.currency, "year") for row in rows])


def _categories(rows):
    categories = {}
    for row in rows:
        category = row.item.category
        group = categories.setdefault(
            category.pk,
            {
                "category": category,
                "rows": [],
                "objects": {},
            },
        )
        group["rows"].append(row)
        resource = row.component.resource if row.component else None
        parent = (resource.parent or resource) if resource else None
        entry = group["objects"].setdefault(
            parent.pk if parent else None,
            {
                "resource": parent,
                "rows": [],
            },
        )
        entry["rows"].append(row)
    for group in categories.values():
        group["amount"] = _total(group["rows"])
        for entry in group["objects"].values():
            entry["amount"] = _total(entry["rows"])
    return sorted(categories.values(), key=lambda group: group["category"].name)


def annual_plan(actor, year, bucket):
    entries = director_annual_requests(actor).filter(year=year).order_by("pk")
    requests_by_department = defaultdict(list)
    for entry in entries:
        requests_by_department[entry.department_id].append(entry)
    included = entries.filter(status__in=PLAN_BUCKETS[bucket]).select_related(
        "department"
    )
    rows = [
        row
        for entry in with_current_items(submitted_for_summary(included))
        for row in _contributions(entry)
    ]
    rows_by_department = defaultdict(list)
    for row in rows:
        rows_by_department[row.entry.department_id].append(row)
    departments = [
        {
            "department": department,
            "requests": requests_by_department[department.pk],
            "rows": rows_by_department[department.pk],
            "amount": _total(rows_by_department[department.pk]),
        }
        for department in Department.objects.all()
    ]
    return {
        "amount": _total(rows),
        "categories": _categories(rows),
        "departments": departments,
    }
