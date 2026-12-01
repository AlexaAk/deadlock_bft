import logging

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError
from django.http import Http404, HttpResponse, HttpResponseBadRequest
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
    has_role,
    require_applicant,
    visible_requests,
    workflow_visible_requests,
)
from core.models import RequestAction, RequestKind, RequestStatus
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
from core.services.workflow import WorkflowConflict, apply_workflow, available_actions

from workspace.db_forms import Components, RequestForm, WorkflowForm

logger = logging.getLogger(__name__)
DASHBOARD_YEARS = (2025, 2026, 2027)
DASHBOARD_BLOCKS = ("requests", "budget", "resources")


@login_required(login_url="workspace-db:login")
@require_safe
def dashboard(request):
    require_applicant(request.user)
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
        "department": request.user.department.name,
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
        return dashboard_requests(request.user, year, future=future)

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
    return render(
        request,
        "workspace/db/detail.html",
        {
            "entry": entry,
            "totals": totals,
            "closed_year": entry.year < timezone.localdate().year,
            "actions": available_actions(request.user, entry),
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
    except Http404:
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
            }
            for item in items
            for component in item.components.all()
        ]
    data = request.POST if request.method == "POST" else None
    form = RequestForm(data, initial=initial)
    rows = Components(data, initial=initial_rows, prefix="rows")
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
            if kind != RequestKind.ANNUAL and len(categories) != 1:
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
    return all(key in allowed and len(values) == 1 for key, values in data.lists())


@login_required(login_url="workspace-db:login")
@require_safe
def resources(request):
    require_applicant(request.user)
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
