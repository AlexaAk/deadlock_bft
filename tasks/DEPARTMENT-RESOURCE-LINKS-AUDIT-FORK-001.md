# DEPARTMENT-RESOURCE-LINKS-AUDIT-FORK-001
02.12.2026. Review. Parent DEPARTMENT-RESOURCE-LINKS-AUDIT-001. Владелец исполнения department_resource_links_audit; reviewer основной чат, принимает пользователь.
Прямое поручение: разобраться с ложными нулевыми привязками и исправить read-model, не нарушив исходный учёт. Scope: core/queries.py department_resources и собственные тест/отчёт/фиксация; БД только чтение.
Вход→выход: main efe14fd+параллельные diff и текущаяSQLite → readfix, test_department_resource_links.py, docs/reviews/department-resource-links-audit.md. Новых моделей/миграций/прав/seed нет.
Приёмка: подтверждены baseline0 и механизмы попадания в UI; только positiveallocation/positivelimit; каталог не урезан, данные не удалены;15tests прошли. Реальные команды/ограничения в отчёте. БД203/182/21,169нулей безpositiveannual2026.
План/факт: аудит→минимальнаяправка→тесты→передача, выполнено. Изменены queries.py (два узких участка), добавлены собственные тест/отчёт/evidence. Сервер не перезапускался, commit/push нет. Следующий шаг: основной чат проверяет diff/стенд; принятие не получено. Время не измерялось.
