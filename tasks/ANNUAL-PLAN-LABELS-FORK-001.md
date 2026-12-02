# ANNUAL-PLAN-LABELS-FORK-001
02.12.2026. Review. Parent ANNUAL-PLAN-LABELS-FIX-001. Issue/PR нет.
Поручение: подпись об осенних заявках, скрыть технический источник/Демо, исправить маркеры и размер подзаголовка заявок отдела.
Границы: годовые шаблоны, собственный display filter и CSS, собственные проверки/отчёт. БД/расчёт/права/другие экраны не меняются.
План: локализовать → минимальная правка → render и DOM smoke 1440/390 → Review.
Приёмка: новые подписи, нет Демо/Основания в строках, суммы и ссылки сохранены; маркеры внутри контейнера, заголовок равен summary по размеру.

Факт: annual_plan.html/rows, собственный annual_plan_ui.py и annual_plan_labels.css. Render реального view200; Edge1440/390 heading=summary16px,padding24px,inside=true,overflow=false,errors=[]. Отчёт docs/reviews/annual-plan-labels-fix.md, доказательства local/context/annual-plan-labels-fix/**. БД/расчёт/права не менялись. Файлы освобождены, сервер не перезапускался; для нового template library нужен рестарт процесса на сохранённой БД основным чатом. Принятие не получено.
