# REQUEST-FORM-LIST-UI-FORK-001
02.12.2026. In progress. Parent REQUEST-FORM-LIST-UI-FIX-001.
Прямые поручения: аудит отступа категории, отдельные ID/Название списка, синхронные фирменные цвета статусов. Один исполнитель, только UI. Без БД/рестартов/доменной логики/чужих диффов.
Вход: текущие templates/CSS/JS, git history. Выход: точечные правки и docs/reviews/request-form-list-ui-fix.md.
Приёмка: новая/feedback/ошибки/add-remove/mobile; ID без автопрефикса; стабильные цвета независимо subset. Проверки и ограничения записать по факту. Review до принятия.

Результат Review: все3 правки записаны. 28DOM условий Edge1440/390,3набора render/colour,14Django tests OK. Полный42tests имеет отдельный старый summary access error после корпоративногоroot; координатор уведомлён. Отчёт docs/reviews/request-form-list-ui-fix.md содержит файлы/команды/ограничения/первые неудачные проверки. БД/сервер/доменные правила не менялись; нужна перезагрузка template filter. Файлы освобождены.
Followup: корпоративныйsummarytestsetup исправлен на отдельногоIT_DIRECTOR с сохранённым403applicant и всемиsnapshotassertions. Один повтор42tests:41passed,1catalogsourcefail внеUIзадачи; координаторуведомлён. Освобождено.
Новые4layoutуточнениявыполнены:hero50/50,statuscardsequal+donut317,nowrapamount/budgetdeptwrap,ID56grayбезлинка/title34%.12Edgechecks1440/390passed.Команды/bounds/ограничениявreview.Файлыосвобождены.
Повторноеуточнениевысоты:источниклеваяnatural,contain:sizeправой,donutпоостаткуместа;15boundschecksdesktop/mobilepassed.Процентиспользованияcaption+gap8категорийготовы.Отчётдополнен,файлыосвобождены.
