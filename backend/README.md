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

Для проверки маршрутов выполните в оболочке с настроенным ключом:

```bash
uv run --locked python backend/manage.py test config
```
