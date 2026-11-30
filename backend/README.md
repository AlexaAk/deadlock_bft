# Django-каркас БФТ

Python 3.11, Django 5.2 LTS, Django Templates и SQLite. `manage.py` — точка входа; `config/` содержит настройки и маршрутизацию; `templates/` — HTML-шаблоны. Стартовая страница доступна на `/`.

## Локальный запуск

Выполните из корня репозитория в bash или zsh:

```bash
uv sync --locked
export DJANGO_SECRET_KEY="$(uv run --locked python -c 'from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())')"
uv run --locked python backend/manage.py check
uv run --locked python backend/manage.py migrate
uv run --locked python backend/manage.py runserver 127.0.0.1:8000
```

Откройте <http://127.0.0.1:8000/>: появится заголовок «Планирование потребностей». База `backend/db.sqlite3` создаётся локально при миграции. Ключ из примера действует до закрытия оболочки; для повторного использования храните его локально вне Git. Сервер предназначен для локальной разработки.

По ссылке «Новая заявка» или адресу <http://127.0.0.1:8000/requests/new/> открывается интерактивный макет. Остатки и тарифы демонстрационные, черновик хранится в браузере, отправка имитируется. Страница не обращается к базе и доступна без миграций.

Для запуска всех тестов Django выполните из корня в оболочке с настроенным ключом:

```bash
uv run --locked python backend/manage.py test backend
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
