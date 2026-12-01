# DEPARTMENT-RESOURCES-KIT-001 — Ресурсы отделов
Дата: 02.12.2026. Статус: Review. Issue/PR нет.
Владелец: отдельный агент /root/department_resources_kit; reviewer — координатор; принятие — пользователь; интеграция — Стёпа.
Основание: прямое поручение пользователя на отдельные кандидаты всех экранов, SCREENS-KIT-PACK-001.
Цель: расположение исходного макета и оформление design-system при сохранении текущего Django-контракта.
Scope: только отдельные preview/template/handoff, собственный task/рефлексия и local/context/department-resources-kit. Backend, общий макет, kit, Google, БД и сервер не изменять. Без веток и интеграции.
Вход: AGENTS, PROJECT-CONTEXT, TEAM, PROMPT-REVIEW, parent task; department-resources-fast.html, ресурсы общего макета, design-system; db resources.html, db_views.resources, core.queries.department_resources.
Выход: самостоятельно открываемый preview и совместимый отдельный шаблон resources.html, инструкция подключения.
Зависимости: текущий main и текущий base.html; данные ограничены существующим resource_rows/virtual_machines/year. Корпоративный обзор и сохранение ручного среза не моделируются текущим view.
Оценка: короткий проход без широкого аудита; точная длительность не обещается.
## Приёмка
- [x] Синтетический Django-render normal/unknown/empty, сохранён GET year и существующие права через base.
- [x] Не смешаны год согласования/текущий факт/свободный пул; unknown не ноль.
- [x] Edge 1440/390, overflow/pageerror, просмотр PNG.
- [x] Preview передан до интеграции; статус Review.
## План
Кандидат → synthetic render → раннее preview → минимальный visual smoke → handoff/рефлексия.
## Передача
В работе. Следующий шаг сам по себе не разрешает интеграцию.

## Результат 02.12.2026
Статус: Review, не принят и не интегрирован.
План/факт: кандидат, превью, minimal render/visual smoke и передача выполнены. Backend/стенд/БД/общие файлы не менялись.
Файлы: docs/prototypes/department-resources-kit-preview.html; department-resources-kit.resources.django.html; docs/specs/department-resources-kit-handoff.md; tasks/history/2026-12-02-department-resources-kit.md; собственные render.py/smoke.cjs и evidence в local/context/department-resources-kit.
Команды: существующий .preview/stepa-current/.venv/Scripts/python.exe local/context/department-resources-kit/render.py → normal/unknown/empty rendered; bundled node.exe local/context/department-resources-kit/smoke.cjs →1440/390 overflow=false, errors=[], фильтр корректен, state disabled. PNG1440/390 просмотрены лично.
Приёмка исполнителя: все четыре пункта выше выполнены в пределах кандидата. Пользовательское принятие отсутствует.
SHA256 кандидата: 1c9d0fe35401859acb22772817738eba9bc740e503cb075de98dcd03a67fa63e. SHA исходного ресурсов: ee9cf0bcb1cbf196a3c0fa887a34e1c8658af920b4778cbb7b871e04ad6cd559. HEAD не измерялся; переданный координатором 6d8c45d не выдаётся за измерение.
Ограничения: нет нового endpoint сохранения, корпоративного overview, денег/ожидаемых изменений. View ограничивает данные правами; их не расширяли. Реальные HTTP/БД/авторизация не тестировались. Первое большое чтение было обрезано; инструкции и реальные функции перечитаны малыми частями.
Следующий шаг: координатор показывает preview; после принятия Стёпа сверяет с актуальным resources.html и интегрирует. Этот пункт сам по себе не разрешает работу.

