# DASHBOARD-KIT-001 — Сводка под дизайн-кит

Дата: 02.12.2026. Статус: Review, результат получен и проверен в указанном объёме; принятие пользователем ожидается.

Поручение: прямое решение пользователя пересобрать остальные экраны отдельными агентами с предварительным просмотром; parent SCREENS-KIT-PACK-001 прочитан. Владелец продуктового решения: пользователь; исполнитель: dashboard_kit, интеграция frontend/backend — Стёпа.

Цель/границы: повторить расположение согласованной Сводки с оформлением docs/design-system и минимальными обязательными изменениями текущего Django. Только своя страница/partials/превью/handoff/task/reflection/local evidence. Backend, общий макет, дизайн-кит, Google, рабочая БД и стенд не менялись, ветки/commit/push отсутствуют.

Вход: dashboard*.html и dashboard view актуального main443e2a6, base, dashboard.js, workspace-prototype.html overview, bft.css/кит. Выход: dashboard-kit-preview.html, шесть dashboard-kit.*.django.html; docs/specs/dashboard-kit-handoff.md.

Приёмка: расположение — два виджета, финансовая плашка, две нижние таблицы; сохранены данные/GET/ошибки/retry/unknown/future; реальный наследуемый Django render и мобильное отображение. Не выдавать синтетические данные за реальный итог.

План/факт: создан отдельный кандидат без внедрения. При обновлении main родителем повторно собран из443e2a6. Из-за существующей AJAX-архитектуры передаются шесть замен с сохранением исходных имён, обязательных изменений views/API нет. При визуальной проверке исправлены цвета легенды.

Реальные команды (Python из ../.preview/stepa-current/.venv/Scripts/python.exe): `python local/context/dashboard-kit/build.py`; `python local/context/dashboard-kit/render.py`; bundled node `local/context/dashboard-kit/smoke.cjs`. Успешны пять состояний fullpage и15partial-render. Edge1440/390: нет pageerror/переполнения документа; PNG просмотрены. Результаты иSHA в local/context/dashboard-kit.

Ограничения: synthetic render без рабочейБД/серверногоE2E; текущий контекст одного доступного scope, не всех подразделений; резерв/остаток/% неизвестны и показаны прочерками. Следующий шаг — просмотр и решение пользователя, затем возможная интеграция Стёпой; это не автоматическое разрешение на внедрение.
