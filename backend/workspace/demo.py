"""Synthetic demo data for the workspace UI.

Nothing here writes to the domain models. The state lives in the Django
session and is intentionally disposable.
"""

from copy import deepcopy

from django.utils import timezone

STATE_KEY = "workspace_demo_v1"
SCHEMA_VERSION = 1

DEPARTMENTS = [
    "Дирекция заказных разработок",
    "Дирекция ИТ",
    "Дирекция маркетинга",
]

ROLES = ["Заявитель", "Специалист ДИТ", "ИТ-директор"]

TYPES = ["Годовой план", "Предоставление", "Освобождение"]

TYPE_LABELS = {
    "annual": "Годовой план",
    "provide": "Предоставление",
    "release": "Освобождение",
}

STATUSES = [
    "Черновик",
    "На проверке",
    "На согласовании",
    "На доработке",
    "Утверждена",
    "В исполнении",
    "Ожидает подтверждения",
    "Закрыта",
    "Отклонена",
]

STATUS_TONES = {
    "Черновик": "neutral",
    "На проверке": "info",
    "На согласовании": "progress",
    "На доработке": "warning",
    "Утверждена": "approved",
    "В исполнении": "info",
    "Ожидает подтверждения": "warning",
    "Закрыта": "success",
    "Отклонена": "danger",
}

RESOURCES = ["vCPU", "RAM, Gb*", "HDD, Gb*", "Нейрошлюз, лицензии"]

# (category, name, unit)
OBJECTS = [
    ("Оборудование", "Компьютер", "шт."),
    ("Оборудование", "Ноутбук", "шт."),
    ("Оборудование", "Монитор", "шт."),
    ("Оборудование", "Гарнитура", "шт."),
    ("Оборудование", "Оргтехника", "ед."),
    ("Оборудование", "Веб-камера", "шт."),
    ("Оборудование", "Комплект нового сотрудника", "компл."),
    ("ПО и лицензии", "Программное обеспечение", "ед."),
    ("ПО и лицензии", "Figma (Editor)", "лиц."),
    ("ПО и лицензии", "Нейрошлюз", "лиц."),
    ("Виртуализация", "Виртуальная машина", "ВМ"),
    ("Виртуализация", "vCPU", "vCPU"),
    ("Виртуализация", "RAM", "Gb*"),
    ("Виртуализация", "HDD", "Gb*"),
    ("Защита сети", "Виртуальный VipNet", "ед."),
    ("Защита сети", "Аппаратный кластер VipNet", "кластер"),
    ("Публикации и защита", "Публикуемый веб-сервис", "сервис"),
    ("Публикации и защита", "Защита WAF", "сервис"),
    ("Локальные LLM", "Доступ сотрудников к LLM", "сотр."),
    ("Локальные LLM", "Токены LLM", "токен/день/сотр."),
    ("Стенды", "Демонстрационный стенд", "стенд"),
]

OBJECT_GROUPS = []
for _category in dict.fromkeys(item[0] for item in OBJECTS):
    OBJECT_GROUPS.append(
        {
            "name": _category,
            "objects": [
                {"index": index, "name": item[1], "unit": item[2]}
                for index, item in enumerate(OBJECTS)
                if item[0] == _category
            ],
        }
    )

STATUS_COLORS = ["#eb1932", "#052a77", "#004cae", "#1f7a4d", "#8a4b00"]

YEARLY = {
    "2025": {
        "counts": [[1, 2, 1], [1, 1, 0]],
        "statuses": [["Закрыта", 6]],
        "budgets": [[480000, 24000, 6000], [320000, 16000, 4000]],
        "reserve": 160000,
        "remaining": 120000,
        "resources": [[6, 24, 150, 4, 6], [3, 12, 80, 2, 3]],
        "note": "Закрытый год · только статистика и финализированные заявки",
        "snapshot": "итоговый срез 2025",
        "source": "итоговый снимок 2025",
    },
    "2026": {
        "counts": [[2, 3, 1], [1, 2, 1]],
        "statuses": [
            ["Черновик", 1],
            ["На рассмотрении", 3],
            ["На доработке", 1],
            ["К исполнению", 2],
            ["Закрыта", 3],
        ],
        "budgets": [[600000, 60000, 10000], [400000, 40000, 5000]],
        "reserve": 200000,
        "remaining": 150000,
        "resources": [[8, 32, 200, 5, 7], [4, 16, 100, 3, 4]],
        "note": "Текущий год · актуальные заявки и распределение",
        "snapshot": "снимок 01.12.2026",
        "source": "актуально на 01.12.2026",
    },
    "2027": {
        "counts": [[1, 0, 0], [1, 0, 0]],
        "statuses": [["Черновик", 1], ["На рассмотрении", 1]],
        "budgets": [[700000, 0, 0], [500000, 0, 0]],
        "reserve": None,
        "remaining": None,
        "resources": None,
        "note": "Планирование · только осенние бюджеты на 2027 год",
        "snapshot": "плановый срез 2027",
        "source": "фактический снимок на 2027 год ещё не сформирован",
    },
}

DEFAULT_ROLE = "Заявитель"


def now_label():
    return timezone.localtime().strftime("%d.%m.%Y, %H:%M")


def seed_state():
    return {
        "version": SCHEMA_VERSION,
        "role": DEFAULT_ROLE,
        "requests": [
            {
                "id": 1042,
                "title": "Мощности для тестового окружения",
                "dept": DEPARTMENTS[0],
                "type": TYPES[1],
                "status": "На согласовании",
                "amount": 20000,
                "why": "Дополнительное окружение для проекта.",
                "contact": "Анна Смирнова · демо",
                "year": 2027,
                "items": [
                    {
                        "category": "Виртуализация",
                        "resource": "vCPU",
                        "qty": 20,
                        "basis": "Дополнительный",
                        "cost": 20000,
                    }
                ],
                "comments": [],
                "history": [
                    {
                        "date": "30.11.2026, 16:20",
                        "text": "Передана на согласование",
                    }
                ],
            },
            {
                "id": 1041,
                "title": "Возврат неиспользуемой памяти",
                "dept": DEPARTMENTS[0],
                "type": TYPES[2],
                "status": "В исполнении",
                "amount": 4000,
                "why": "Завершение проекта.",
                "contact": "Анна Смирнова · демо",
                "year": 2027,
                "items": [
                    {
                        "category": "Виртуализация",
                        "resource": "RAM, Gb*",
                        "qty": 8,
                        "basis": "Освобождение",
                        "cost": 4000,
                    }
                ],
                "comments": [],
                "history": [
                    {
                        "date": "30.11.2026, 15:40",
                        "text": "ДИТ принял освобождение",
                    }
                ],
            },
            {
                "id": 1040,
                "title": "Потребности дирекции на 2027 год",
                "dept": DEPARTMENTS[1],
                "type": TYPES[0],
                "status": "На проверке",
                "amount": 85000,
                "why": "Годовой сбор потребностей.",
                "contact": "Анна Смирнова · демо",
                "year": 2027,
                "items": [
                    {
                        "category": "Оборудование",
                        "resource": "Ноутбук",
                        "qty": 2,
                        "basis": "Дополнительный",
                        "cost": 60000,
                    },
                    {
                        "category": "Нейрошлюз",
                        "resource": "Нейрошлюз",
                        "qty": 10,
                        "basis": "Общий",
                        "cost": 25000,
                    },
                ],
                "comments": [],
                "history": [
                    {
                        "date": "30.11.2026, 14:30",
                        "text": "План представлен",
                    }
                ],
            },
            {
                "id": 1039,
                "title": "Лицензии для новой команды",
                "dept": DEPARTMENTS[2],
                "type": TYPES[1],
                "status": "На доработке",
                "amount": None,
                "why": "Инструменты для работы команды.",
                "contact": "Анна Смирнова · демо",
                "year": 2027,
                "items": [
                    {
                        "category": "ПО и лицензии",
                        "resource": "ПО «Редактор», именная лицензия",
                        "qty": 3,
                        "basis": "Дополнительный",
                        "cost": None,
                    }
                ],
                "comments": [
                    {
                        "author": "Специалист ДИТ",
                        "date": "30.11.2026, 14:10",
                        "text": "Уточните получателей и метрику лицензий.",
                    }
                ],
                "history": [
                    {
                        "date": "30.11.2026, 14:10",
                        "text": "Возврат с комментарием",
                    }
                ],
            },
        ],
        "alloc": [
            {
                "dept": dept,
                "resource": resource,
                "current": [10, 16, 150, 60][index] * (dept_index + 1),
                "approved": [20, 32, 200, 60][index] * (dept_index + 1),
            }
            for dept_index, dept in enumerate(DEPARTMENTS)
            for index, resource in enumerate(RESOURCES)
        ],
        "free": [64, 128, 1000],
        "price_variants": [
            {"object": 1, "name": "Lenovo", "price": "60000"},
            {"object": 1, "name": "MacBook", "price": "200000"},
        ],
        "updated": "30.11.2026, 16:00",
    }


def _valid_state(state):
    return (
        isinstance(state, dict)
        and state.get("version") == SCHEMA_VERSION
        and isinstance(state.get("requests"), list)
        and isinstance(state.get("alloc"), list)
        and isinstance(state.get("free"), list)
        and len(state["free"]) == 3
        and isinstance(state.get("price_variants"), list)
        and state.get("role") in ROLES
    )


def get_state(request):
    state = request.session.get(STATE_KEY)
    if not _valid_state(state):
        state = seed_state()
        save_state(request, state)
    return deepcopy(state)


def save_state(request, state):
    request.session[STATE_KEY] = deepcopy(state)
    request.session.modified = True


def reset_state(request):
    state = seed_state()
    save_state(request, state)
    return state


def next_request_id(state):
    return max((item["id"] for item in state["requests"]), default=1042) + 1


def find_request(state, request_id):
    return next(
        (item for item in state["requests"] if item["id"] == int(request_id)),
        None,
    )


def request_categories(item):
    categories = []
    for row in item.get("items", []):
        category = row.get("category", "Виртуализация")
        if category not in categories:
            categories.append(category)
    return categories


def coverage(state, item):
    if item.get("type") != TYPES[1] or len(item.get("items", [])) != 1:
        return None
    row = item["items"][0]
    allocation = next(
        (
            entry
            for entry in state["alloc"]
            if entry["dept"] == item["dept"] and entry["resource"] == row["resource"]
        ),
        None,
    )
    if allocation is None:
        return None
    available = max(0, allocation["approved"] - allocation["current"])
    covered = min(row["qty"], available)
    extra = max(0, row["qty"] - covered)
    cost = None if row["cost"] is None else row["cost"] * extra / row["qty"]
    return {
        "allocation": allocation,
        "available": available,
        "covered": covered,
        "extra": extra,
        "cost": cost,
    }


def allowed_actions(role, item):
    status = item["status"]
    type_label = item["type"]
    if role == "Заявитель":
        if status == "На доработке":
            return [{"status": "На проверке", "label": "Повторно отправить"}]
        if status == "Ожидает подтверждения" and type_label == TYPES[1]:
            return [{"status": "Закрыта", "label": "Подтвердить получение"}]
        return []
    if role == "ИТ-директор":
        if status == "На согласовании":
            return [
                {"status": "Утверждена", "label": "Согласовать"},
                {
                    "status": "На доработке",
                    "label": "Вернуть",
                    "needs_reason": True,
                },
                {
                    "status": "Отклонена",
                    "label": "Отказать",
                    "needs_reason": True,
                },
            ]
        return []
    if status == "На проверке":
        if type_label == TYPES[2]:
            return [
                {"status": "В исполнении", "label": "Принять освобождение"},
                {
                    "status": "На доработке",
                    "label": "Вернуть",
                    "needs_reason": True,
                },
            ]
        return [
            {"status": "На согласовании", "label": "Передать на согласование"},
            {
                "status": "На доработке",
                "label": "Вернуть",
                "needs_reason": True,
            },
        ]
    if status == "Утверждена" and type_label != TYPES[0]:
        return [{"status": "В исполнении", "label": "Принять к исполнению"}]
    if status == "В исполнении":
        if type_label == TYPES[2]:
            return [{"status": "Закрыта", "label": "Зафиксировать освобождение"}]
        return [
            {
                "status": "Ожидает подтверждения",
                "label": "Зафиксировать исполнение",
            }
        ]
    return []


def set_status(state, item, status, role, note=""):
    if status not in STATUSES:
        return False
    if not any(action["status"] == status for action in allowed_actions(role, item)):
        return False
    old_status = item["status"]
    item["status"] = status
    item["history"].append(
        {"date": now_label(), "text": f"{old_status} → {status} · {role}"}
    )
    if note:
        item["comments"].append(
            {"author": role, "date": now_label(), "text": note}
        )
    return True


def add_comment(item, role, text):
    text = text.strip()
    if not text:
        return False
    item["comments"].append(
        {"author": role, "date": now_label(), "text": text[:2000]}
    )
    item["history"].append(
        {"date": now_label(), "text": f"Добавлен комментарий · {role}"}
    )
    return True


def add_request(state, payload):
    item = {
        "id": next_request_id(state),
        "status": "Черновик",
        "comments": [],
        "history": [{"date": now_label(), "text": "Создана в демо-workspace"}],
        **payload,
    }
    state["requests"].append(item)
    return item


def object_name(index):
    return OBJECTS[index][1]


def object_unit(index):
    return OBJECTS[index][2]


def object_category(index):
    return OBJECTS[index][0]
