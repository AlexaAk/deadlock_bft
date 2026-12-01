import csv
import io
from decimal import Decimal
from urllib.parse import quote

from django.contrib import messages
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from workspace import demo
from workspace.forms import (
    NewRequestForm,
    PriceVariantForm,
    SnapshotAllocationForm,
    SnapshotPoolForm,
    parse_request_rows,
)


def _base_context(request, state):
    return {
        "roles": demo.ROLES,
        "current_role": state["role"],
    }


def _render(request, template, state, **extra):
    context = _base_context(request, state)
    context.update(extra)
    return render(request, template, context)


def _safe_next(request):
    target = request.POST.get("next") or reverse("workspace:dashboard")
    if not url_has_allowed_host_and_scheme(
        target,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return reverse("workspace:dashboard")
    return target


def _money_for_mode(value, mode):
    if mode == "unknown":
        return None
    if mode == "zero":
        return 0
    return value


def dashboard(request):
    state = demo.get_state(request)
    year = request.GET.get("year", "2026")
    if year not in demo.YEARLY:
        year = "2026"
    mode = request.GET.get("mode", "normal")
    if mode not in {"normal", "empty", "unknown", "zero"}:
        mode = "normal"

    data = demo.YEARLY[year]
    counts = (
        [[0, 0, 0], [0, 0, 0]]
        if mode == "empty"
        else [list(row) for row in data["counts"]]
    )
    statuses = [] if mode == "empty" else [list(row) for row in data["statuses"]]
    total = sum(sum(row) for row in counts)
    gradient = ""
    status_rows = []
    if total:
        offset = 0
        parts = []
        for index, (label, count) in enumerate(statuses):
            color = demo.STATUS_COLORS[index % len(demo.STATUS_COLORS)]
            start = offset
            offset += count / total * 100
            parts.append(f"{color} {start:.4f}% {offset:.4f}%")
            status_rows.append({"label": label, "count": count, "color": color})
        gradient = ", ".join(parts)

    sums = [
        sum(row[index] for row in data["budgets"])
        for index in range(3)
    ]
    budget = {
        "plan": _money_for_mode(sums[0], mode),
        "provided": _money_for_mode(sums[1], mode),
        "released": _money_for_mode(sums[2], mode),
        "fact": _money_for_mode(sums[0] + sums[1], mode),
        "reserve": _money_for_mode(data["reserve"], mode),
        "remaining": _money_for_mode(data["remaining"], mode),
    }
    count_rows = [
        {
            "dept": dept,
            "annual": counts[index][0],
            "provide": counts[index][1],
            "release": counts[index][2],
            "total": sum(counts[index]),
        }
        for index, dept in enumerate(demo.DEPARTMENTS[:2])
    ]
    budget_rows = []
    for index, dept in enumerate(demo.DEPARTMENTS[:2]):
        row = data["budgets"][index]
        budget_rows.append(
            {
                "dept": dept,
                "plan": _money_for_mode(row[0], mode),
                "provided": _money_for_mode(row[1], mode),
                "released": _money_for_mode(row[2], mode),
                "fact": _money_for_mode(row[0] + row[1], mode),
            }
        )
    resource_rows = []
    if data["resources"]:
        for index, dept in enumerate(demo.DEPARTMENTS[:2]):
            resource_rows.append({"dept": dept, "values": data["resources"][index]})

    return _render(
        request,
        "workspace/dashboard.html",
        state,
        year=year,
        years=["2025", "2026", "2027"],
        mode=mode,
        mode_links=[
            {"value": "normal", "label": "Обычная сводка"},
            {"value": "empty", "label": "Нет заявок"},
            {"value": "unknown", "label": "Неизвестны суммы"},
            {"value": "zero", "label": "Нулевые суммы"},
        ],
        counts=counts,
        count_rows=count_rows,
        statuses=statuses,
        status_rows=status_rows,
        total=total,
        gradient=gradient,
        sums=sums,
        budget=budget,
        budget_rows=budget_rows,
        resource_rows=resource_rows,
        year_data=data,
        dept_names=demo.DEPARTMENTS[:2],
        money_unknown=mode == "unknown",
    )


def request_list(request):
    state = demo.get_state(request)
    selected_status = request.GET.get("status", "")
    seen = set()
    rows = []
    for item in state["requests"]:
        if item["id"] in seen:
            continue
        seen.add(item["id"])
        if selected_status and item["status"] != selected_status:
            continue
        rows.append(
            {
                "request": item,
                "categories": demo.request_categories(item),
            }
        )
    statuses = list(
        dict.fromkeys([item["status"] for item in state["requests"]] + ["Закрыта"])
    )
    return _render(
        request,
        "workspace/requests/list.html",
        state,
        rows=rows,
        statuses=statuses,
        selected_status=selected_status,
        total_count=len(state["requests"]),
    )


def request_detail(request, pk):
    state = demo.get_state(request)
    item = demo.find_request(state, pk)
    if item is None:
        raise Http404("Заявка не найдена")
    return _render(
        request,
        "workspace/requests/detail.html",
        state,
        item=item,
        actions=demo.allowed_actions(state["role"], item),
        coverage=demo.coverage(state, item),
    )


@require_POST
def request_comment(request, pk):
    state = demo.get_state(request)
    item = demo.find_request(state, pk)
    if item is None:
        raise Http404("Заявка не найдена")
    text = request.POST.get("comment", "")
    if demo.add_comment(item, state["role"], text):
        demo.save_state(request, state)
        messages.success(request, "Комментарий добавлен в демо-заявку.")
    else:
        messages.error(request, "Введите комментарий.")
    return redirect("workspace:request-detail", pk=pk)


@require_POST
def request_action(request, pk):
    state = demo.get_state(request)
    item = demo.find_request(state, pk)
    if item is None:
        raise Http404("Заявка не найдена")
    new_status = request.POST.get("status", "")
    note = request.POST.get("reason", "")
    action = next(
        (
            candidate
            for candidate in demo.allowed_actions(state["role"], item)
            if candidate["status"] == new_status
        ),
        None,
    )
    if action is None:
        messages.error(request, "Для этой роли действие недоступно.")
    elif action.get("needs_reason") and not note.strip():
        messages.error(request, "Для возврата или отказа укажите причину.")
    elif demo.set_status(state, item, new_status, state["role"], note.strip()):
        demo.save_state(request, state)
        messages.success(request, "Демо-статус изменён; остатки не изменились.")
    else:
        messages.error(request, "Не удалось изменить статус.")
    return redirect("workspace:request-detail", pk=pk)


@require_POST
def set_role(request):
    state = demo.get_state(request)
    role = request.POST.get("role", "")
    if role in demo.ROLES:
        state["role"] = role
        demo.save_state(request, state)
        messages.success(request, f"Демо-аккаунт: {role}.")
    else:
        messages.error(request, "Неизвестная демо-роль.")
    return redirect(_safe_next(request))


def _display_rows(post):
    rows = []
    for index in range(50):
        if f"object_{index}" not in post:
            continue
        try:
            object_index = int(post.get(f"object_{index}", 11))
        except (TypeError, ValueError):
            object_index = 11
        try:
            qty = int(post.get(f"qty_{index}", ""))
        except (TypeError, ValueError):
            qty = 0
        rows.append(
            {
                "index": index,
                "object": object_index,
                "qty": qty,
                "basis": post.get(f"basis_{index}", "add"),
                "price": post.get(f"price_{index}", "1000"),
                "pending": f"pending_{index}" in post,
            }
        )
    if not rows:
        rows.append(
            {
                "index": 0,
                "object": 11,
                "qty": 10,
                "basis": "add",
                "price": "1000",
                "pending": False,
            }
        )
    return rows


def request_create(request):
    state = demo.get_state(request)
    if request.method == "POST":
        form = NewRequestForm(request.POST)
        request_type = request.POST.get("request_type", "provide")
        rows, row_errors = parse_request_rows(request.POST, request_type)
        if form.is_valid() and not row_errors and rows:
            data = form.cleaned_data
            known_costs = [
                Decimal(row["cost"])
                for row in rows
                if row["cost"] is not None
            ]
            amount = (
                None
                if any(row["cost"] is None for row in rows)
                else float(sum(known_costs))
            )
            type_label = dict(form.fields["request_type"].choices)[request_type]
            item = demo.add_request(
                state,
                {
                    "title": data["title"],
                    "dept": data["dept"],
                    "type": type_label,
                    "amount": amount,
                    "why": data["why"],
                    "contact": data["contact"],
                    "year": data["year"],
                    "desired_date": (
                        data["desired_date"].isoformat()
                        if data["desired_date"]
                        else ""
                    ),
                    "comment": data["comment"],
                    "items": [
                        {
                            "category": row["category"],
                            "resource": row["resource"],
                            "qty": row["qty"],
                            "basis": row["basis"],
                            "cost": (
                                None
                                if row["cost"] is None
                                else float(Decimal(row["cost"]))
                            ),
                        }
                        for row in rows
                    ],
                },
            )
            demo.save_state(request, state)
            messages.success(request, "Демо-заявка создана.")
            return redirect("workspace:request-detail", pk=item["id"])
        for error in row_errors:
            form.add_error(None, error)
    else:
        form = NewRequestForm(
            initial={
                "request_type": "provide",
                "title": "Ресурсы для проектной команды",
                "dept": demo.DEPARTMENTS[0],
                "contact": "Анна Смирнова",
                "year": 2027,
                "why": "",
                "comment": "",
            }
        )
    return _render(
        request,
        "workspace/requests/create.html",
        state,
        form=form,
        object_groups=demo.OBJECT_GROUPS,
        rows=_display_rows(request.POST if request.method == "POST" else {}),
        type_labels=demo.TYPE_LABELS,
    )


def resources(request):
    state = demo.get_state(request)
    dept = request.GET.get("dept", demo.DEPARTMENTS[0])
    if dept not in demo.DEPARTMENTS:
        dept = demo.DEPARTMENTS[0]
    allocations = [
        {
            **item,
            "unselected": max(0, item["approved"] - item["current"]),
            "over": item["current"] > item["approved"],
        }
        for item in state["alloc"]
        if item["dept"] == dept
    ]
    pool = [
        {"resource": demo.RESOURCES[index], "value": state["free"][index]}
        for index in range(3)
    ]
    return _render(
        request,
        "workspace/resources/index.html",
        state,
        departments=demo.DEPARTMENTS,
        selected_dept=dept,
        allocations=allocations,
        pool=pool,
        updated=state["updated"],
    )


def resources_snapshot(request):
    state = demo.get_state(request)
    allocations = [
        {"index": index, **item}
        for index, item in enumerate(state["alloc"])
    ]
    pool_form = SnapshotPoolForm(
        initial={
            "free_vcpu": state["free"][0],
            "free_ram": state["free"][1],
            "free_hdd": state["free"][2],
        }
    )
    return _render(
        request,
        "workspace/resources/snapshot.html",
        state,
        allocations=allocations,
        pool_form=pool_form,
        can_edit=state["role"] == "Специалист ДИТ",
        resources=demo.RESOURCES,
        updated=state["updated"],
    )


@require_POST
def snapshot_allocation(request, index):
    state = demo.get_state(request)
    if state["role"] != "Специалист ДИТ":
        messages.error(request, "Правка снимка доступна только роли «Специалист ДИТ».")
        return redirect("workspace:resources-snapshot")
    if index < 0 or index >= len(state["alloc"]):
        raise Http404("Строка снимка не найдена")
    form = SnapshotAllocationForm(request.POST)
    if form.is_valid():
        entry = state["alloc"][index]
        entry["current"] = form.cleaned_data["current"]
        entry["approved"] = form.cleaned_data["approved"]
        state["updated"] = demo.now_label()
        demo.save_state(request, state)
        messages.success(request, "Демо-снимок обновлён.")
    else:
        messages.error(request, "Нужны два неотрицательных целых значения.")
    return redirect("workspace:resources-snapshot")


@require_POST
def snapshot_pool(request):
    state = demo.get_state(request)
    if state["role"] != "Специалист ДИТ":
        messages.error(request, "Правка пула доступна только роли «Специалист ДИТ».")
        return redirect("workspace:resources-snapshot")
    form = SnapshotPoolForm(request.POST)
    if form.is_valid():
        state["free"] = [
            form.cleaned_data["free_vcpu"],
            form.cleaned_data["free_ram"],
            form.cleaned_data["free_hdd"],
        ]
        state["updated"] = demo.now_label()
        demo.save_state(request, state)
        messages.success(request, "Свободный пул обновлён в демо-снимке.")
    else:
        messages.error(request, "Пул должен состоять из трёх неотрицательных чисел.")
    return redirect("workspace:resources-snapshot")


@require_POST
def snapshot_import(request):
    state = demo.get_state(request)
    if state["role"] != "Специалист ДИТ":
        messages.error(request, "Импорт снимка доступен только роли «Специалист ДИТ».")
        return redirect("workspace:resources-snapshot")
    upload = request.FILES.get("file")
    if upload is None:
        messages.error(request, "Выберите CSV-файл.")
        return redirect("workspace:resources-snapshot")
    if upload.size > 200_000:
        messages.error(request, "Лимит демо-файла — 200 КБ.")
        return redirect("workspace:resources-snapshot")
    try:
        text = upload.read().decode("utf-8-sig")
        reader = csv.reader(io.StringIO(text), delimiter=";")
        rows = [row for row in reader if any(cell.strip() for cell in row)]
    except (UnicodeDecodeError, csv.Error):
        messages.error(request, "Не удалось прочитать CSV.")
        return redirect("workspace:resources-snapshot")
    if not rows or rows[0] != [
        "department",
        "resource",
        "current",
        "approved",
    ]:
        messages.error(request, "Неверные заголовки. Используйте образец.")
        return redirect("workspace:resources-snapshot")
    changes = []
    seen = set()
    try:
        for line_number, row in enumerate(rows[1:], start=2):
            if len(row) != 4 or any(not cell.strip() for cell in row):
                raise ValueError(f"Строка {line_number}: нужны четыре значения.")
            dept_code, resource_code, current, approved = (int(cell) for cell in row)
            if dept_code < 0 or dept_code >= len(demo.DEPARTMENTS):
                raise ValueError(f"Строка {line_number}: неверный код отдела.")
            if resource_code < 0 or resource_code >= len(demo.RESOURCES):
                raise ValueError(f"Строка {line_number}: неверный код ресурса.")
            if current < 0 or approved < 0:
                raise ValueError(f"Строка {line_number}: отрицательный объём.")
            key = (dept_code, resource_code)
            if key in seen:
                raise ValueError(f"Строка {line_number}: повтор строки.")
            seen.add(key)
            changes.append(
                {
                    "dept": demo.DEPARTMENTS[dept_code],
                    "resource": demo.RESOURCES[resource_code],
                    "current": current,
                    "approved": approved,
                }
            )
        if not changes:
            raise ValueError("Нет данных.")
    except ValueError as error:
        messages.error(request, str(error))
        return redirect("workspace:resources-snapshot")
    for change in changes:
        entry = next(
            (
                item
                for item in state["alloc"]
                if item["dept"] == change["dept"]
                and item["resource"] == change["resource"]
            ),
            None,
        )
        if entry is not None:
            entry["current"] = change["current"]
            entry["approved"] = change["approved"]
    state["updated"] = demo.now_label()
    demo.save_state(request, state)
    messages.success(
        request,
        f"Применено строк: {len(changes)}. Неперечисленные строки сохранены.",
    )
    return redirect("workspace:resources-snapshot")


def snapshot_sample(request):
    content = (
        "\ufeffdepartment;resource;current;approved\n"
        "0;0;10;20\n"
        "0;1;16;32\n"
    )
    response = HttpResponse(content, content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="snapshot-demo.csv"'
    return response


def _price_range(variants):
    known = []
    for variant in variants:
        if variant["price"] not in ("", None):
            known.append(float(variant["price"]))
    if not known:
        return "Не задана"
    low, high = min(known), max(known)
    amount = (
        f"{low:,.0f}".replace(",", " ")
        if low == high
        else f"{low:,.0f}–{high:,.0f}".replace(",", " ")
    )
    suffix = " · есть неуточнённые" if len(known) < len(variants) else ""
    return f"{amount} ₽{suffix}"


def costs(request):
    state = demo.get_state(request)
    categories = [group["name"] for group in demo.OBJECT_GROUPS]
    category = request.GET.get("category", categories[0])
    if category not in categories:
        category = categories[0]
    objects = []
    for group in demo.OBJECT_GROUPS:
        if group["name"] != category:
            continue
        for obj in group["objects"]:
            variants = [
                {"index": index, **variant}
                for index, variant in enumerate(state["price_variants"])
                if variant["object"] == obj["index"]
            ]
            objects.append(
                {
                    **obj,
                    "variants": variants,
                    "count": len(variants),
                    "price_range": _price_range(variants),
                }
            )
    return _render(
        request,
        "workspace/costs/index.html",
        state,
        categories=categories,
        selected_category=category,
        objects=objects,
    )


def _costs_redirect(category, object_index):
    if not category:
        category = demo.OBJECTS[object_index][0]
    return redirect(f"{reverse('workspace:costs')}?category={quote(category)}")


@require_POST
def cost_variant_save(request):
    state = demo.get_state(request)
    form = PriceVariantForm(request.POST)
    if form.is_valid():
        object_index = form.cleaned_data["object_index"]
        variant_index = form.cleaned_data.get("variant_index")
        payload = {
            "object": object_index,
            "name": form.cleaned_data["name"].strip(),
            "price": form.cleaned_data["price"],
        }
        if (
            variant_index is not None
            and 0 <= variant_index < len(state["price_variants"])
        ):
            state["price_variants"][variant_index] = payload
        else:
            state["price_variants"].append(payload)
        demo.save_state(request, state)
        messages.success(request, "Вариант сохранён в демо-каталоге.")
    else:
        messages.error(
            request,
            "Проверьте название и цену: пусто или неотрицательное число "
            "не более чем с двумя знаками после запятой.",
        )
    return _costs_redirect(
        request.POST.get("category", ""),
        form.cleaned_data["object_index"] if form.is_valid() else 1,
    )


@require_POST
def cost_variant_delete(request, index):
    state = demo.get_state(request)
    if 0 <= index < len(state["price_variants"]):
        removed = state["price_variants"].pop(index)
        demo.save_state(request, state)
        messages.success(request, "Вариант удалён из демо-каталога.")
        return _costs_redirect(
            request.POST.get("category", ""),
            removed["object"],
        )
    messages.error(request, "Вариант не найден.")
    return redirect("workspace:costs")


def annual_summary(request):
    state = demo.get_state(request)
    plans = [
        item for item in state["requests"] if item["type"] == demo.TYPES[0]
    ]
    known_costs = [item["amount"] for item in plans if item["amount"] is not None]
    total = sum(known_costs)
    unknown = any(item["amount"] is None for item in plans)
    by_dept = []
    for dept in demo.DEPARTMENTS:
        dept_plans = [item for item in plans if item["dept"] == dept]
        by_dept.append({"dept": dept, "plans": dept_plans})
    return _render(
        request,
        "workspace/plans/summary.html",
        state,
        plans=plans,
        total=total,
        unknown=unknown,
        by_dept=by_dept,
        represented=len({item["dept"] for item in plans}),
    )


def annual_summary_csv(request):
    state = demo.get_state(request)
    plans = [
        item for item in state["requests"] if item["type"] == demo.TYPES[0]
    ]
    output = io.StringIO()
    writer = csv.writer(output, delimiter=";")
    writer.writerow(["id", "department", "status", "cost"])
    for item in plans:
        writer.writerow(
            [
                item["id"],
                item["dept"],
                item["status"],
                "Уточняется" if item["amount"] is None else item["amount"],
            ]
        )
    response = HttpResponse(
        "\ufeff" + output.getvalue(),
        content_type="text/csv; charset=utf-8",
    )
    response["Content-Disposition"] = 'attachment; filename="annual-demo.csv"'
    return response
