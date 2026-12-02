from contextlib import nullcontext
from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.admin.models import ADDITION, CHANGE, LogEntry
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_safe

from core.access import APPLICANT, DIT, DEPARTMENT_MANAGER, IT_DIRECTOR, has_role, can_edit_catalog, can_edit_state
from core.models import Category, Department, Resource, Tariff, VirtualMachine
from core.services.catalog import catalog_groups, save_tariff_version
from core.services.department_state import (
    SnapshotConflict,
    save_department_state,
    snapshot_revision,
)

from workspace.resource_forms import (
    CatalogResourceForm,
    CatalogTariffForm,
    SnapshotForm,
    SnapshotMachines,
    SnapshotRows,
)


def require_dit(actor):
    if not can_edit_catalog(actor):
        raise PermissionDenied


@login_required(login_url="workspace-db:login")
@require_safe
def costs(request):
    can_edit = can_edit_catalog(request.user)
    if not can_edit and not (has_role(request.user, APPLICANT) or has_role(request.user, DEPARTMENT_MANAGER)):
        raise PermissionDenied
    archived = can_edit and request.GET.get("archived") == "1"
    categories = list(Category.objects.all())
    category_id = next(
        (
            category.pk
            for category in categories
            if str(category.pk) == request.GET.get("category")
        ),
        None,
    )
    return render(
        request,
        "workspace/db/costs.html",
        {
            "catalog_groups": catalog_groups(
                include_archived=archived, category_id=category_id
            ),
            "categories": categories,
            "category_id": category_id,
            "archived": archived,
            "can_edit": can_edit,
            "today": timezone.localdate(),
        },
    )


def _resource(pk, *, lock, include_children=False):
    resources = Resource.objects.all()
    if lock:
        initial = get_object_or_404(resources, pk=pk)
        scope = Q(pk__in=[pk, initial.parent_id])
        if include_children:
            scope |= Q(parent_id=pk)
        locked = {
            row.pk: row
            for row in resources.select_for_update()
            .filter(scope, is_active=True)
            .order_by("pk")
        }
        resource = locked.get(pk)
        if resource is None or (
            resource.parent_id and resource.parent_id not in locked
        ):
            raise Http404
        return resource
    return get_object_or_404(
        resources.filter(is_active=True).exclude(parent__is_active=False), pk=pk
    )


@login_required(login_url="workspace-db:login")
@require_http_methods(["GET", "POST"])
def catalog_edit(request, pk=None, operation="resource"):
    require_dit(request.user)
    writing = request.method == "POST"
    with transaction.atomic() if writing else nullcontext():
        resource = (
            _resource(pk, lock=writing, include_children=operation == "archive")
            if pk is not None
            else None
        )
        data = request.POST if writing else None
        form = None
        hint = ""
        if operation == "archive":
            title = f"Архивировать «{resource.name}»?"
            hint = (
                "Объект и его варианты исчезнут из нового выбора. История сохранится."
            )
            if writing:
                Resource.objects.filter(
                    Q(pk=resource.pk) | Q(parent=resource), is_active=True
                ).update(is_active=False)
                LogEntry.objects.log_actions(
                    user_id=request.user.pk,
                    queryset=[resource],
                    action_flag=CHANGE,
                    change_message="Архивирование в каталоге Workspace",
                )
                return redirect(f"{reverse('workspace-db:costs')}?archived=1")
        elif operation == "tariff":
            title = f"Изменить стоимость: {resource.name}"
            hint = (
                "Пустая ставка завершает действующую с указанной даты. "
                "Для бесплатного ресурса укажите 0. "
                "Для автоматического расчёта заявки нужна разовая или годовая "
                "ставка, действующая весь расчётный год."
            )
            today = timezone.localdate()
            current = resource.tariffs.filter(
                Q(valid_to__isnull=True) | Q(valid_to__gte=today),
                valid_from__lte=today, superseded_at__isnull=True,
            ).order_by("-valid_from", "-pk").first()
            initial = {"valid_from": today}
            if current:
                initial.update(rate=current.rate, currency=current.currency,
                               billing_period=current.billing_period,
                               valid_to=current.valid_to, source_ref=current.source_ref)
            form = CatalogTariffForm(
                data,
                instance=Tariff(resource=resource),
                initial=initial,
            )
            if writing and form.is_valid():
                try:
                    changed = save_tariff_version(form.save(commit=False))
                except ValidationError as error:
                    form.add_error(None, error)
                else:
                    if changed:
                        reason = form.cleaned_data["source_ref"]
                        LogEntry.objects.log_actions(
                            user_id=request.user.pk,
                            queryset=[resource],
                            action_flag=CHANGE,
                            change_message=f"Изменение тарифа Workspace: {reason}",
                        )
                    return redirect("workspace-db:costs")
        else:
            if operation == "variant":
                if resource.parent_id:
                    raise Http404
                if not resource.has_variants:
                    raise Http404
                title = f"Новый вариант: {resource.name}"
                form = CatalogResourceForm(
                    data, parent=resource, initial={"unit": resource.unit}
                )
            else:
                title = f"Изменить: {resource.name}" if resource else "Добавить объект"
                form = CatalogResourceForm(
                    data,
                    instance=resource,
                    parent=resource.parent if resource else None,
                )
            if writing and form.is_valid():
                saved = form.save()
                LogEntry.objects.log_actions(
                    user_id=request.user.pk,
                    queryset=[saved],
                    action_flag=CHANGE
                    if resource and operation != "variant"
                    else ADDITION,
                    change_message="Редактирование каталога Workspace",
                )
                return redirect("workspace-db:costs")
    return render(
        request,
        "workspace/db/resource_edit.html",
        {"form": form, "title": title, "hint": hint, "archive": operation == "archive"},
        status=400 if writing else 200,
    )


@login_required(login_url="workspace-db:login")
@require_http_methods(["GET", "POST"])
def department_state(request, pk):
    department = get_object_or_404(Department, pk=pk)
    if not can_edit_state(request.user, department):
        raise PermissionDenied
    filters = {"department": pk}
    years = {str(year) for year in range(2000, 2101)}
    if request.GET.get("year") in years:
        filters["year"] = request.GET["year"]
    back_url = f"{reverse('workspace-db:resources')}?{urlencode(filters)}"
    writing = request.method == "POST"
    data = request.POST if writing else None
    form = SnapshotForm(
        data,
        initial={"revision": snapshot_revision(department)} if not writing else None,
    )
    rows = SnapshotRows(data, prefix="rows")
    machines = SnapshotMachines(
        data, prefix="machines", form_kwargs={"department": department}
    )
    status = 400 if writing else 200
    if writing and all([form.is_valid(), rows.is_valid(), machines.is_valid()]):
        try:
            save_department_state(
                request.user,
                department,
                **form.cleaned_data,
                rows=[
                    row for row in rows.cleaned_data if row and not row.get("DELETE")
                ],
                machines=[
                    row
                    for row in machines.cleaned_data
                    if row and not row.get("DELETE")
                ],
            )
        except SnapshotConflict as error:
            form.add_error(None, str(error))
            status = 409
        except ValidationError as error:
            form.add_error(None, error)
        else:
            messages.success(request, "Текущее состояние сохранено.")
            return redirect(back_url)
    return render(
        request,
        "workspace/db/department_state.html",
        {
            "department": department,
            "back_url": back_url,
            "form": form,
            "rows": rows,
            "machines": machines,
            "allocations": department.allocations.select_related("resource__category"),
            "existing_machines": VirtualMachine.objects.filter(
                department=department, vcpu__gt=0
            ).select_related("department"),
        },
        status=status,
    )
