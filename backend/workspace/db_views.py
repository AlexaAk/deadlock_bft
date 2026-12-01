import logging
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
    DEPARTMENT_MANAGER,
    DIT,
    has_role,
    require_applicant,
    visible_requests,
    workflow_visible_requests,
)
from core.models import (
    Allocation,
    AnnualLimit,
    Employee,
    Request,
    RequestAction,
    RequestKind,
    RequestStatus,
    ResourceBalance,
)
from core.queries import (
    catalog_tariffs,
    dashboard_allocations,
    dashboard_requests,
    department_resources,
    request_list_rows,
    submitted_for_summary,
    with_current_items,
)
from core.services.cost_totals import cost_totals
from core.services.dashboard import department_budget, request_counts
from core.services.estimates import estimate_component
from core.services.requests import (
    DraftConflict,
    InvalidRelease,
    UnavailableResource,
    save_request,
    target_year,
)
from core.services.workflow import (
    WorkflowConflict,
    apply_workflow,
    available_actions,
    status_choices,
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
def dashboard(request):
    request_scope = workflow_visible_requests(request.user)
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
        "department": request.user.department.name
        if is_applicant
        else "Назначенные заявки",
        "years": DASHBOARD_YEARS,
        "year": year,
        "mode": "Будущий год"
        if future
        else "Закрытый год"
        if year < current_year
        else "Текущий год",
        "future": future,
        "loaded_at": timezone.now(),
    }

    def request_data():
        return dashboard_requests(request_scope, year, future=future)

    readers = {
        "requests": lambda: request_counts(list(request_data())),
        "budget": lambda: department_budget(submitted_for_summary(request_data())),
        "resources": lambda: (
            dashboard_allocations(request.user, year) if year == current_year else []
        ),
    }
    for name in (block,) if block else DASHBOARD_BLOCKS:
        try:
            context[f"{name}_block" if name == "requests" else name] = readers[name]()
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
    if not (has_role(actor, DEPARTMENT_MANAGER) or has_role(actor, DIT)):
        raise PermissionDenied
    scope = Employee.objects.filter(department_id=actor.department_id).select_related(
        "account"
    )
    department = request.GET.get("department", str(actor.department_id))
    if department != str(actor.department_id):
        raise Http404
    ajax = create and request.headers.get("Accept") == "application/json"
    if pk is None and not create and request.method == "GET":
        try:
            listing = list(scope)
        except DatabaseError:
            logger.exception("Ошибка чтения списка сотрудников")
            return render(
                request, "workspace/db/employees.html", {"load_error": True}, status=503
            )
        return render(request, "workspace/db/employees.html", {"employees": listing})

    employee = get_object_or_404(scope, pk=pk) if pk is not None else Employee()
    current_login = employee.account.username if employee.account_id else None
    form = EmployeeForm(
        request.POST if request.method == "POST" else None,
        instance=employee,
        department_id=actor.department_id,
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
                    employee.department_id = actor.department_id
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
    return redirect("workspace-db:employees")


@login_required(login_url="workspace-db:login")
@require_safe
def request_list(request):
    status = request.GET.get("status", "")
    context = {"statuses": RequestStatus.choices, "status": status}
    response_status = 200
    try:
        entries = workflow_visible_requests(request.user)
        context["can_create"] = has_role(request.user, APPLICANT)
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
    entries = workflow_visible_requests(request.user).select_related(
        "department", "author"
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
    totals = cost_totals(
        (
            component.provided_estimate_amount,
            component.provided_estimate_currency,
            component.provided_estimate_period,
        )
        for item in entry.current_items
        for component in item.components.all()
    )
    events = list(entry.events.all())
    approved_items = {
        event.item_id
        for event in events
        if event.action == RequestAction.ITEM_APPROVED
        and event.after_data.get("version") == entry.version
    }
    components = [
        component for item in entry.current_items for component in item.components.all()
    ]
    actions = available_actions(request.user, entry)
    choices, blockers = status_choices(entry, actions, approved_items)
    resource_rows = []
    if actions.intersection({"review", "start", "fulfill"}):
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
            "totals": totals,
            "closed_year": entry.year < timezone.localdate().year,
            "actions": actions,
            "status_choices": choices,
            "can_change_status": any(not reason for _, _, reason in choices),
            "action_blockers": blockers,
            "resource_rows": resource_rows,
            "revision": max((event.pk for event in events), default=0),
            "approved_items": approved_items,
            "components": components,
            "workflow_error": error,
            "workflow_form": form,
        },
        status=status,
    )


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
    require_applicant(request.user)
    entry = None
    initial = {"kind": "provide"}
    initial_rows = []
    return_reason = None
    if pk is not None:
        entry = get_object_or_404(
            with_current_items(visible_requests(request.user)),
            pk=pk,
        )
        if entry.author_id != request.user.pk:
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
        items = entry.current_items
        initial = {
            "kind": "provide" if entry.kind == RequestKind.OPERATIONAL else entry.kind,
            "contact": entry.contact,
            "reason": items[0].reason if items else "",
            "revision": latest.pk,
        }
        initial_rows = [
            {
                "resource": component.resource_id,
                "quantity": component.requested_qty,
                "basis": component.quantity_basis,
                "recipients": [recipient.pk for recipient in item.recipients.all()],
            }
            for item in items
            for component in item.components.all()
        ]
    data = request.POST if request.method == "POST" else None
    form = RequestForm(data, initial=initial)
    rows = Components(
        data,
        initial=initial_rows,
        prefix="rows",
        form_kwargs={"department_id": request.user.department_id},
    )
    is_rework = entry is not None and entry.status == RequestStatus.REWORK
    if is_rework:
        rows.min_num = 0
    estimates = []
    if data is not None:
        form_valid = form.is_valid()
        rows_valid = rows.is_valid()
        if not _valid_post_fields(data, form, rows):
            form.add_error(None, "Поля, которые заполняет сервер, нельзя передавать.")
            form_valid = False
        if form_valid and rows_valid:
            active_rows = [
                row
                for row in rows
                if row.cleaned_data and not row.cleaned_data.get("DELETE")
            ]
            components = [row.cleaned_data for row in active_rows]
            categories = {row["resource"].category_id for row in components}
            kind = form.cleaned_data["kind"]
            if components and kind != RequestKind.ANNUAL and len(categories) != 1:
                form.add_error(
                    "kind", "Оперативная заявка должна содержать одну категорию."
                )
            if kind == RequestKind.RELEASE:
                for row in active_rows:
                    if not row.cleaned_data["resource"].release_allowed:
                        row.add_error("resource", "Этот ресурс нельзя освободить.")
            if not form.errors and not any(row.errors for row in active_rows):
                if form.cleaned_data["action"] == "preview":
                    estimates = [
                        estimate_component(
                            request.user.department_id,
                            kind,
                            form.cleaned_data["year"],
                            row,
                        )
                        for row in components
                    ]
                else:
                    try:
                        saved = save_request(
                            request.user, form.cleaned_data, components, entry
                        )
                    except DraftConflict:
                        return _draft_conflict()
                    except InvalidRelease as error:
                        active_rows[error.row_index].add_error("quantity", str(error))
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
            "totals": cost_totals(
                [
                    (
                        value.provided_cost,
                        value.tariff.currency,
                        value.tariff.billing_period,
                    )
                    if value.tariff
                    else (None, None, None)
                    for value in estimates
                ]
            ),
            "current_year": target_year(RequestKind.OPERATIONAL),
            "annual_year": target_year(RequestKind.ANNUAL),
            "entry": entry,
            "return_reason": return_reason,
            "recipient_creation_token": uuid4()
            if (
                has_role(request.user, DEPARTMENT_MANAGER)
                or has_role(request.user, DIT)
            )
            else None,
            "form_url": reverse("workspace-db:request-create")
            if entry is None
            else reverse("workspace-db:request-edit", args=[entry.pk]),
        },
    )


def _draft_conflict():
    return HttpResponse("Заявка изменилась. Откройте актуальную карточку.", status=409)


def _valid_post_fields(data, form, rows):
    allowed = {"csrfmiddlewaretoken"} | {
        field.html_name
        for source in (form, rows.management_form, *rows.forms)
        for field in source
    }
    multiple = {row["recipients"].html_name for row in rows}
    return all(
        key in allowed and (key in multiple or len(values) == 1)
        for key, values in data.lists()
    )


@login_required(login_url="workspace-db:login")
@require_safe
def resources(request):
    year = _selected_year(request)
    return render(
        request,
        "workspace/db/resources.html",
        {"year": year, "resource_rows": department_resources(request.user, year)},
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


@login_required(login_url="workspace-db:login")
@require_safe
def costs(request):
    return render(
        request,
        "workspace/db/costs.html",
        {"tariffs": catalog_tariffs(request.user)},
    )
