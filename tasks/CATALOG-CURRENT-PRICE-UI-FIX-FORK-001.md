# CATALOG-CURRENT-PRICE-UI-FIX-FORK-001
02.12.2026. Review. Parent CATALOG-CURRENT-PRICE-UI-FIX-001 прочитан. Поручение пользователя: аудит актуальной цены/истории, действия справа, редактирование стоимости. Дополнения координатора: меню, категория VIPNET и подсказки единиц, current-year as-of.
Границы: узкие catalog services/templates/forms/views/CSS/тесты; никаких живых мутаций, веток/commit/push/рестартов. Результат и конкретные проверки: docs/reviews/catalog-current-price-ui-fix.md.40 tests passed, Edge2widths passed. Файлы освобождены. Принятие не получено; следующий шаг координатор проверяет и перезапускает сохранённую БД.

Финальная регрессия02.12.2026: guard после прошлого прогона покрыт новым overlap→unknown тестом. Свежие41tests resource_editing+test_db passed, SHA256 снимка regression-hashes.json. Чужое форматирование сохранено. Никаких живых мутаций/рестартов, новыйUI не писался. Review/освобождено.
