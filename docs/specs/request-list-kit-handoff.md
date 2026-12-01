# Список заявок — отдельный кандидат под дизайн-кит

Статус: **Review**, 02.12.2026. Сначала просмотр пользователя; интеграция не выполнена. Основа: main `443e2a6`.

## Что показать
- `docs/prototypes/request-list-kit-preview.html` — автономное HTML-превью; три синтетические заявки, длинное название, несколько категорий. Статусный фильтр работает локально. Переходы и отправка форм, включая выход, перехватываются; рабочие URL не вызываются.
- `local/context/request-list-kit/list-1440.png`, `list-390.png` — просмотренные desktop/mobile.

## Что передать Стёпе после согласования
Единственная замена: содержимое `docs/prototypes/request-list-kit.list.django.html` → `backend/workspace/templates/workspace/db/list.html`.
Обязательных изменений views/models/URLs/JS нет. Внутри шаблона локальные стили `.rl-kit`, чтобы текущий workspace.css не перекрывал брендовые кнопки; глобальные CSS не заменять.

Зависимости остаются существующие: `workspace/db/base.html` → `workspace/base.html`, теги `workspace_ui`, static `bft.css`, `workspace/workspace.css`, `bft.js`, `workspace/request_list.js`, шрифты. Превью подключает kit из `../design-system/`, workspace-ассеты из `../../backend/workspace/static/workspace/`. При перемещении HTML эти относительные пути нужно сохранить или скорректировать.

## Сохранённый контракт
- Контекст `can_create`, `access_denied`, `detail_missing`, `filter_error`, `load_error`, `statuses`, `status`, `found`, `rows`.
- Каждая строка — `row.entry.pk/title/department.name/kind`, `row.categories`, `row.status_label`. Уникальность ID и объединение категорий по ID обеспечиваются текущим readmodel; шаблон их не подменяет. Название уже есть в main; используется реальное `entry.title` с прежним fallback.
- Существующие URL `workspace-db:request-list/request-create/request-detail` и GET-параметр `status`, выбранное значение, aria-invalid, фильтровые и загрузочные ошибки, retry, пустые состояния, 403/404-сообщения.
- `data-request-list-filter/loading/result/retry` сохранены для текущего request_list.js. Серверные ограничения доступа и HTTP-коды определяет неизменённый db_views.
- Пять колонок в прежнем порядке; создание справа от заголовка; фильтр отдельным блоком над найденными заявками. Таблица на узком экране прокручивается внутри собственной области с клавиатурным фокусом; страница не расширяется.

## Отличия от макета и границы
Счётчик расположен в начале панели результатов непосредственно над таблицей. Это сохраняет единый контейнер скрытия/показа для существующего JS без его изменения. Новые фильтры по категориям/годам, пагинация и несуществующие действия не добавлены. Шапка и меню наследуются из текущей реализации Django. Синтетическая проверка не доказывает работу БД или всех полномочий в реальной сессии.

## Проверка
`local/context/request-list-kit/build.py` создаёт кандидат из актуального list.html.
`.../.preview/stepa-current/.venv/Scripts/python.exe local/context/request-list-kit/render.py` — реальное Django-наследование/includes на синтетическом контексте: normal, empty, filtered-empty, filter-error, load-error, denied, missing; 7 успешных рендеров, три строки/пять колонок проверены.
Bundled Node + `local/context/request-list-kit/smoke.cjs` — Edge1440/390: нет pageerror, нет горизонтального переполнения документа, шрифты loaded, локальный фильтр оставляет одну закрытую заявку. PNG просмотрены; выявленное перекрытие кнопок workspace.css устранено scoped-стилями и перепроверено. Отчёты: checks.json/browser-checks.json. Рабочие backend/БД/сервер8002 не менялись.
