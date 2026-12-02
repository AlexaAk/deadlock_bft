from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from core.models import AnnualReserve, RequestKind, RequestStatus
from core.services.cost_totals import CostTotal, cost_totals

KINDS = (
    (RequestKind.ANNUAL, "Осенний бюджет"),
    (RequestKind.OPERATIONAL, "Предоставление"),
    (RequestKind.RELEASE, "Освобождение"),
)


@dataclass(frozen=True)
class RequestsBlock:
    count: int
    by_kind: tuple
    by_status: tuple
    invalid_statuses: int


def request_counts(entries):
    kinds = Counter(entry.kind for entry in entries)
    statuses = Counter(entry.status for entry in entries)
    return RequestsBlock(
        count=len(entries),
        by_kind=tuple((label, kinds[kind]) for kind, label in KINDS),
        by_status=tuple(
            (label, statuses[status])
            for status, label in RequestStatus.choices
            if statuses[status]
        ),
        invalid_statuses=sum(
            count
            for status, count in statuses.items()
            if status not in RequestStatus.values
        ),
    )


@dataclass(frozen=True)
class BudgetAmount:
    totals: list[CostTotal]
    unknown_count: int

    @staticmethod
    def from_rows(rows):
        rows = list(rows)
        unknown = sum(
            amount is None or not currency or not period
            for amount, currency, period in rows
        )
        # Это уже суммы конкретных заявок, а не ставки к продлению.
        # В Сводке периоды не создают разные денежные корзины.
        return BudgetAmount(
            cost_totals(
                (amount, currency, "request" if period else None)
                for amount, currency, period in rows
            ),
            unknown,
        )

    @property
    def empty(self):
        return not self.totals and not self.unknown_count


@dataclass(frozen=True)
class DepartmentBudget:
    plan: BudgetAmount
    provided: BudgetAmount
    released: BudgetAmount
    fact: BudgetAmount


def _submission_amounts(entry):
    submission = entry.submission
    components = submission.get("components") if isinstance(submission, dict) else None
    if not isinstance(components, list) or not components:
        yield None, None, None
        return
    version = submission.get("version")
    updates = {
        event.after_data.get("component_id"): event.after_data
        for event in entry.price_revisions
        if version is not None and event.after_data.get("version") == version
    }
    for row in components:
        # Единственная базовая оценка в текущем снимке заявки — весь объём.
        # Дополнительное согласование не является второй суммой заявки.
        if not isinstance(row, dict):
            yield None, None, None
            continue
        row = updates.get(row.get("component_id"), row)
        try:
            amount = Decimal(str(row.get("provided_cost")))
        except InvalidOperation:
            amount = None
        if amount is not None and not amount.is_finite():
            amount = None
        currency = row.get("tariff_currency")
        period = row.get("tariff_period")
        if not isinstance(currency, str) or not isinstance(period, str):
            yield None, None, None
            continue
        yield amount, currency, period


def department_budget(entries):
    amounts = defaultdict(list)
    for entry in entries:
        amounts[entry.kind].extend(_submission_amounts(entry))
    return _budget(amounts)


def company_budgets(entries, departments):
    amounts = defaultdict(list)
    by_department = defaultdict(lambda: defaultdict(list))
    for entry in entries:
        rows = list(_submission_amounts(entry))
        amounts[entry.kind].extend(rows)
        by_department[entry.department_id][entry.kind].extend(rows)
    return _budget(amounts), [
        {"department": department, "budget": _budget(by_department[department.pk])}
        for department in departments
    ]


def _budget(amounts):
    plan = amounts[RequestKind.ANNUAL]
    provided = amounts[RequestKind.OPERATIONAL]
    return DepartmentBudget(
        plan=BudgetAmount.from_rows(plan),
        provided=BudgetAmount.from_rows(provided),
        released=BudgetAmount.from_rows(amounts[RequestKind.RELEASE]),
        fact=BudgetAmount.from_rows(plan + provided),
    )


def company_request_counts(entries, departments):
    by_department = defaultdict(list)
    for entry in entries:
        by_department[entry.department_id].append(entry)
    return request_counts(entries), [
        {
            "department": department,
            "counts": request_counts(by_department[department.pk]),
        }
        for department in departments
    ]


def request_status_segments(block):
    statuses = list(block.by_status)
    if block.invalid_statuses:
        statuses.append(("Неизвестный статус", block.invalid_statuses))
    segments, start = [], 0
    for label, count in statuses:
        segments.append({"label": label, "count": count, "offset": -start})
        start += count
    return segments


def dashboard_reserve(entries, year):
    """Расход по последнему окончательному согласованию, без двойного исполнения."""
    reserve = AnnualReserve.objects.filter(year=year, currency="RUB").first()
    if reserve is None:
        return None
    rows = []
    for entry in entries.filter(kind=RequestKind.OPERATIONAL).exclude(
        status__in=[RequestStatus.DRAFT, RequestStatus.CANCELLED, RequestStatus.REJECTED]
    ):
        approval = entry.events.filter(action="approved").order_by("-pk").first()
        if approval is None:
            continue
        submission = entry.events.filter(action="submitted", pk__lte=approval.pk).order_by("-pk").first()
        entry.submission = submission.after_data if submission else None
        entry.price_revisions = list(entry.events.filter(action="price_estimated", pk__lte=approval.pk).order_by("pk"))
        rows.extend(_submission_amounts(entry))
    spent = BudgetAmount.from_rows(rows)
    foreign = any(total.currency != "RUB" for total in spent.totals)
    known = sum((total.amount for total in spent.totals if total.currency == "RUB"), Decimal(0))
    complete = not spent.unknown_count and not foreign
    return {
        "amount": reserve.amount,
        "spent": known,
        "remaining": reserve.amount - known if complete else None,
        "percent": known / reserve.amount * 100 if complete and reserve.amount else None,
        "complete": complete,
    }
