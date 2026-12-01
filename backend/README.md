# Django-каркас БФТ

Python 3.11, Django 5.2 LTS, Django Templates и SQLite. `manage.py` — точка входа; `config/` содержит настройки и маршрутизацию; `core/` — доменные модели; `templates/` — HTML-шаблоны. Стартовая страница доступна на `/`.

## Модель данных

`core` содержит 18 сущностей логической модели БФТ: подразделения, пользователей и роли, категории и ресурсы, тарифы, годовые лимиты, распределения и остатки, импорты состояния, заявки, позиции и компоненты, события, изменения лимитов, операции с ресурсами и наблюдения стоимости.

- `AUTH_USER_MODEL = core.AppUser`; пользователь хранит подразделение и отображаемое имя.
- `decision_event_id` в изменениях лимита и операциях ссылается на `request_event`: отдельной сущности решения в переданной модели нет.
- Количества и суммы хранятся в `Decimal`; категорийные поля позиции — в `form_data` (JSON).
- Ограничения уникальности и неотрицательности заданы в моделях и проверяются тестами.

## Workspace

`/workspace/` — рабочее пространство на Django Templates с входом через `AppUser`: заявки и черновики, предварительный расчёт, ресурсы подразделения и тарифы из `core`. Прежний интерфейс с данными в сессии доступен на `/workspace/demo/`. Маршруты, тестовый набор и границы текущего этапа — в [workspace/README.md](workspace/README.md).


## Локальный запуск

Для показа жюри используйте [инструкцию запуска и сценарий демо](../docs/DEMO-JURY.md): синтетическая база и готовые роли создаются одной командой.

Выполните из корня репозитория в bash или zsh:

```bash
uv sync --locked
export DJANGO_SECRET_KEY="$(uv run --locked python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())')"
uv run --locked python backend/manage.py check
uv run --locked python backend/manage.py migrate
uv run --locked python backend/manage.py runserver 127.0.0.1:8000
```

При первом добавлении `core` в ранее созданной локальной SQLite удалите `backend/db.sqlite3` и выполните `migrate` заново: история миграций старого каркаса ссылалась на встроенного пользователя. Прикладных данных в ней не было; файл исключён из Git.

Откройте <http://127.0.0.1:8000/>: появится заголовок «Планирование потребностей». База `backend/db.sqlite3` создаётся локально при миграции. Ключ из примера действует до закрытия оболочки; для повторного использования храните его локально вне Git. Сервер предназначен для локальной разработки. Админка доступна на `/admin/`; `createsuperuser` запросит логин, отображаемое имя и подразделение.

Для запуска всех тестов Django выполните из корня в оболочке с настроенным ключом:

```bash
uv run --locked python backend/manage.py test backend
```

Проверить, что модели и миграции не разошлись:

```bash
uv run --locked python backend/manage.py makemigrations --check --dry-run
```

Запустить линтер локально из корня: `uvx ruff check backend`.

GitHub Actions при каждом push и pull request проверяет `backend/` через Ruff, устанавливает зависимости из `uv.lock` и запускает `manage.py check` и все тесты Django.

## Локальный PostgreSQL

Добавьте `POSTGRES_PASSWORD` со своим локальным паролем в `.env` в корне репозитория. Оттуда же запустите:

```bash
docker compose up -d postgres
docker compose exec postgres pg_isready -U deadlock -d deadlock
```

База `deadlock`, пользователь `deadlock`, адрес `127.0.0.1:5432`. `pg_isready` должен вывести `accepting connections`. `docker compose down` останавливает контейнер, сохраняя данные в томе. Django пока использует SQLite.
