# Workspace БФТ

Демонстрационное рабочее пространство на Django Templates. Логика и состав экранов перенесены из `docs/prototypes/workspace-prototype.html`; оформление — из `docs/design-system` (BFT Sans, красно-синяя палитра, компоненты UI Kit).

## Что внутри

| Маршрут | Экран |
|---|---|
| `/workspace/` | Сводка, `?year=2025|2026|2027&mode=normal|empty|unknown|zero` |
| `/workspace/requests/` | Список заявок, `?status=...` |
| `/workspace/requests/new/` | Демо-форма новой заявки |
| `/workspace/requests/<id>/` | Карточка, комментарии, решения и история |
| `/workspace/resources/` | Ресурсы отдела, `?dept=...` |
| `/workspace/resources/snapshot/` | Снимок, правка строки/пула, CSV |
| `/workspace/costs/` | Каталог стоимости, `?category=...` |
| `/workspace/plans/summary/` | Годовой свод и экспорт CSV |

Старые маршруты `/requests/...`, `/resources/import/` и `/plans/summary/` не изменялись.

## Данные и роли

- Состояние лежит в `request.session["workspace_demo_v1"]`; это синтетические данные, а не записи `core`-моделей. Очистка сессии возвращает seed.
- Роль переключается в шапке и тоже хранится в сессии. «Специалист ДИТ» может править снимок; остальные роли видят его только для чтения. Это демонстрационная матрица, не согласованные полномочия.
- Создание заявки добавляет её в демо-список со статусом «Черновик». Полный набор категорийных полей формы v2 и реальная отправка не реализованы.

## Запуск и проверки

Из корня репозитория:

```bash
uv sync --locked
export DJANGO_SECRET_KEY="$(uv run --locked python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())')"
uv run --locked python backend/manage.py runserver 127.0.0.1:8000
```

Откройте <http://127.0.0.1:8000/workspace/>. В локальном режиме `DEBUG` включён по умолчанию (`DJANGO_DEBUG=1`), поэтому `runserver` отдаёт CSS, шрифты и JS из `docs/design-system` и `workspace/static`.

```bash
uv run --locked python backend/manage.py test backend
uvx ruff check backend
```

Ограничения и решения: `docs/superpowers/specs/2026-12-01-workspace-design.md`.
