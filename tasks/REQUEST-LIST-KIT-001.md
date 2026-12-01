# REQUEST-LIST-KIT-001 — отдельный список под дизайн-кит
Статус In progress,02.12.2026. ParentSCREENS-KIT-PACK-001. Прямое поручение:отдельным агентом список заявок максимально близко расположению макета,стилькита,совместимыйDjango-кандидат;сначалапоказпользователю.
Владелец:агентrequest_list_kit;пользовательпринимает;Стёпаинтегрирует. Issue/PRнет.
Зонызаписи:свойrequest-list-kit-preview.html,request-list-kit.*.django.html,handoff,этотtask,своярефлексия/localcontext. Backend/кит/общиймакет/БД/8002/чужиефайлынепишутся,ветки/commit/push/установкинет.
Версия443e2a6,actualtitleужевмодели/шаблоне,непереноситьстароезамечаниепроhardcodedtitle. ПрочитаныAGENTS/контекст/parent/list/base/JS/актуальныйlist()макета. План:сохранениеконтрактов→компоновка→syntheticрендер→desktop/mobile→передача.
Приёмка:5колонок/серверныйstatusGET/доступ/ошибки/счётчик/ссылки/JSdata-hooksсохранены;previewнетреальныхPOST;рендерсостояний;overflow/pageerror/PNGеслидоступно. СтатусReviewдо принятия.

## Результат и передача
Статус **Review**, 02.12.2026; принятия/интеграции нет. План выполнен: отдельный кандидат и preview, 7 состояний Django, Edge1440/390, PNG лично просмотрены. Записаны docs/prototypes/request-list-kit-preview.html, request-list-kit.list.django.html, docs/specs/request-list-kit-handoff.md, local/context/request-list-kit/{build.py,render.py,smoke.cjs,checks.json,browser-checks.json,7stateHTML,2PNG}, собственная рефлексия.
Команды: previewvenv python build.py/render.py; bundled Node smoke.cjs. Результат: 3 уникальные строки/5 колонок, localfilter→1строка, fonts loaded,0pageerror,0documentoverflow на обоих размерах. После PNG исправлено перекрытие кнопок workspace.css и повторён узкий smoke.
Исходный SHA256 list.html f24e154f373b17574d68c664d27048c48126b658a59b0868743bec9e503be9f6; кандидат61cf15689c3d620675adead0571638b99473c8269ea23622023ed6a068b7aa62. Реальные backend/БД/сервер не менялись. Проверка только шаблона, серверный end-to-end не выполнен. Счётчик в панели результатов: совместимость data-hooks без изменения JS. Следующий шаг — показ пользователю и его решение; интеграция отдельно.
