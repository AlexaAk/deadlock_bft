# REQUEST-CREATE-KIT-001 — создание/доработка заявки под дизайн-кит

Дата: 02.12.2026. Issue / PR: не создавались. Статус: **Review**.
Владелец: агент request_create_kit; reviewer — координатор; принятие — пользователь после просмотра.

Поручение: прямое решение пользователя пересобрать остальные экраны разными агентами под дизайн-кит с расположением из нашего макета и минимальными Django-правками; родитель `tasks/SCREENS-KIT-PACK-001.md`, прочитан целиком. Подзадача ограничена созданием/доработкой заявки.

Цель и границы: отдельное HTML-превью и Django-кандидат, сохраняющий реальные формы/formsets/CSRF/revision/DELETE/ошибки/JS hooks. Запись только собственных `request-create-kit*`, task/рефлексии и local/context/request-create-kit/**. Никаких backend, общего макета, БД/стенда, Google, веток/worktree, commit/push или новых агентов.

Вход → выход: актуальные create.html/request_row.html/db_forms/db_views/db_request.js, EMBED_FORM из workspace-prototype.html и docs/design-system → отдельное preview, create+row кандидаты, handoff, render/browser evidence.
Зависимости / базовый SHA: при чтении HEAD `443e2a6`; при передаче HEAD `6d8c45d` (параллельная интеграция карточки), SHA256 исходных create/row не изменились. Точные значения в checks.json. Оценка: один проход; фактическое время не замерялось.

## Приёмка

- [x] Отдельное раннее превью передано координатору до финального handoff.
- [x] Расположение основных блоков и полей сверено с извлечённым EMBED_FORM; kit-стили и текущее base наследование.
- [x] Render Django 5.2.19: new/draft/rework/calculated; обязательные hooks найдены.
- [x] Edge desktop/mobile без overflow, 0 JS-ошибок; add/remove, существующая ВМ и annual→2027 проверены.
- [x] Ограничения, отличия от макета и точное подключение описаны.
- [ ] Просмотр/принятие пользователем; внедрение не разрешалось исполнителю.

## План / факт

Прочитаны инструкции, текущий контракт и макет. Созданы кандидаты, synthetic render и Edge smoke. Исправлен synthetic сценарий скрытого поля ВМ и categoryCode, повтор завершился успешно. Визуально просмотрены desktop и mobile. Живые файлы приложения не менялись.

## Итог и передача

Файлы: `docs/prototypes/request-create-kit-preview.html`, `request-create-kit.create.django.html`, `request-create-kit.row.django.html`; `docs/specs/request-create-kit-handoff.md`; `local/context/request-create-kit/{build.py,render.py,smoke.cjs,checks.json,browser-checks.json,desktop.png,mobile.png}`; рефлексия `tasks/history/2026-12-02-request-create-kit.md`.

Команды и результаты: существующий preview Python выполнил build.py/render.py (4 render успешны), существующий Node выполнил smoke.cjs (6 проверок, overflow false на двух ширинах, JS errors []). Полные команды и SHA в handoff/checks.json.

Не проверено: реальные POST/сессии/права/БД, транзакции и интеграция в живой Django. Общий комментарий из макета отсутствует в текущей модели формы и не был выдуман. Итог рассчитывает штатный серверный preview; отдельное HTML не изображает расчёт готовым.

Решение / ADR: новых продуктовых решений нет. Блокеров нет. Следующий шаг: пользователь смотрит превью; после его решения координатор передаёт кандидаты Стёпе. Это не автоматическое разрешение на внедрение.
