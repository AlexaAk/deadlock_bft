# ORM-MODELS-001 — Django-модели по логической модели БФТ

- Issue: не открыт. Владелец: Стёпа. Статус: Review.
- Источник: логическая модель данных БФТ (crow's foot), переданная пользователем 01.12.2026; 18 сущностей: department, app_user, role, user_role, category, resource, tariff, annual_limit, allocation, resource_balance, state_import, request, request_item, request_component, request_event, annual_approval_change, resource_operation, cost_observation.
- Границы: приложение `core`, модели, миграции, админка и тесты модели. Без бизнес-сервисов, API, UI, импорта Excel и правил согласования.
- Допущения: `app_user` реализуется кастомной моделью Django; `decision_event_id` ссылается на `request_event` (отдельной сущности в переданной модели нет); денежные суммы и количества — Decimal; категорийные поля позиции — JSON; статусы — коды жизненного цикла из `docs/lifecycle/model.json`.

## Приёмка

- [x] Все 18 сущностей и связи из модели выражены моделями Django.
- [x] Уникальности department+resource+year, department+resource, resource (balance), user+role, decision_event+component и execution_key/operation_seq проверяются тестами.
- [x] `manage.py check`, `makemigrations --check`, `migrate`, тесты и Ruff проходят.
- [x] Админка открывает справочники и заявки без ошибок.
- [x] Расхождения и неподтверждённые поля перечислены в передаче.

## План

- [x] Добавить приложение `core`, `AUTH_USER_MODEL`, модели и ограничения.
- [x] Создать миграцию и проверить схему на чистой SQLite.
- [x] Зарегистрировать модели в админке, добавить тесты моделей.
- [x] Обновить README backend и task.

## Итог и передача

Файлы:
- `backend/core/models.py` — 18 моделей, коды статусов/видов/операций, ограничения.
- `backend/core/migrations/0001_initial.py` — начальная схема.
- `backend/core/admin.py` — регистрация моделей и inline-связи.
- `backend/core/tests.py` — 14 тестов моделей и админки.
- `backend/config/settings.py` — `core` в `INSTALLED_APPS`, `AUTH_USER_MODEL`.
- `backend/config/urls.py` — маршрут `/admin/`.
- `backend/README.md` — состав модели и команды проверки.
- `tasks/ORM-MODELS-001.md` — эта задача.

Команды, фактические результаты, дата и SHA / diff:
- База: `a5039e0`; изменения в рабочем дереве, commit/PR не создавались.
- `DJANGO_SECRET_KEY=... uv run --locked python backend/manage.py check` — 0 issues.
- `... makemigrations --check --dry-run` — No changes detected.
- `... migrate` на чистой `backend/db.sqlite3` — все миграции применены.
- `... test backend` — 18 тестов, OK.
- `uvx ruff check backend` — All checks passed.
- `python tools/check_kit.py` — OK.
- Таблицы SQLite перечитаны: 18 доменных таблиц, имена и FK-колонки соответствуют диаграмме; `import_id` сохранён как имя колонки.

Не проверено / ограничения:
- `decision_event_id` ссылается на `request_event`, потому что отдельной сущности `decision_event` в переданной модели нет; семантику решения нужно подтвердить у Андрея.
- `user_role` получила суррогатный `id` и уникальность `user+role` вместо составного PK: логическая уникальность сохранена, Django-админка и связи проще.
- Категорийные поля позиции (`получатели`, `квартал`, `даты проекта`, `сценарии`, `токены`) сведены в `form_data` JSON; отдельные колонки не выделены до уточнения словаря данных.
- Значения `стадия оценки` и `источник` не ограничены choices: точный перечень в источниках не найден.
- SQLite — локальная БД; PostgreSQL из `compose.yaml` не подключался.
- Миграция проверена на чистой базе; перенос старых данных не требуется, прикладных записей не было.

Решение / ADR:
- `AUTH_USER_MODEL = core.AppUser`; доменные роли (`role`/`user_role`) отделены от Django-групп и прав.
- `decision_event_id` → `request_event`; зафиксировано в README и DECISIONS.

Блокер и ответственный:
- Нет блокера для разработки. Подтверждение маппинга `decision_event` и состава `form_data` — за владельцем данных Андреем.

Следующий конкретный шаг:
- Согласовать с Андреем `decision_event` и словарь категорийных полей; затем подключить бизнес-сервисы и API, не меняя схему без миграции.

Урок при наличии:
- Проверять админку тестом через `/admin/`: `manage.py check` не ловит отсутствие маршрута. См. `tasks/history/2026-12-01-orm-models.md`.
