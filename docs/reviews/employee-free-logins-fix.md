# Свободные логины сотрудников — исправление

02.12.2026. EMPLOYEE-FREE-LOGINS-FIX-001 / EMPLOYEE-FREE-LOGINS-FORK-001. Review, не принято. HEAD efe14fd плюс согласованные локальные изменения команды.

## Причина и реальные данные
В EmployeeForm queryset уже исключал аккаунты других сотрудников, неактивные и чужие отделы, но ветка `OR pk=current_account` возвращала текущий занятый аккаунт в список «свободных». Это объясняет workspace-demo-admin на скриншоте.
Read-only SQLite `local/bft-demo-1_33gtpq/demo.sqlite3`, проверка `local/context/employee-free-logins-fix/audit.py`, результат audit.json: admin связан с Employee12, it-applicant с Employee4, it-contact с Employee5. Они не предлагаются. approver/executor/reviewer/it-available активны и НЕ имеют Employee — они действительно свободные, поэтому остаются в списке. Роль аккаунта не означает персональную привязку.

## Изменение
`backend/workspace/db_forms.py`, только EmployeeForm: queryset строго department_id + is_active + employee__isnull. Текущий занятый логин исключён; уже существующий `clean_account` сохраняет его при выборе «Не изменять связь». Подсказка объясняет критерий доступности. Серверное ограничение подразделения и OneToOne сохранены. Пароли/аккаунты/данные/права/сервис не менялись.

## Проверка
Существующий `.preview/stepa-current/.venv/Scripts/python.exe`, cwd backend, DJANGO_SECRET_KEY локальный для тестов:
`manage.py test workspace.test_employee_free_logins workspace.test_workflow.ProvisionWorkflowTests.test_employee_edit_preserves_link_and_rejects_stale_form workspace.test_workflow.ProvisionWorkflowTests.test_employee_creation_rejects_numeric_names_and_offers_only_free_logins --noinput`.
Exit0, 7 tests OK, отдельная тестовая БД уничтожена. Проверены free/create/edit, текущий не в выборе, keep (включая неактивный текущий), прямой POST занятого/неактивного/чужого аккаунта, уникальность при занятии аккаунта между validation и save. Последнее — детерминированная имитация гонки, не параллельный нагрузочный тест. Существующая view ловит IntegrityError и возвращает409.
Live SQLite читалась через URI mode=ro; мутаций нет. Живой HTTP/визуальный walkthrough не проводился, сервер не перезапускался. Для применения к процессу без autoreload нужен перезапуск координатором на сохранённой БД. Список существующих свободных аккаунтов на других отделах зависит от реальных данных и остаётся ограниченным разрешённым отделом.

Файлы освобождены: db_forms.py (только EmployeeForm), новый test_employee_free_logins.py, собственные task/report/reflection. Миграций нет.
