(function () {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  function autoSubmit(selector) {
    const element = $(selector);
    if (!element) return;
    element.addEventListener("change", () => {
      const form = element.closest("form");
      if (form) form.submit();
    });
  }

  $$(".bft-table-scroll").forEach((region) => {
    if (!region.hasAttribute("tabindex")) region.setAttribute("tabindex", "0");
  });

  autoSubmit("[data-workspace-role]");
  autoSubmit("[data-workspace-year]");
  autoSubmit("[data-workspace-dept]");
  autoSubmit("[data-workspace-category]");

  /* Native dialogs used by the snapshot page. */
  $$("[data-workspace-dialog]").forEach((trigger) => {
    trigger.addEventListener("click", () => {
      const dialog = document.getElementById(trigger.dataset.workspaceDialog);
      if (!dialog) return;
      if (typeof dialog.showModal === "function") {
        dialog.showModal();
      } else {
        dialog.setAttribute("open", "");
      }
    });
  });
  $$("[data-workspace-close]").forEach((button) => {
    button.addEventListener("click", () => {
      const dialog = button.closest("dialog");
      if (!dialog) return;
      if (typeof dialog.close === "function") {
        dialog.close();
      } else {
        dialog.removeAttribute("open");
      }
    });
  });

  /* New request form: totals, rows and the annual basis field. */
  const form = $("[data-workspace-form]");
  if (!form) return;

  const rowsRoot = $("[data-workspace-rows]", form);
  const addRow = $("[data-add-row]", form);
  const totalNode = $("[data-summary-total]", form);
  const countNode = $("[data-summary-count]", form);
  const unknownNode = $("[data-summary-unknown]", form);
  const money = new Intl.NumberFormat("ru-RU", {
    style: "currency",
    currency: "RUB",
    maximumFractionDigits: 2,
  });

  function rowElements() {
    return $$("[data-workspace-row]", rowsRoot);
  }

  function reindex(row, nextIndex) {
    row.dataset.rowIndex = String(nextIndex);
    $$("[name]", row).forEach((element) => {
      element.name = element.name.replace(/_\d+$/, `_${nextIndex}`);
    });
    $$("[id]", row).forEach((element) => {
      element.id = element.id.replace(/_\d+$/, `_${nextIndex}`);
    });
    $$("[for]", row).forEach((element) => {
      element.htmlFor = element.htmlFor.replace(/_\d+$/, `_${nextIndex}`);
    });
  }

  function renumber() {
    rowElements().forEach((row, index) => {
      const number = $("[data-row-number]", row);
      if (number) number.textContent = String(index + 1);
    });
  }

  function setAnnual() {
    const selected = $('input[name="request_type"]:checked', form);
    form.dataset.annual = String(selected && selected.value === "annual");
  }

  function rowState(row) {
    const object = $("[data-row-object]", row);
    const qty = $("[data-row-qty]", row);
    const price = $("[data-row-price]", row);
    const pending = $("[data-row-pending]", row);
    const objectIndex = object ? Number(object.value) : 0;
    const quantity = qty ? Number(qty.value) : 0;
    const rawPrice = price ? price.value.trim().replace(",", ".") : "";
    const isPending = pending ? pending.checked : false;
    const priceValue = rawPrice === "" ? null : Number(rawPrice);
    return {
      objectIndex,
      quantity,
      priceValue,
      isPending,
      unknown: isPending || priceValue === null || Number.isNaN(priceValue),
    };
  }

  function updateRow(row) {
    const state = rowState(row);
    const price = $("[data-row-price]", row);
    const pending = $("[data-row-pending]", row);
    if (price && pending) price.disabled = pending.checked;
    const output = $("[data-row-total]", row);
    if (!output) return;
    if (state.unknown) {
      output.textContent = "Стоимость позиции определит специалист.";
    } else {
      const cost = state.objectIndex === 18 || state.objectIndex === 19
        ? state.priceValue
        : state.priceValue * state.quantity;
      output.textContent = `Предварительная стоимость позиции: ${money.format(cost || 0)}.`;
    }
  }

  function updateSummary() {
    let total = 0;
    let unknown = 0;
    const rows = rowElements();
    rows.forEach((row) => {
      const state = rowState(row);
      if (state.unknown) {
        unknown += 1;
      } else {
        total += state.objectIndex === 18 || state.objectIndex === 19
          ? state.priceValue
          : state.priceValue * state.quantity;
      }
      updateRow(row);
    });
    if (countNode) countNode.textContent = String(rows.length);
    if (unknownNode) unknownNode.textContent = String(unknown);
    if (totalNode) {
      totalNode.textContent = unknown ? "Не определена" : money.format(total);
    }
    renumber();
  }

  form.addEventListener("input", updateSummary);
  form.addEventListener("change", (event) => {
    if (event.target.matches('input[name="request_type"]')) setAnnual();
    updateSummary();
  });

  if (addRow && rowsRoot) {
    addRow.addEventListener("click", () => {
      const rows = rowElements();
      if (!rows.length) return;
      if (rows.length >= 50) return;
      const nextIndex = Math.max.apply(
        null,
        rows.map((row) => Number(row.dataset.rowIndex) || 0)
      ) + 1;
      const clone = rows[rows.length - 1].cloneNode(true);
      reindex(clone, nextIndex);
      $$("input, select, textarea", clone).forEach((element) => {
        if (element.type === "checkbox") {
          element.checked = false;
        } else if (element.tagName === "SELECT") {
          element.selectedIndex = 0;
        } else if (element.type === "number") {
          element.value = element.name.startsWith("qty_") ? "1" : "1000";
        } else {
          element.value = "";
        }
      });
      rowsRoot.appendChild(clone);
      const firstField = $("[data-row-number]", clone);
      if (firstField) firstField.scrollIntoView({ block: "nearest" });
      updateSummary();
    });
  }

  rowsRoot.addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove-row]");
    if (!button) return;
    const rows = rowElements();
    if (rows.length <= 1) return;
    const row = button.closest("[data-workspace-row]");
    if (row) row.remove();
    updateSummary();
  });

  setAnnual();
  updateSummary();
})();
