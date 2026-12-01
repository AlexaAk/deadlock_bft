# Workspace БФТ Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Собрать единый Django-workspace из `workspace-prototype.html` в стиле BFT Design System, с реальными маршрутами и демо-состоянием в сессии.

**Architecture:** Новый app `workspace` без моделей. Серверные шаблоны и POST-действия, синтетические данные в `demo.py`, состояние в `request.session`, дизайн-система из `docs/design-system`. Старые макеты не трогаем.

**Tech Stack:** Python 3.11, Django 5.2, Django Templates, SQLite-сессии, HTML/CSS/JS, BFT Design System.

**Spec:** `docs/superpowers/specs/2026-12-01-workspace-design.md`

## Global Constraints

- Никаких записей в `core`-модели; только сессия.
- Новых зависимостей нет.
- Все данные синтетические, интерфейс явно помечает демо.
- Стиль — `docs/design-system/bft.css`, без фиолетовой палитры прототипа.
- Старые маршруты `/requests/...`, `/resources/import/`, `/plans/summary/` сохраняются.
- Русский интерфейс и документы; код в стиле проекта.

## Review Focus

- Сброс/повреждение сессии не должен давать 500; состояние пересоздаётся.
- Прямой POST в обход роли не должен менять снимок.
- Пустая цена, ноль и «неизвестно» должны различаться в форме и каталоге.
- Импорт CSV с неверными кодами/заголовками не должен частично применяться.
- Фильтры и год должны сохраняться в URL после перезагрузки.

---

### Task 1: Каркас app, маршруты и оболочка

**Files:**
- Create: `backend/workspace/__init__.py`, `apps.py`, `urls.py`, `views.py`, `templates/workspace/base.html`
- Modify: `backend/config/settings.py`, `backend/config/urls.py`, `backend/templates/home.html`, `backend/config/test_request_list.py`
- Test: `backend/workspace/tests.py`

**Interfaces:**
- Produces: `app_name = "workspace"`, имена маршрутов `workspace:dashboard`, `workspace:request-list`, `workspace:request-create`, `workspace:request-detail`, `workspace:resources`, `workspace:resources-snapshot`, `workspace:costs`, `workspace:annual-summary`.
- Produces: `base.html` blocks `title`, `page_title`, `page_description`, `page_actions`, `content`.

- [ ] **Step 1: Write failing route tests**

```python
class WorkspaceRouteTests(TestCase):
    def test_workspace_routes_render(self):
        for name in ["dashboard", "request-list", "request-create", "resources", "resources-snapshot", "costs", "annual-summary"]:
            response = self.client.get(reverse(f"workspace:{name}"))
            self.assertEqual(response.status_code, 200)

    def test_home_links_to_workspace(self):
        self.assertContains(self.client.get("/"), "/workspace/")
```

- [ ] **Step 2: Run and verify failure**

Run: `DJANGO_SECRET_KEY=test uv run --locked python backend/manage.py test workspace`
Expected: import/reverse failure — app/routes absent.

- [ ] **Step 3: Create app, settings, routes and base template**

`workspace` в `INSTALLED_APPS`; `STATICFILES_DIRS = [BASE_DIR.parent / "docs" / "design-system"]`; `path("workspace/", include("workspace.urls"))`; base template с BFT topbar/sidebar, role-формой, messages и блоками.

- [ ] **Step 4: Run route tests, then `manage.py check` and `ruff`**

Run: `DJANGO_SECRET_KEY=test uv run --locked python backend/manage.py test workspace && uvx ruff check backend`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/workspace backend/config/settings.py backend/config/urls.py backend/templates/home.html backend/config/test_request_list.py
git commit -m "feat: add workspace scaffold and routes"
```

### Task 2: Демо-состояние и шаблонные фильтры

**Files:**
- Create: `backend/workspace/demo.py`, `backend/workspace/templatetags/__init__.py`, `workspace_ui.py`
- Test: `backend/workspace/tests.py`

**Interfaces:**
- Produces: `get_state(request) -> dict`, `save_state(request, state)`, `reset_state(request)`, `allowed_actions(role, request) -> list[dict]`, `coverage(state, request) -> dict | None`, `next_request_id(state) -> int`, `money(value)`/`status_tone`/`object_groups()`.

- [ ] **Step 1: Write failing state tests**

```python
def test_state_is_seeded_and_persisted(self):
    state = demo.get_state(self.request)
    self.assertEqual(len(state["requests"]), 4)
    state["free"][0] = 1
    demo.save_state(self.request, state)
    self.assertEqual(demo.get_state(self.request)["free"][0], 1)

def test_corrupt_state_is_reset(self):
    session = self.client.session
    session["workspace_demo_v1"] = {"broken": True}
    session.save()
    self.assertEqual(len(demo.get_state(self.request)), 4)
```

- [ ] **Step 2: Run and verify failure**

Run: `... manage.py test workspace.WorkspaceDemoTests`
Expected: `demo` missing.

- [ ] **Step 3: Implement seed, state validation, calculations and filters**

Seed 4 заявки, 12 распределений, пул, варианты цен; `SCHEMA_VERSION`; фильтры `money`, `status_tone`, `object_categories`.

- [ ] **Step 4: Run tests**

Run: `... manage.py test workspace.WorkspaceDemoTests`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add backend/workspace/demo.py backend/workspace/templatetags backend/workspace/tests.py
git commit -m "feat: add workspace demo state"
```

### Task 3: Сводка

**Files:**
- Create: `backend/workspace/templates/workspace/dashboard.html`
- Modify: `backend/workspace/views.py`, `backend/workspace/urls.py`
- Test: `backend/workspace/tests.py`

**Interfaces:**
- Consumes: `get_state`, `money`, `status_tone`.
- Produces: `dashboard(request)` context `year`, `mode`, `year_data`, `counts`, `statuses`, `budget`, `resources`, `mode_links`.

- [ ] **Step 1: Write failing dashboard tests**

```python
def test_dashboard_shows_year_and_totals(self):
    response = self.client.get(reverse("workspace:dashboard"), {"year": "2026"})
    self.assertContains(response, "Сводка")
    self.assertContains(response, "2026")

def test_dashboard_empty_mode(self):
    response = self.client.get(reverse("workspace:dashboard"), {"mode": "empty"})
    self.assertContains(response, "За год заявок нет")
```

- [ ] **Step 2: Run and verify failure**
- [ ] **Step 3: Implement view and template with year selector, status gradient, budget cards, tables.**
- [ ] **Step 4: Run tests.**
- [ ] **Step 5: Commit** `feat: add workspace dashboard`.

### Task 4: Список заявок

**Files:**
- Create: `backend/workspace/templates/workspace/requests/list.html`
- Modify: `views.py`, `urls.py`
- Test: `tests.py`

**Interfaces:**
- Produces: `request_list(request)` context `requests`, `statuses`, `selected_status`, `categories_for`.

- [ ] **Step 1: Write failing tests** — list contains `БФТ-1042`, filter `?status=На доработке` hides others, empty state.
- [ ] **Step 2: Run failure.**
- [ ] **Step 3: Implement GET filter, table, badges, empty state, link to create/detail.**
- [ ] **Step 4: Run tests.**
- [ ] **Step 5: Commit** `feat: add workspace request list`.

### Task 5: Карточка, роль и действия

**Files:**
- Create: `templates/workspace/requests/detail.html`
- Modify: `views.py`, `urls.py`
- Test: `tests.py`

**Interfaces:**
- Produces: `request_detail(request, pk)`, `request_comment(request, pk)`, `request_action(request, pk)`, `set_role(request)`; POST/redirect/GET.

- [ ] **Step 1: Write failing tests** — 404 unknown; comment persists; role switch; IT-director approves; invalid action ignored; reason required for return.
- [ ] **Step 2: Run failure.**
- [ ] **Step 3: Implement detail context, actions matrix, forms, messages, role POST.**
- [ ] **Step 4: Run tests.**
- [ ] **Step 5: Commit** `feat: add workspace request detail and actions`.

### Task 6: Создание заявки

**Files:**
- Create: `templates/workspace/requests/create.html`, `forms.py`
- Modify: `views.py`, `urls.py`
- Test: `tests.py`

**Interfaces:**
- Produces: `NewRequestForm`, `parse_request_rows(post) -> list[dict]`, `request_create(request)`.

- [ ] **Step 1: Write failing tests** — GET has 21 objects; valid POST creates demo request and redirects; invalid qty/empty rows show errors; `core.Request.objects.count() == 0`.
- [ ] **Step 2: Run failure.**
- [ ] **Step 3: Implement form, dynamic rows template, validation and session append.**
- [ ] **Step 4: Run tests.**
- [ ] **Step 5: Commit** `feat: add workspace request form`.

### Task 7: Ресурсы, снимок и CSV

**Files:**
- Create: `templates/workspace/resources/index.html`, `resources/snapshot.html`
- Modify: `views.py`, `urls.py`, `forms.py`
- Test: `tests.py`

**Interfaces:**
- Produces: `resources(request)`, `resources_snapshot(request)`, `snapshot_allocation(request, index)`, `snapshot_pool(request)`, `snapshot_import(request)`, `snapshot_sample(request)`.

- [ ] **Step 1: Write failing tests** — department filter; non-DIT edit forbidden; DIT edit persists; pool persists; valid CSV applies; bad header/code leaves state unchanged; sample CSV content type.
- [ ] **Step 2: Run failure.**
- [ ] **Step 3: Implement views/templates and CSV parser.**
- [ ] **Step 4: Run tests.**
- [ ] **Step 5: Commit** `feat: add workspace resources and snapshot`.

### Task 8: Стоимость ресурсов

**Files:**
- Create: `templates/workspace/costs/index.html`
- Modify: `views.py`, `urls.py`, `forms.py`
- Test: `tests.py`

**Interfaces:**
- Produces: `costs(request)`, `cost_variant_save(request)`, `cost_variant_delete(request, index)`.

- [ ] **Step 1: Write failing tests** — category filter; add variant; empty price accepted as unknown; invalid price rejected; delete persists.
- [ ] **Step 2: Run failure.**
- [ ] **Step 3: Implement catalog, variant forms and actions.**
- [ ] **Step 4: Run tests.**
- [ ] **Step 5: Commit** `feat: add workspace cost catalog`.

### Task 9: Годовой свод и экспорт

**Files:**
- Create: `templates/workspace/plans/summary.html`
- Modify: `views.py`, `urls.py`
- Test: `tests.py`

**Interfaces:**
- Produces: `annual_summary(request)`, `annual_summary_csv(request)`.

- [ ] **Step 1: Write failing tests** — summary contains 1040 and unknown cost note; CSV has header and quoted values.
- [ ] **Step 2: Run failure.**
- [ ] **Step 3: Implement summary and CSV response.**
- [ ] **Step 4: Run tests.**
- [ ] **Step 5: Commit** `feat: add workspace annual summary`.

### Task 10: Стили, адаптив и проверка

**Files:**
- Create: `backend/workspace/static/workspace/workspace.css`, `workspace.js`
- Modify: all workspace templates, `docs/README.md`, `backend/README.md`, `tasks/WORKSPACE-001.md`
- Test: `tests.py` plus browser smoke.

- [ ] **Step 1: Add BFT-based page styles and minimal JS** — role/year auto-submit, dynamic form rows, totals, snapshot dialogs, cost toggles.
- [ ] **Step 2: Run full checks**

```bash
DJANGO_SECRET_KEY=test uv run --locked python backend/manage.py check
DJANGO_SECRET_KEY=test uv run --locked python backend/manage.py test backend
uvx ruff check backend
```

- [ ] **Step 3: Browser smoke at 1440 and 390** — all routes, filter, detail, create, snapshot, costs, annual; no console errors, no horizontal overflow.
- [ ] **Step 4: Update task and docs, commit** `docs: record workspace verification`.
