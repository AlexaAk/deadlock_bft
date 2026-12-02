import logging
from collections import defaultdict
from dataclasses import replace
from decimal import Decimal
from uuid import UUID, uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import F
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import (
    require_http_methods,
    require_POST,
    require_safe,
)

from core.access import (
    APPLICANT,
    corporate_access,
    can_manage_employees,
    can_link_accounts,
    can_create_request,
    DEPARTMENT_MANAGER,
    DIT,
    IT_DIRECTOR,
    has_role,
    is_administrator,
    may_edit_request,
    require_applicant,
    viewable_request_details,
    visible_requests,
    workflow_visible_requests,
)
from core.demo_labels import demo_source_label
from core.models import (
    Allocation,
    AnnualLimit,
    Department,
    Employee,
    Request,
    RequestAction,
    RequestKind,
    RequestStatus,
    Resource,
    ResourceBalance,
    ResourceFormRole,
    ResourceHistory,
    VirtualMachine,
)
from core.queries import (
    company_dashboard_allocations,
    dashboard_allocations,
    dashboard_requests,
    department_resources,
    request_list_rows,
    submitted_for_summary,
    with_current_items,
)
from core.services.annual_plan import PLAN_BUCKETS, annual_plan
from core.services.cost_totals import cost_totals
from core.services.dashboard import (
    company_budgets,
    dashboard_reserve,
    company_request_counts,
    department_budget,
    request_counts,
    request_status_segments,
)
from core.services.estimates import ManualPrice, resource_prices
from core.services.request_feedback import item_decisions, position_feedback
from core.services.requests import (
    DraftConflict,
    InvalidRelease,
    UnavailableResource,
    estimate_request_positions,
    previous_manual_prices,
    save_request,
    target_year,
)
from core.services.virtual_machines import VM_FIELDS
from core.services.workflow import (
    WorkflowConflict,
    apply_workflow,
    available_actions,
    status_choices,
    workflow_comment_labels,
)

from workspace.db_forms import (
    ACCOUNT_UNAVAILABLE,
    Components,
    EmployeeForm,
    RequestForm,
    WorkflowForm,
)

logger = logging.getLogger(__name__)
DASHBOARD_YEARS = (2025, 2026, 2027)
DASHBOARD_BLOCKS = ("requests", "budget", "resources")


@login_required(login_url="workspace-db:login")
@require_safe
def dashboard(request, *, corporate=True):
    if corporate and not corporate_access(request.user):
        raise PermissionDenied
    request_scope = (
        Request.objects.all() if corporate else workflow_visible_requests(request.user)
    )
    is_applicant = has_role(request.user, APPLICANT)
    current_year = timezone.localdate().year
    requested_year = request.GET.get("year", str(current_year))
    if "year" not in request.GET and current_year not in DASHBOARD_YEARS:
        requested_year = str(DASHBOARD_YEARS[-1])
    if requested_year not in {str(year) for year in DASHBOARD_YEARS}:
        return HttpResponseBadRequest("Допустимые годы сводки: 2025, 2026, 2027.")
    year = int(requested_year)
    block = request.GET.get("block")
    if block is not None and block not in DASHBOARD_BLOCKS:
        return HttpResponseBadRequest("Неизвестный раздел сводки.")
    future = year > current_year
    context = {
        "department": (
            "Все подразделения"
            if corporate or is_administrator(request.user)
            else request.user.department.name
            if is_applicant
            else "Назначенные заявки"
        ),
        "years": DASHBOARD_YEARS,
        "year": year,
        "mode": "Будущий год"
        if future
        else "Закрытый год"
        if year < current_year
        else "Текущий год",
        "future": future,
        "closed_year": year < current_year,
        "loaded_at": timezone.now(),
        "corporate": corporate,
        "dashboard_url": reverse(
            "workspace-db:dashboard"
        ),
    }
    departments = Department.objects.all() if corporate else ()

    def request_data():
        return dashboard_requests(request_scope, year, future=future)

    def requests_block():
        entries = list(request_data().only("department_id", "kind", "status"))
        if corporate:
            total, counts = company_request_counts(entries, departments)
            return {
                "requests_block": total,
                "request_counts_by_department": counts,
                "status_segments": request_status_segments(total),
            }
        return {"requests_block": request_counts(entries)}

    def budget_block():
        entries = submitted_for_summary(request_data())
        if corporate:
            total, by_department = company_budgets(
                entries.filter(submission__isnull=False), departments
            )
            return {"budget": total, "budget_by_department": by_department,
                    "reserve": dashboard_reserve(request_data(), year)}
        return {"budget": department_budget(entries)}

    def resources_block():
        if not corporate:
            resources = (
                dashboard_allocations(request.user, year)
                if year == current_year
                else []
            )
            return {"resources": resources}
        resources = (
            company_dashboard_allocations(context["loaded_at"])
            if year == current_year
            else []
        )
        by_department = defaultdict(list)
        for row in resources:
            dates = [row.last_operation_at]
            if row.state_import_id:
                dates.append(row.state_import.snapshot_at)
            row.older_source = all(
                timezone.localtime(date).year < current_year for date in dates if date
            )
            if row.quantity > 0:
                by_department[row.department_id].append(row)
        return {
            "resources": [row for row in resources if row.quantity > 0],
            "resources_by_department": [
                {"department": department, "rows": by_department[department.pk],
                 "has_confirmed": any(row.department_id == department.pk for row in resources)}
                for department in departments
            ],
        }

    readers = {
        "requests": requests_block,
        "budget": budget_block,
        "resources": resources_block,
    }
    for name in (block,) if block else DASHBOARD_BLOCKS:
        try:
            context.update(readers[name]())
        except DatabaseError:
            logger.exception("Ошибка чтения раздела сводки: %s", name)
            context[f"{name}_error"] = True
    template = (
        f"workspace/db/dashboard_{block}.html"
        if block
        else "workspace/db/dashboard.html"
    )
    return render(request, template, context)


@login_required(login_url="workspace-db:login")
@require_http_methods(["GET", "POST"])
def employees(request, pk=None, *, create=False):
    actor = request.user
    if not can_manage_employees(actor):
        raise PermissionDenied
    if pk is not None and not can_link_accounts(actor):
        raise PermissionDenied
    administrator = corporate_access(actor)
    departments = (
        list(Department.objects.all()) if administrator else [actor.department]
    )
    requested = request.GET.get("department", str(actor.department_id))
    department = next((team for team in departments if str(team.pk) == requested), None)
    if department is None:
        raise Http404
    directory = Employee.objects.select_related("account", "department")
    employee = (
        get_object_or_404(
            directory if administrator else directory.filter(department=department),
            pk=pk,
        )
        if pk is not None
        else Employee()
    )
    if employee.pk:
        department = employee.department
    scope = directory.filter(department=department)
    context = {"departments": departments, "department": department, "can_edit_employees": can_link_accounts(actor)}
    ajax = create and request.headers.get("Accept") == "application/json"
    if pk is None and not create and request.method == "GET":
        try:
            listing = list(scope)
        except DatabaseError:
            logger.exception("Ошибка чтения списка сотрудников")
            return render(
                request,
                "workspace/db/employees.html",
                {**context, "load_error": True},
                status=503,
            )
        return render(
            request, "workspace/db/employees.html", {**context, "employees": listing}
        )

    current_login = employee.account.username if employee.account_id else None
    form = EmployeeForm(
        request.POST if request.method == "POST" else None,
        instance=employee,
        department_id=department.pk,
        allow_account=can_link_accounts(actor),
        initial={"revision": employee.revision}
        if pk is not None
        else {"creation_token": uuid4()},
    )
    form.fields["creation_token"].required = create
    if ajax:
        form.fields["account"].queryset = form.fields["account"].queryset.none()
    status = 400
    token = None
    if pk is None and request.method == "POST":
        try:
            token = UUID(request.POST.get("creation_token", ""))
        except ValueError:
            pass
        if token:
            replay = scope.filter(creation_token=token).first()
            if replay:
                return _employee_saved(request, replay, ajax)
    if form.is_valid():
        account_id = form.instance.account_id
        try:
            with transaction.atomic():
                if pk is not None:
                    if not scope.filter(
                        pk=pk, revision=form.cleaned_data["revision"]
                    ).update(
                        full_name=form.instance.full_name,
                        account_id=account_id,
                        revision=F("revision") + 1,
                    ):
                        form.add_error(None, "Запись уже изменена. Откройте её заново.")
                        status = 409
                else:
                    employee = form.save(commit=False)
                    employee.department_id = department.pk
                    employee.creation_token = token
                    employee.save()
        except IntegrityError:
            replay = scope.filter(creation_token=token).first() if token else None
            if replay:
                employee = replay
            else:
                form.add_error("account", ACCOUNT_UNAVAILABLE)
                status = 409
        except DatabaseError:
            logger.exception("Ошибка сохранения сотрудника")
            form.add_error(None, "Не удалось сохранить сотрудника. Повторите попытку.")
            status = 503
        if not form.errors:
            return _employee_saved(request, employee, ajax)
    elif (create or pk is not None) and (
        form.has_error("account", "unique")
        or form.has_error("account", "invalid_choice")
    ):
        status = 409
    if ajax:
        return JsonResponse({"errors": form.errors.get_json_data()}, status=status)
    return render(
        request,
        "workspace/db/employees.html",
        {
            **context,
            "form": form,
            "employee": employee,
            "current_login": current_login,
        },
        status=status if request.method == "POST" else 200,
    )


def _employee_saved(request, employee, ajax):
    if ajax:
        return JsonResponse(
            {"id": employee.pk, "name": employee.full_name, "next_token": uuid4()}
        )
    messages.success(request, "Запись сотрудника сохранена.")
    if is_administrator(request.user):
        return redirect(
            reverse("workspace-db:employees") + f"?department={employee.department_id}"
        )
    return redirect("workspace-db:employees")


@login_required(login_url="workspace-db:login")
@require_safe
def request_list(request):
    status = request.GET.get("status", "")
    context = {"statuses": RequestStatus.choices, "status": status}
    response_status = 200
    try:
        entries = workflow_visible_requests(request.user)
        context["can_create"] = can_create_request(request.user)
        if (status and status not in RequestStatus.values) or len(
            request.GET.getlist("status")
        ) > 1:
            context["filter_error"] = True
            response_status = 400
        else:
            rows = request_list_rows(
                entries.filter(status=status) if status else entries
            )
            if len({row["entry"].pk for row in rows}) != len(rows):
                logger.error("Дублирующийся ID в рабочем списке заявок")
                context["load_error"] = True
                response_status = 503
            else:
                context["rows"] = rows
                context["found"] = len(rows)
    except PermissionDenied:
        context["access_denied"] = True
        response_status = 403
    except DatabaseError:
        logger.exception("Ошибка чтения рабочего списка заявок")
        context["load_error"] = True
        response_status = 503
    return render(request, "workspace/db/list.html", context, status=response_status)


@login_required(login_url="workspace-db:login")
@require_safe
def request_detail(request, pk):
    return _request_detail(request, pk)


def _request_detail(request, pk, *, error=None, form=None, status=200):
    entries = viewable_request_details(request.user).select_related(
        "department", "author", "reviewer", "approver", "executor"
    )
    try:
        entry = get_object_or_404(
            with_current_items(entries).prefetch_related("events__actor"), pk=pk
        )
    except Http404:
        return render(
            request,
            "workspace/db/list.html",
            {"detail_missing": True},
            status=404,
        )
    components = [
        component for item in entry.current_items for component in item.components.all()
    ]
    totals = cost_totals(
        (
            component.provided_estimate_amount,
            component.provided_estimate_currency,
            component.provided_estimate_period,
        )
        for component in components
    )
    events = list(entry.events.all())
    stage_roles = {
        RequestStatus.ON_REVIEW: "reviewer",
        RequestStatus.ON_APPROVAL: "approver",
        RequestStatus.IN_PROGRESS: "executor",
    }
    stage_actors = {}
    return_reason = None
    for event in sorted(events, key=lambda event: event.pk):
        source = event.before_data.get("status")
        destination = event.after_data.get("status")
        if source in stage_roles and destination and source != destination:
            stage_actors[stage_roles[source]] = event.actor
        if event.action == RequestAction.RETURNED:
            return_reason = event
    decisions = item_decisions(entry, events)
    position_notes = position_feedback(entry, events)
    submitted_action = form["action"].value() if form is not None else None
    submitted_item = form["item"].value() if submitted_action else None
    for item in entry.current_items:
        item.feedback = position_notes.get(item.pk, ())
        item.decision = decisions.get(item.pk)
        if str(item.pk) == submitted_item and submitted_action in (
            "approve_item",
            "reject_item",
            "note",
        ):
            item.failed_decision = submitted_action
            item.decision_comment = form["comment"].value() or ""
    approved_items = {
        item_id
        for item_id, decision in decisions.items()
        if decision.action == RequestAction.ITEM_APPROVED
    }
    reasons = defaultdict(list)
    quarters = defaultdict(list)
    for number, item in enumerate(entry.current_items, 1):
        if item.reason:
            reasons[item.reason].append(str(number))
        if quarter := item.form_data.get("quarter"):
            quarters[quarter].append(str(number))
    actions = available_actions(request.user, entry)
    choices, blockers = status_choices(
        entry, actions, approved_items, actor=request.user
    )
    labels = workflow_comment_labels(entry, decisions)
    comment_labels = {
        action: labels[action]
        for _, action, reason in choices
        if not reason and action in labels
    }
    failed_estimate_component = None
    if submitted_action == "estimate":
        submitted_component = form["component"].value()
        if any(str(component.pk) == submitted_component for component in components):
            failed_estimate_component = submitted_component
    if "estimate" in actions:
        _set_estimate_defaults(components, events)
        if failed_estimate_component:
            component = next(
                row for row in components if str(row.pk) == failed_estimate_component
            )
            component.estimate_defaults.update(
                {
                    name: form[name].value() or ""
                    for name in ("rate", "period", "source", "comment")
                }
            )
    status_action = next(
        (
            action
            for _, action, reason in choices
            if not reason and action == submitted_action
        ),
        None,
    )
    resource_rows = []
    if actions.intersection({"review", "approve", "start", "fulfill"}):
        resource_ids = {row.resource_id for row in components}
        allocations = {
            row.resource_id: row.quantity
            for row in Allocation.objects.filter(
                department=entry.department,
                resource_id__in=resource_ids,
            )
        }
        limits = {
            row.resource_id: row.approved_qty
            for row in AnnualLimit.objects.filter(
                department=entry.department,
                year=entry.year,
                resource_id__in=resource_ids,
            )
        }
        pools = {
            row.resource_id: row
            for row in ResourceBalance.objects.filter(
                resource_id__in={
                    row.resource_id
                    for row in components
                    if row.resource.check_free_balance
                }
            ).select_related("state_import")
        }
        resource_rows = [
            (
                row.resource,
                allocations.get(row.resource_id),
                limits.get(row.resource_id),
                pools.get(row.resource_id),
            )
            for row in components
        ]
    return render(
        request,
        "workspace/db/detail.html",
        {
            "entry": entry,
            "stage_actors": stage_actors,
            "return_reason": return_reason,
            "totals": totals,
            "request_reasons": [
                (reason, ", ".join(positions)) for reason, positions in reasons.items()
            ],
            "quarters": [
                (quarter, ", ".join(positions))
                for quarter, positions in quarters.items()
            ],
            "closed_year": entry.year < timezone.localdate().year,
            "can_edit": may_edit_request(request.user, entry),
            "actions": actions,
            "status_choices": choices,
            "status_action": status_action,
            "workflow_comment_labels": comment_labels,
            "workflow_comment_label": comment_labels.get(status_action),
            "show_status_panel": any(action in actions for _, action, _ in choices),
            "can_change_status": any(not reason for _, _, reason in choices),
            "action_blockers": blockers,
            "resource_rows": resource_rows,
            "revision": max((event.pk for event in events), default=0),
            "approved_items": approved_items,
            "workflow_error": error,
            "workflow_form": form,
            "failed_estimate_component": failed_estimate_component,
        },
        status=status,
    )


def _set_estimate_defaults(components, events):
    submission_quotes = {}
    price_events = {}
    for event in events:
        if event.action == RequestAction.SUBMITTED:
            submission_quotes.update(
                (row["component_id"], row)
                for row in event.after_data.get("components", ())
                if "component_id" in row
            )
        elif event.action == RequestAction.PRICE_ESTIMATED:
            price_events[event.after_data.get("component_id")] = event
    for component in components:
        last_event = price_events.get(component.pk)
        quote = submission_quotes.get(component.pk, {})
        rate = (
            Decimal(last_event.after_data["rate"])
            if last_event is not None
            else component.tariff_rate
        )
        currency = component.provided_estimate_currency or component.tariff_currency
        component.estimate_defaults = {
            "rate": format(rate.normalize(), "f")
            if rate is not None and currency == "RUB"
            else "",
            "period": component.provided_estimate_period or component.tariff_period,
            "source": demo_source_label(
                component.provided_estimate_source or quote.get("tariff_source", "")
            ),
            "comment": last_event.comment if last_event is not None else "",
            "foreign_currency": currency if currency != "RUB" else "",
        }


@login_required(login_url="workspace-db:login")
@require_POST
def request_workflow(request, pk):
    form = WorkflowForm(request.POST)
    if not form.is_valid():
        return _request_detail(
            request, pk, error="Проверьте поля действия.", form=form, status=400
        )
    try:
        entry = apply_workflow(request.user, pk, form.cleaned_data)
    except Request.DoesNotExist:
        return render(
            request, "workspace/db/list.html", {"detail_missing": True}, status=404
        )
    except WorkflowConflict as error:
        return _request_detail(request, pk, error=str(error), form=form, status=409)
    except ValidationError as error:
        return _request_detail(
            request, pk, error=" ".join(error.messages), form=form, status=400
        )
    return redirect("workspace-db:request-detail", pk=entry.pk)


@login_required(login_url="workspace-db:login")
@require_http_methods(["GET", "POST"])
def request_create(request, pk=None):
    if pk is None:
        require_applicant(request.user)
    entry = None
    initial = {"kind": "provide"}
    initial_rows = []
    return_reason = None
    manual_prices = {}
    if pk is not None:
        entry = get_object_or_404(
            with_current_items(visible_requests(request.user)),
            pk=pk,
        )
        if not may_edit_request(request.user, entry):
            raise PermissionDenied
        if entry.year < timezone.localdate().year:
            return HttpResponse(
                "Год закрыт: заявку можно только просматривать.", status=409
            )
        latest = entry.events.order_by("-pk").first()
        if (
            entry.status not in (RequestStatus.DRAFT, RequestStatus.REWORK)
            or latest is None
        ):
            return _draft_conflict()
        if entry.status == RequestStatus.REWORK:
            return_reason = (
                entry.events.filter(action="returned").order_by("-pk").first()
            )
            manual_prices = previous_manual_prices(entry)
        items = entry.current_items
        initial = {
            "kind": "provide" if entry.kind == RequestKind.OPERATIONAL else entry.kind,
            "title": entry.title,
            "contact": entry.contact_employee_id,
            "desired_date": entry.desired_date,
            "reason": items[0].reason if items else "",
            "revision": latest.pk,
        }
        initial_rows = [initial_position(item, entry.year) for item in items]
        if entry.status == RequestStatus.REWORK:
            events = list(entry.events.select_related("actor"))
            decisions = item_decisions(entry, events)
            feedback = position_feedback(entry, events)
            for item, position in zip(items, initial_rows, strict=True):
                item_id = position["source_item_id"]
                decision = decisions.get(item_id)
                position["feedback"] = feedback.get(item_id, ())
                if decision and decision.action == RequestAction.ITEM_APPROVED:
                    position["locked_item"] = item
    department = entry.department if entry else request.user.department
    data = request.POST if request.method == "POST" else None
    if entry is None and data is None:
        initial["contact"] = (
            Employee.objects.filter(account=request.user, department=department)
            .values_list("pk", flat=True)
            .first()
        )
    form = RequestForm(data, initial=initial, department_id=department.pk)
    if data is not None:
        form.is_valid()
    kind = form.cleaned_data.get("kind") if data is not None else initial["kind"]
    rows = Components(
        data,
        initial=initial_rows,
        prefix="rows",
        form_kwargs={
            "department_id": department.pk,
            "kind": kind,
            "validate_recipient_count": (
                data is not None
                and form.cleaned_data.get("action") in ("preview", "submit")
            ),
        },
    )
    is_rework = entry is not None and entry.status == RequestStatus.REWORK
    if is_rework:
        rows.min_num = 0
    estimates = []
    checked = False
    if data is not None:
        form_valid = form.is_valid()
        rows_valid = rows.is_valid()
        valid_fields = _valid_post_fields(data, form, rows)
        if form.cleaned_data.get("action") == "totals":
            if not (valid_fields and rows.management_form.is_valid()):
                return HttpResponseBadRequest()
            year = form.cleaned_data.get("year")
            estimates = (
                _request_estimates(department.pk, kind, year, rows, manual_prices)
                if kind and year
                else []
            )
            return render(
                request,
                "workspace/db/request_summary.html",
                {
                    "estimates": estimates,
                    "totals": _estimate_totals(estimates, incomplete=not rows_valid),
                },
            )
        if not valid_fields:
            form.add_error(None, "Поля, которые заполняет сервер, нельзя передавать.")
            form_valid = False
        if form_valid and rows_valid:
            active_rows = [
                row
                for row in rows
                if row.cleaned_data and not row.cleaned_data.get("DELETE")
            ]
            positions = [_position_data(row) for row in active_rows]
            kind = form.cleaned_data["kind"]
            if kind == RequestKind.RELEASE:
                for row in active_rows:
                    if any(
                        not component["resource"].release_allowed
                        for component in row.cleaned_data.get(
                            "components", [row.cleaned_data]
                        )
                    ):
                        row.add_error("resource", "Этот ресурс нельзя освободить.")
            if not form.errors and not any(row.errors for row in active_rows):
                if form.cleaned_data["action"] == "preview":
                    checked = True
                    estimates = _request_estimates(
                        department.pk,
                        kind,
                        form.cleaned_data["year"],
                        rows,
                        manual_prices,
                    )
                else:
                    try:
                        saved = save_request(
                            request.user,
                            {
                                **form.cleaned_data,
                                "deleted_items": {
                                    row.initial["source_item_id"]
                                    for row in rows.deleted_forms
                                    if "source_item_id" in row.initial
                                },
                            },
                            positions,
                            entry,
                        )
                    except DraftConflict:
                        return _draft_conflict()
                    except InvalidRelease as error:
                        row = active_rows[error.row_index]
                        field = (
                            None if row.cleaned_data.get("components") else "quantity"
                        )
                        row.add_error(field, str(error))
                    except ValidationError as error:
                        form.add_error("exclusion_reason", error)
                    except UnavailableResource as error:
                        active_rows[error.row_index].add_error("resource", str(error))
                    else:
                        return redirect("workspace-db:request-detail", pk=saved.pk)
    return render(
        request,
        "workspace/db/create.html",
        {
            "form": form,
            "rows": rows,
            "estimates": estimates,
            "totals": _estimate_totals(estimates),
            "checked": checked,
            "current_year": target_year(RequestKind.OPERATIONAL),
            "annual_year": target_year(RequestKind.ANNUAL),
            "current_quarter": (timezone.localdate().month - 1) // 3 + 1,
            "entry": entry,
            "return_reason": return_reason,
            "catalog": {
                **position_catalog(department.pk),
                "manualPrices": {
                    f"{item_id}:{resource_id}": {
                        "rate": str(price.rate),
                        "currency": price.currency,
                        "period": price.billing_period,
                        "basis": previous.quantity_basis,
                        "alternative": previous.item.form_data.get("alternative", ""),
                        "kind": entry.kind,
                    }
                    for (item_id, resource_id), (
                        previous,
                        price,
                    ) in manual_prices.items()
                },
            },
            "department": department,
            "recipient_create_url": reverse("workspace-db:employee-create")
            + f"?department={department.pk}",
            "recipient_creation_token": uuid4()
            if (
                can_manage_employees(request.user)
            )
            else None,
            "form_url": reverse("workspace-db:request-create")
            if entry is None
            else reverse("workspace-db:request-edit", args=[entry.pk]),
        },
    )


def _position_data(row):
    return {**row.cleaned_data, "source_item_id": row.initial.get("source_item_id")}


@login_required(login_url="workspace-db:login")
@require_safe
def director_plan(request):
    annual_year = target_year(RequestKind.ANNUAL)
    years = sorted({*DASHBOARD_YEARS, annual_year - 1, annual_year})
    year = next(
        (value for value in years if str(value) == request.GET.get("year")), annual_year
    )
    bucket = request.GET.get("bucket", "all")
    if bucket not in PLAN_BUCKETS:
        bucket = "all"
    return render(
        request,
        "workspace/db/annual_plan.html",
        {
            **annual_plan(request.user, year, bucket),
            "year": year,
            "allowed_years": years,
            "bucket": bucket,
            "generated_at": timezone.now(),
        },
    )


def _request_estimates(department_id, kind, year, rows, manual_prices):
    active = [
        row
        for row in rows
        if row.cleaned_data and not row.cleaned_data.get("DELETE") and not row.errors
    ]
    groups = estimate_request_positions(
        department_id,
        kind,
        year,
        [_position_data(row) for row in active],
        manual_prices=manual_prices,
    )
    estimates = []
    for row, group in zip(active, groups, strict=True):
        item = row.initial.get("locked_item")
        if item is None:
            estimates.extend(group)
            continue
        for component, estimate in zip(item.components.all(), group, strict=True):
            estimates.append(
                replace(
                    estimate,
                    provided_cost=component.provided_estimate_amount,
                    additional_cost=component.additional_estimate_amount,
                    tariff=ManualPrice(
                        component.tariff_rate or Decimal(0),
                        component.provided_estimate_currency,
                        component.provided_estimate_period,
                        component.provided_estimate_source,
                    )
                    if component.provided_estimate_amount is not None
                    else None,
                )
            )
    return estimates


def _estimate_totals(estimates, *, incomplete=False):
    amounts = [
        (value.provided_cost, value.tariff.currency, value.tariff.billing_period)
        if value.tariff
        else (None, None, None)
        for value in estimates
    ]
    if incomplete:
        amounts.append((None, None, None))
    return cost_totals(amounts)


def initial_position(item, year):
    components = list(item.components.all())
    primary = components[0]
    metadata = item.form_data
    fields = {
        "request_year": year,
        "source_item_id": item.pk,
        "resource": primary.resource_id,
        "quantity": format(primary.requested_qty.normalize(), "f"),
        "basis": primary.quantity_basis,
        "recipients": [recipient.pk for recipient in item.recipients.all()],
        **{
            key: metadata[key]
            for key in ("quarter", "alternative", "scenario")
            if key in metadata
        },
    }
    if item.virtual_machine_id or metadata.get("vm_name"):
        fields.update(
            resource=Resource.objects.filter(form_role=ResourceFormRole.VM_CPU)
            .values_list("pk", flat=True)
            .first(),
            virtual_machine=item.virtual_machine_id or "new",
            vm_name=metadata.get("vm_name"),
        )
        for component in components:
            fields[VM_FIELDS[component.resource.form_role]] = format(
                component.requested_qty.normalize(), "f"
            )
    elif primary.resource.form_role in (
        ResourceFormRole.LLM_USERS,
        ResourceFormRole.LLM_TOKENS,
    ):
        quantities = {
            component.resource.form_role: component.requested_qty
            for component in components
        }
        fields.update(
            resource=Resource.objects.filter(form_role=ResourceFormRole.LLM_USERS)
            .values_list("pk", flat=True)
            .first(),
            llm_users=int(quantities.get(ResourceFormRole.LLM_USERS, 0)),
            llm_tokens=int(quantities.get(ResourceFormRole.LLM_TOKENS, 0)),
        )
    return fields


def position_catalog(department_id):
    years = (target_year(RequestKind.OPERATIONAL), target_year(RequestKind.ANNUAL))
    resources = Resource.objects.filter(is_active=True).select_related(
        "category", "parent"
    )
    rates = resource_prices([resource.pk for resource in resources], years)
    return {
        "resources": [
            {
                "id": resource.pk,
                "category": resource.category_id,
                "categoryName": resource.category.name,
                "categoryCode": resource.category.code,
                "name": resource.name.removeprefix("Демо: "),
                "unit": resource.unit,
                "parent": resource.parent_id,
                "variants": resource.has_variants,
                "role": resource.form_role,
                "release": resource.release_allowed,
                "basis": resource.quantity_basis_rule,
                "rates": rates[resource.pk],
            }
            for resource in resources
            if resource.parent is None or resource.parent.is_active
        ],
        "machines": list(
            VirtualMachine.objects.filter(
                department_id=department_id, vcpu__gt=0
            ).values("id", "name", "vcpu", "ram", "hdd")
        ),
        "pools": dict(
            ResourceBalance.objects.filter(
                resource__form_role__in=VM_FIELDS
            ).values_list("resource__form_role", "quantity")
        ),
        "waf": dict(
            ResourceHistory.objects.filter(
                department_id=department_id,
                resource__form_role=ResourceFormRole.WAF,
                year__in=[year - 1 for year in years],
            ).values_list("year", "quantity")
        ),
    }


def _draft_conflict():
    return HttpResponse("Заявка изменилась. Откройте актуальную карточку.", status=409)


def _valid_post_fields(data, form, rows):
    allowed = {"csrfmiddlewaretoken"} | {
        field.html_name
        for source in (form, rows.management_form, *rows.forms)
        for field in source
    }
    multiple = {
        row["recipients"].html_name for row in rows if "recipients" in row.fields
    }
    return all(
        key in allowed and (key in multiple or len(values) == 1)
        for key, values in data.lists()
    )


@login_required(login_url="workspace-db:login")
@require_safe
def resources(request):
    year = _selected_year(request)
    administrator = corporate_access(request.user)
    can_edit = administrator or has_role(request.user, DEPARTMENT_MANAGER)
    applicant = has_role(request.user, APPLICANT) or has_role(request.user, DEPARTMENT_MANAGER)
    departments = (
        list(Department.objects.all())
        if administrator
        else [request.user.department]
        if applicant
        else []
    )
    department = next(
        (row for row in departments if str(row.pk) == request.GET.get("department")),
        None,
    )
    machines = VirtualMachine.objects.filter(vcpu__gt=0).select_related("department")
    if department:
        machines = machines.filter(department=department)
    elif not administrator:
        machines = (
            machines.filter(department_id=request.user.department_id)
            if applicant
            else []
        )
    return render(
        request,
        "workspace/db/resources.html",
        {
            "year": year,
            "resource_rows": department_resources(request.user, year, department),
            "departments": departments,
            "department": department,
            "can_edit": can_edit,
            "virtual_machines": machines,
        },
    )


def _selected_year(request):
    year = timezone.localdate().year
    requested_year = request.GET.get("year", "")
    if (
        len(requested_year) == 4
        and requested_year.isascii()
        and requested_year.isdigit()
    ):
        candidate = int(requested_year)
        if 2000 <= candidate <= 2100:
            year = candidate
    return year
