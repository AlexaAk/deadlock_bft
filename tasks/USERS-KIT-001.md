# USERS-KIT-001 — пользователи в дизайн-ките
Issue / PR: нет.
Статус: Review. Дата: 02.12.2026. Не принят, не интегрирован.
Владелец: исполнитель users_kit; reviewer — координатор; принятие — пользователь; интеграция — Стёпа.
Основание: прямое поручение пользователя и SCREENS-KIT-PACK-001.
Цель: отдельное превью списка/создания/редактирования сотрудников и совместимый Django-кандидат.
Scope: только users-kit preview/template/handoff, собственный task/рефлексия и local/context/users-kit. Backend, БД, сервер, общий макет и дизайн-кит не изменять.
Вход: employees.html, EmployeeForm, employees view, db_urls, employee_save.js, usersPage() макета, docs/design-system.
Выход: preview, кандидат замены employees.html, передача с точными ограничениями.
Зависимости: существующий base и неизменённый EmployeeForm; текущий отдел actor.department_id. Чужие отделы не добавляются.
Оценка: короткий независимый проход; точный срок не измерялся.
## Приёмка
- [x] Расположение макета, стиль кита, синтетическое превью.
- [x] Сохранены URL, POST, CSRF, revision/creation_token, data-employee-save/status, ошибки и текущая связь account.
- [x] Рендер списка/create/edit/error/load_error, desktop/mobile без overflow/JS ошибок.
## План
- [x] Прочитать актуальный контракт и границы.
- [x] Подготовить кандидата и раннее превью.
- [x] Минимальные проверки и передача Review.
## Итог и передача
Файлы: docs/prototypes/users-kit-preview.html, users-kit.employees.django.html; docs/specs/users-kit-handoff.md; tasks/history/2026-12-02-users-kit.md; local/context/users-kit/**.
Базовый HEAD проверен: 6d8c45d. План выполнен без записи backend/БД/общих файлов, без новых веток и установки.
Команды: существующий previewvenv python local/context/users-kit/render.py — 7 рендеров; bundled node local/context/users-kit/check.cjs — 12 состояний desktop/mobile, 2 проверки блокировки submit, 0 JS ошибок/overflow. PNG list-1440/edit-390 просмотрены лично.
Отчёты: local/context/users-kit/render-checks.json и browser-checks.json. SHA256 и точная передача в docs/specs/users-kit-handoff.md.
Ограничения: не исполнялись HTTP403/404, POST в БД и полная регрессия. Реальная область — только свой отдел; многоподразделенческий доступ не добавлен. Реальные записи не менялись.
Следующий шаг: просмотр пользователем; интеграция Стёпой только после принятия/соответствующего поручения. Интеграция и принятие не разрешены показом превью.
