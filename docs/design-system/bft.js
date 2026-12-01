/* BFT Design System — interactions (no dependencies, file:// friendly) */
(function () {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));
  const icon = (name) => {
    const icons = {
      check: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m5 12 4 4L19 6"/></svg>',
      alert: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 9v4"/><path d="M12 17h.01"/><path d="M10.3 3.9 2.6 17a2 2 0 0 0 1.7 3h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/></svg>',
      close: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>'
    };
    return icons[name] || "";
  };

  /* ---------- Tabs ---------- */
  function initTabs() {
    $$("[data-bft-tabs]").forEach((group) => {
      const tabs = $$("[data-bft-tab]", group);
      const panels = $$("[data-bft-panel]", group);
      if (!tabs.length) return;
      const activate = (tab) => {
        const id = tab.getAttribute("data-bft-tab");
        tabs.forEach((t) => {
          const active = t === tab;
          t.setAttribute("aria-selected", String(active));
          t.setAttribute("tabindex", active ? "0" : "-1");
          t.classList.toggle("is-active", active);
        });
        panels.forEach((p) => {
          const active = p.getAttribute("data-bft-panel") === id;
          p.hidden = !active;
          p.classList.toggle("is-active", active);
        });
      };
      tabs.forEach((tab, index) => {
        tab.setAttribute("role", "tab");
        tab.addEventListener("click", () => activate(tab));
        tab.addEventListener("keydown", (event) => {
          if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
          event.preventDefault();
          let next = index;
          if (event.key === "ArrowLeft") next = (index - 1 + tabs.length) % tabs.length;
          if (event.key === "ArrowRight") next = (index + 1) % tabs.length;
          if (event.key === "Home") next = 0;
          if (event.key === "End") next = tabs.length - 1;
          tabs[next].focus();
          activate(tabs[next]);
        });
      });
      activate(tabs.find((t) => t.getAttribute("aria-selected") === "true") || tabs[0]);
    });
  }

  /* ---------- Native dialogs ---------- */
  function initDialogs() {
    $$("[data-bft-open]").forEach((trigger) => {
      trigger.addEventListener("click", (event) => {
        event.preventDefault();
        const id = trigger.getAttribute("data-bft-open");
        const dialog = document.getElementById(id);
        if (dialog && typeof dialog.showModal === "function") {
          dialog.showModal();
        }
      });
    });
    $$("[data-bft-close]").forEach((button) => {
      button.addEventListener("click", () => {
        const dialog = button.closest("dialog");
        if (dialog) dialog.close();
      });
    });
    $$("dialog.bft-modal").forEach((dialog) => {
      dialog.addEventListener("click", (event) => {
        if (event.target === dialog) dialog.close();
      });
    });
  }

  /* ---------- Toasts ---------- */
  function getToastRegion() {
    let region = $("[data-bft-toast-region]");
    if (!region) {
      region = document.createElement("div");
      region.className = "bft-toast-region";
      region.setAttribute("data-bft-toast-region", "");
      region.setAttribute("aria-live", "polite");
      document.body.appendChild(region);
    }
    return region;
  }
  function toast(message, type = "success") {
    const region = getToastRegion();
    const node = document.createElement("div");
    node.className = "bft-toast";
    node.setAttribute("role", "status");
    node.innerHTML = `<span class="bft-toast__icon" style="${type === "danger" ? "color:var(--bft-red-dark)" : ""}">${type === "danger" ? icon("alert") : icon("check")}</span><span class="bft-grow">${message}</span><button class="bft-btn bft-btn--icon bft-btn--sm" type="button" aria-label="Закрыть уведомление">${icon("close")}</button>`;
    node.querySelector("button").addEventListener("click", () => node.remove());
    region.appendChild(node);
    window.setTimeout(() => node.remove(), 4200);
  }
  function initToasts() {
    $$("[data-bft-toast]").forEach((trigger) => {
      trigger.addEventListener("click", () => {
        const type = trigger.getAttribute("data-bft-toast-type") || "success";
        toast(trigger.getAttribute("data-bft-toast") || "Готово", type);
      });
    });
  }

  /* ---------- Sidebar ---------- */
  function initSidebar() {
    const sidebar = $("[data-bft-sidebar]");
    if (!sidebar) return;
    const toggle = $("[data-bft-sidebar-toggle]");
    const backdrop = $("[data-bft-sidebar-backdrop]");
    const setOpen = (open) => {
      sidebar.classList.toggle("is-open", open);
      if (backdrop) backdrop.classList.toggle("is-open", open);
      if (toggle) toggle.setAttribute("aria-expanded", String(open));
    };
    if (toggle) toggle.addEventListener("click", () => setOpen(!sidebar.classList.contains("is-open")));
    if (backdrop) backdrop.addEventListener("click", () => setOpen(false));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") setOpen(false);
    });
    $$("a", sidebar).forEach((link) => link.addEventListener("click", () => {
      if (window.matchMedia("(max-width: 999px)").matches) setOpen(false);
    }));
  }

  /* ---------- Filter chips ---------- */
  function initFilterChips() {
    $$("[data-bft-filter-group]").forEach((group) => {
      const chips = $$("[data-bft-filter]", group);
      chips.forEach((chip) => {
        chip.addEventListener("click", () => {
          chips.forEach((c) => {
            c.classList.remove("is-active");
            c.setAttribute("aria-pressed", "false");
          });
          chip.classList.add("is-active");
          chip.setAttribute("aria-pressed", "true");
          const event = new CustomEvent("bft:filter", {
            bubbles: true,
            detail: { group: group.getAttribute("data-bft-filter-group"), value: chip.getAttribute("data-bft-filter") }
          });
          group.dispatchEvent(event);
        });
      });
    });
  }

  /* ---------- Tables ---------- */
  function parseValue(text, type) {
    if (type === "number") return parseFloat(String(text).replace(/[^\d,.-]/g, "").replace(",", ".")) || 0;
    if (type === "date") {
      const m = String(text).trim().match(/(\d{2})\.(\d{2})\.(\d{4})/);
      return m ? new Date(+m[3], +m[2] - 1, +m[1]).getTime() : 0;
    }
    return String(text).trim().toLowerCase();
  }
  function initTables() {
    $$("[data-bft-table]").forEach((wrap) => {
      const table = $("table", wrap);
      if (!table) return;
      const tbody = $("tbody", table);
      if (!tbody) return;
      const rows = () => $$("tr", tbody).filter((r) => !r.hasAttribute("data-bft-empty-row"));
      const selectAll = $("[data-bft-select-all]", wrap);
      const rowChecks = () => $$("[data-bft-row-select]", tbody);
      const batch = $("[data-bft-batch]", wrap);
      const batchCount = $("[data-bft-batch-count]", wrap);
      const search = $("[data-bft-table-search]", wrap);
      const empty = $("[data-bft-empty]", wrap);
      const count = $("[data-bft-table-count]", wrap);
      const filterState = { status: "", division: "" };

      const updateSelection = () => {
        const checked = rowChecks().filter((c) => c.checked);
        rowChecks().forEach((c) => c.closest("tr").classList.toggle("is-selected", c.checked));
        if (selectAll) {
          const visible = rowChecks().filter((c) => c.closest("tr").hidden !== true);
          selectAll.checked = visible.length > 0 && visible.every((c) => c.checked);
          selectAll.indeterminate = checked.length > 0 && !selectAll.checked;
        }
        if (batch) batch.classList.toggle("is-visible", checked.length > 0);
        if (batchCount) batchCount.textContent = String(checked.length);
      };
      const applyFilters = () => {
        const query = (search?.value || "").trim().toLowerCase();
        let visible = 0;
        rows().forEach((row) => {
          const text = row.textContent.toLowerCase();
          const status = row.getAttribute("data-status") || "";
          const division = row.getAttribute("data-division") || "";
          const ok = (!query || text.includes(query)) &&
            (!filterState.status || status === filterState.status) &&
            (!filterState.division || division === filterState.division);
          row.hidden = !ok;
          if (ok) visible += 1;
        });
        if (empty) empty.hidden = visible !== 0;
        if (count) count.textContent = `${visible} из ${rows().length}`;
        updateSelection();
      };

      rowChecks().forEach((checkbox) => checkbox.addEventListener("change", updateSelection));
      if (selectAll) {
        selectAll.addEventListener("change", () => {
          rowChecks().forEach((checkbox) => {
            if (checkbox.closest("tr").hidden !== true) checkbox.checked = selectAll.checked;
          });
          updateSelection();
        });
      }
      $$("[data-bft-clear-selection]", wrap).forEach((button) => {
        button.addEventListener("click", () => {
          rowChecks().forEach((checkbox) => { checkbox.checked = false; });
          updateSelection();
        });
      });
      if (search) search.addEventListener("input", applyFilters);
      $$("[data-bft-table-select]", wrap).forEach((select) => {
        select.addEventListener("change", () => {
          filterState[select.getAttribute("data-bft-table-select")] = select.value;
          applyFilters();
        });
      });
      $$("[data-bft-reset]", wrap).forEach((button) => {
        button.addEventListener("click", () => {
          if (search) search.value = "";
          $$("[data-bft-table-select]", wrap).forEach((select) => { select.value = ""; });
          filterState.status = "";
          filterState.division = "";
          $$("[data-bft-filter]", wrap).forEach((chip) => {
            const active = chip.getAttribute("data-bft-filter") === "";
            chip.classList.toggle("is-active", active);
            chip.setAttribute("aria-pressed", String(active));
          });
          applyFilters();
        });
      });
      $$("[data-bft-filter]", wrap).forEach((chip) => {
        chip.addEventListener("click", () => {
          filterState.status = chip.getAttribute("data-bft-filter");
          applyFilters();
        });
      });
      $$("[data-bft-sort]", table).forEach((button) => {
        button.addEventListener("click", () => {
          const th = button.closest("th");
          const col = th.cellIndex;
          const type = button.getAttribute("data-bft-sort") || "text";
          const current = th.getAttribute("aria-sort");
          const dir = current === "ascending" ? "descending" : "ascending";
          $$("th", table).forEach((cell) => cell.removeAttribute("aria-sort"));
          th.setAttribute("aria-sort", dir);
          const sorted = rows().sort((a, b) => {
            const av = parseValue(a.cells[col]?.innerText || "", type);
            const bv = parseValue(b.cells[col]?.innerText || "", type);
            if (av < bv) return dir === "ascending" ? -1 : 1;
            if (av > bv) return dir === "ascending" ? 1 : -1;
            return 0;
          });
          sorted.forEach((row) => tbody.appendChild(row));
          applyFilters();
        });
      });
      $$("[data-bft-pagination] button", wrap).forEach((button) => {
        button.addEventListener("click", () => {
          if (button.disabled) return;
          const current = $("[aria-current='page']", wrap);
          if (current) current.removeAttribute("aria-current");
          if (button.hasAttribute("data-bft-page")) button.setAttribute("aria-current", "page");
          toast("Демонстрационная пагинация: данные не загружаются", "info");
        });
      });
      applyFilters();
    });
  }

  /* ---------- Form validation ---------- */
  function initForms() {
    $$("form[data-bft-validate]").forEach((form) => {
      form.setAttribute("novalidate", "");
      const summaryId = `${form.id || "bft-form"}-error-summary`;
      const getField = (control) => control.closest(".bft-field") || control.closest(".bft-check, .bft-radio, .bft-switch") || control.closest("label")?.parentElement;
      const messageFor = (control) => {
        if (control.validity.valueMissing) {
          if (control.type === "checkbox") return "Подтвердите согласие";
          return control.getAttribute("data-error-message") || "Заполните поле";
        }
        if (control.validity.typeMismatch && control.type === "email") return "Укажите корректный e-mail";
        return control.getAttribute("data-error-message") || "Проверьте значение";
      };
      const clearError = (control) => {
        const field = getField(control);
        if (!field) return;
        field.classList.remove("is-error");
        const error = $(".bft-field__error", field);
        if (error) error.remove();
        control.removeAttribute("aria-invalid");
        control.removeAttribute("aria-describedby");
      };
      const setError = (control, message) => {
        const field = getField(control);
        if (!field) return;
        field.classList.add("is-error");
        control.setAttribute("aria-invalid", "true");
        let error = $(".bft-field__error", field);
        if (!error) {
          error = document.createElement("span");
          error.className = "bft-field__error";
          error.id = `${control.id || "field"}-error`;
          error.innerHTML = `${icon("alert")}<span></span>`;
          const target = field.querySelector(".bft-field__hint") || field.lastElementChild;
          if (target && target !== control) target.after(error); else field.appendChild(error);
        }
        $("span:last-child", error).textContent = message;
        control.setAttribute("aria-describedby", error.id);
      };
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        $$("[required]", form).forEach(clearError);
        const invalid = $$("[required]", form).filter((control) => !control.checkValidity());
        const oldSummary = document.getElementById(summaryId);
        if (oldSummary) oldSummary.remove();
        if (invalid.length) {
          invalid.forEach((control) => setError(control, messageFor(control)));
          const summary = document.createElement("div");
          summary.className = "bft-alert bft-alert--danger";
          summary.id = summaryId;
          summary.setAttribute("role", "alert");
          summary.tabIndex = -1;
          summary.innerHTML = `<span class="bft-alert__icon">${icon("alert")}</span><div><strong>Проверьте форму</strong><ul style="margin:.5rem 0 0;padding-left:1.25rem">${invalid.map((control) => `<li><a href="#${control.id}">${messageFor(control)}</a></li>`).join("")}</ul></div>`;
          form.prepend(summary);
          summary.focus();
          return;
        }
        const successId = form.getAttribute("data-bft-success-dialog");
        if (successId) {
          const dialog = document.getElementById(successId);
          if (dialog) dialog.showModal();
        } else {
          toast("Данные сохранены (демонстрация)");
        }
      });
      $$("[required]", form).forEach((control) => {
        const evt = control.type === "checkbox" || control.tagName === "SELECT" ? "change" : "input";
        control.addEventListener(evt, () => {
          if (control.checkValidity()) clearError(control);
        });
      });
      $$("[data-bft-draft]", form).forEach((button) => {
        button.addEventListener("click", () => toast("Черновик сохранён локально (демонстрация)"));
      });
    });
  }

  /* ---------- Copy tokens ---------- */
  function initCopy() {
    $$("[data-bft-copy]").forEach((button) => {
      button.addEventListener("click", async () => {
        const text = button.getAttribute("data-bft-copy");
        try {
          if (navigator.clipboard && window.isSecureContext) {
            await navigator.clipboard.writeText(text);
          } else {
            const area = document.createElement("textarea");
            area.value = text;
            area.style.position = "fixed";
            area.style.opacity = "0";
            document.body.appendChild(area);
            area.select();
            document.execCommand("copy");
            area.remove();
          }
          toast(`Скопировано: ${text}`);
        } catch (error) {
          toast("Не удалось скопировать значение", "danger");
        }
      });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initTabs();
    initDialogs();
    initToasts();
    initSidebar();
    initFilterChips();
    initTables();
    initForms();
    initCopy();
  });

  window.BFT = { toast };
})();
