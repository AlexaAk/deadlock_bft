# REQUEST-WORKFLOW-SPEC-001 — ТЗ работы с поданной заявкой
Issue / PR: не создавались.
Статус: In progress, 01.12.2026.
Владелец: пользователь — аналитика/принятие; исполнитель dashboard_spec; reviewer координатор. Стёпа — реализация, Андрей — данные/проверки.
Основание: прямое поручение пользователя, REQUEST-WORKFLOW-DELIVERY-001, принятые WF01–07.
Цель: один согласованный экран заявки: роли/статусы/построчные решения/замечания/оценки/исполнение/закрытие/история.
Scope: docs/specs/request-workflow.md; эта task; tasks/history/2026-12-01-request-workflow-spec.md; local/context/request-workflow-spec-001/**; только новая Google-вкладка «ТЗ на работу с заявкой» после проверки дубликата. Другие вкладки/HTML/INDEX/чужие task не менять; без реализации API/SQL/бэка/веток/commit/push/новых агентов.
Вход→выход: request-workflow-draft.md, DECISIONS, request-form/service-contract → контракт макету, Google-ТЗ с readback. PNG ожидаются.
Зависимости: единственный HTML-писатель; открытые A-Wxx; независимая проверка/принятие. Точная оценка времени/SHA не фиксировались.
## Приёмка
- [ ] Все8блоков и11статусов; WF01–07 без обходов роли/перехода/готовности.
- [ ] Явные данные/связи/сервис/ошибки/контрольные случаи/непринятые исключения.
- [ ] Readback/сохранность чужих вкладок/task/рефлексия; Review до принятия, PNG отдельно.
## План/факт
AGENTS, parent task и draft прочитаны полностью. Новые прямые решения приоритетнее старого t.0. Сначала локальный контракт, затем одна новая Google-вкладка. Backend/интерфейсные тесты не выполнялись.

## Результат и передача
Статус: Review по тексту, не Done/не принято. docs/specs/request-workflow.md создан и передан координатору для макета. Все8блоков,11статусов,WF01–07,данные/связи/действия/10контрольныхслучаев и8допущенийA-W01…08 отражены. Матрицы ролей не выдают право отказа всемДИТ. Исключения/компенсация/смешанные статусы не придуманы.
Google: перед созданием get_document показал6вкладок, дубликата нет. addDocumentTab создал «ТЗ на работу с заявкой», t.ylpsyiotmxn. URL https://docs.google.com/document/d/1N5UYr6WgGCACNSApWb1s68Kiy_gvSXGeq21lyKETsMY/edit?tab=t.ylpsyiotmxn
Операции: AGENTS/parent task/draft прочитаны Get-Content полностью; rg DECISIONS поWF/U1–U8, строки46–57; service-contract сверялся по текущему контексту/началу файла. Полное первичное чтениеOffice/аудио/реального кода в этой задаче не выполнялось.
ПроверкиGoogle: get_document → addDocumentTab сrevisionguard → insertText/updateTextStyle/updateParagraphStyle только новойвкладки → readback.17438символов, отправленныйтекст совпал; все11статусов отдельнымиHeading2, Markdownpipesнет; реестрA-Wподсвечен светло-жёлтым(34textRun). Все6прежнихвкладок структурносовпали до/после после исключения временногоcontentUriкартинок. Revision записи AHj4eMRPgf0VYWZHFlC8i5MWeEO6tjL-kCWanG-CrtecEaEdeOsnb4bSgvDsNmS0vrFP0rOxVZq6qnMwNrsb2IyHLlqGnvpLEiT-nlixJd8.
Файлы: docs/specs/request-workflow.md; этаtask; tasks/history/2026-12-01-request-workflow-spec.md; local/context/request-workflow-spec-001/google-tab-text.txt иreadback.json. SHA/commit/push/Issues не создавались.
Ограничения: PNGактуальногоэкрана ещё нет, прежние не вставлялись. ВизуальныйрендерGoogle/PDF и frontend/backendтесты не проводились; контрольныеслучаи являются ожидаемой приёмкой реализации. API/SQL/техническиеимена не утверждены, A-Wоткрыты.
ОкноGoogle явно освобождено координатору. Следующий шаг: независимаясверкакоординатора, актуальныеPNGмакета и принятие; «Ресурсыотделов»непроектировались.
