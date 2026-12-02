const form = document.querySelector("[data-db-request]");
if (form) {
  const kind = form.elements["kind"];
  const year = form.querySelector("[data-current-year]");
  const catalog = JSON.parse(document.getElementById("workspace-position-catalog").textContent);
  const resources = new Map(catalog.resources.map(resource => [String(resource.id), resource]));
  const machines = new Map(catalog.machines.map(machine => [String(machine.id), machine]));
  const format = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 4 });
  const addButton = form.querySelector("[data-db-add-row]");
  const container = form.querySelector("[data-db-rows]");
  const template = form.querySelector("[data-db-empty-row]");
  const total = form.elements["rows-TOTAL_FORMS"];
  const initial = Number(form.elements["rows-INITIAL_FORMS"].value);
  const maximum = Number(form.elements["rows-MAX_NUM_FORMS"].value);
  const totals = form.querySelector("[data-request-totals]");
  const formUrl = form.getAttribute("action");
  const checked = form.querySelector("#request-checked");
  const exclusion = form.querySelector("[data-exclusion-reason]");
  const dialog = document.querySelector("[data-recipient-dialog]");
  const recipientForm = dialog?.querySelector("form");
  let recipientSelect;
  let totalsTimer;
  let totalsRequest;

  function scheduleTotals() {
    clearTimeout(totalsTimer);
    totalsRequest?.abort();
    totals.setAttribute("aria-busy", "true");
    totalsTimer = setTimeout(async () => {
      const request = new AbortController();
      totalsRequest = request;
      const data = new FormData(form);
      for (const name of ["title", "contact", "desired_date", "reason", "exclusion_reason"]) {
        data.delete(name);
      }
      data.set("action", "totals");
      try {
        const response = await fetch(formUrl, { method: "POST", body: data, signal: request.signal });
        if (!response.ok || response.redirected) throw new Error();
        const result = new DOMParser().parseFromString(await response.text(), "text/html")
          .querySelector("[data-request-preview]");
        if (!result) throw new Error();
        if (!request.signal.aborted) totals.replaceChildren(result);
      } catch {
        if (!request.signal.aborted) totals.textContent = "Итог не обновился. Проверьте заявку перед отправкой.";
      } finally {
        if (!request.signal.aborted) totals.removeAttribute("aria-busy");
      }
    }, 250);
  }

  function updateYear() {
    year.value = kind.value === "annual" ? year.dataset.annualYear : year.dataset.currentYear;
  }

  function setOptions(select, placeholder, options, value) {
    select.replaceChildren(new Option(placeholder, ""));
    for (const [id, label] of options) select.add(new Option(label, id));
    select.value = String(value ?? "");
    if (select.selectedIndex === -1) select.selectedIndex = 0;
  }

  function setGroup(group, visible) {
    group.hidden = !visible && !group.querySelector(".errorlist");
    for (const field of group.querySelectorAll("input, select, textarea")) {
      field.disabled = !visible;
    }
  }

  function renumber() {
    const active = [...container.children].filter(row => !row.hidden);
    for (const [index, row] of active.entries()) {
      const label = `Позиция ${index + 1}`;
      row.querySelector("legend").textContent = label;
      const remove = row.querySelector("[data-position-remove]");
      if (remove) remove.ariaLabel = `Убрать позицию ${index + 1}`;
    }
    addButton.disabled = Number(total.value) >= maximum && active.length >= maximum;
    if (exclusion) {
      const deleted = container.querySelector('[data-source-item] input[name$="-DELETE"]:checked');
      exclusion.hidden = !deleted && !exclusion.querySelector(".errorlist");
      exclusion.querySelector("input").disabled = exclusion.hidden;
    }
  }

  function updateIndex(row, from, to) {
    const attrs = ["name", "id", "for", "aria-describedby", "aria-labelledby"];
    for (const control of row.querySelectorAll(attrs.map(attr => `[${attr}]`).join(","))) {
      for (const attr of attrs) {
        const value = control.getAttribute(attr);
        if (value) control.setAttribute(attr, value.replaceAll(`rows-${from}-`, `rows-${to}-`));
      }
    }
    row.dataset.index = to;
  }

  function bindPosition(row) {
    if (row.hasAttribute("data-position-locked")) return;
    const field = name => row.querySelector(`[name$="-${name}"]`);
    const group = name => row.querySelector(`[data-position-${name}]`);
    const category = field("category");
    const object = field("object");
    const resource = field("resource");
    const quantity = field("quantity");
    const quarter = field("quarter");
    const basis = field("basis");
    const machine = field("virtual_machine");
    const recipients = field("recipients");
    const remove = group("remove");
    const deleted = field("DELETE");
    const start = resources.get(resource.value);
    let categoryId = category.value || String(start?.category ?? "");
    let objectId = object.value || String(start?.parent ?? start?.id ?? "");
    let resourceId = start ? String(start.id) : "";
    let previousHistory;
    let previousKind = kind.value;

    function clearDetails() {
      for (const name of ["quantity", "basis", "alternative", "quarter", "vm_name",
        "vcpu", "ram", "hdd", "llm_users", "llm_tokens", "scenario"]) {
        field(name).value = "";
      }
      machine.value = "";
      recipients.selectedIndex = -1;
    }

    function updateRecipients() {
      const selected = [...recipients.selectedOptions];
      row.querySelector("[data-recipient-count]").textContent = `Выбрано: ${selected.length}`;
      const chips = row.querySelector("[data-recipient-chips]");
      const options = row.querySelector("[data-recipient-options]");
      chips.replaceChildren();
      options.replaceChildren();
      function button(option, chip) {
        const node = document.createElement("button");
        node.type = "button";
        node.className = "bft-btn bft-btn--secondary bft-btn--sm";
        node.textContent = chip ? `${option.text} ×` : option.text;
        if (chip) node.ariaLabel = `Убрать получателя: ${option.text}`;
        else node.setAttribute("aria-pressed", String(option.selected));
        node.addEventListener("click", () => {
          option.selected = !option.selected;
          recipients.dispatchEvent(new Event("change", { bubbles: true }));
          options.children[[...recipients.options].indexOf(option)]?.focus();
        });
        return node;
      }
      for (const option of recipients.options) options.append(button(option, false));
      for (const option of selected) chips.append(button(option, true));
    }

    function updateVm() {
      const current = machines.get(machine.value);
      const isNew = machine.value === "new";
      const release = kind.value === "release";
      setGroup(group("vm-name"), isNew);
      group("vm-existing").hidden = !current;
      group("vm-existing").querySelector("input").value = current?.name ?? "";
      group("vm-current").hidden = !current;
      setGroup(group("vm-deltas"), Boolean(current || isNew));
      const resulting = [];
      for (const [key, role, label] of [
        ["vcpu", "vm_cpu", "vCPU"], ["ram", "vm_ram", "RAM, ГБ"], ["hdd", "vm_hdd", "HDD, ГБ"],
      ]) {
        const block = row.querySelector(`[data-delta="${key}"]`);
        const input = block.querySelector("input");
        block.querySelector("label").textContent = `${release ? "Освободить на" : "Увеличить на"} · ${label}`;
        const quantity = Number(current?.[key] ?? 0);
        row.querySelector(`[data-current="${key}"]`).value = format.format(quantity);
        const change = Number(input.value.trim().replace(",", "."));
        const after = quantity - change;
        resulting.push(after);
        const pool = catalog.pools[role];
        block.querySelector("p").textContent = release
          ? `После освобождения: ${Number.isFinite(after) ? format.format(after) : "—"}`
          : `Свободный пул: ${pool == null ? "нет данных" : format.format(Number(pool))}`;
      }
      const help = group("vm-help");
      if (!current && !isNew) help.textContent = "Выберите ВМ, чтобы указать изменение.";
      else if (release && resulting.every(Number.isFinite)
        && !resulting.every(value => value > 0) && !resulting.every(value => value === 0)) {
        help.textContent = "Итоговые параметры должны быть все положительными либо все равны нулю.";
      } else if (release) help.textContent = "При полном освобождении все три параметра равны нулю.";
      else help.textContent = "";
    }

    function updateRate() {
      const selected = resources.get(resource.value);
      const target = resources.get(object.value);
      const alternative = target?.variants && resource.value === object.value;
      const prior = catalog.manualPrices?.[`${row.dataset.sourceItem}:${resource.value}`];
      const requestKind = kind.value === "provide" ? "operational" : kind.value;
      const quantityBasis = basis.value || (["total", "additional"].includes(selected?.basis)
        ? selected.basis : requestKind === "annual" ? "total" : "additional");
      const manual = prior?.kind === requestKind && prior.basis === quantityBasis
        && prior.alternative === field("alternative").value.trim();
      const price = manual ? prior : (!alternative && selected?.rates[year.value]);
      group("budget").querySelector("input").value = price
        ? `${format.format(Number(price.rate))} ${price.currency === "RUB" ? "₽" : price.currency}`
        : "—";
      row.querySelector("[data-rate-unit]").textContent = price
        ? `За ${selected.unit} · ${price.period === "year" ? "за год" : "разово"}${manual ? " · уточнено ДИТ" : ""}`
        : "";
    }

    function update({ prefill = false } = {}) {
      const release = kind.value === "release";
      const available = catalog.resources.filter(item => !release || item.release);
      const roots = available.filter(item => !item.parent && !["vm_ram", "vm_hdd", "llm_tokens"].includes(item.role));
      const categories = new Map(roots.map(item => [String(item.category), item.categoryName]));
      setOptions(category, "Выберите категорию", categories, categoryId);
      categoryId = category.value;
      const objects = roots.filter(item => String(item.category) === categoryId);
      const special = objects.find(item => ["vm_cpu", "llm_users"].includes(item.role));
      group("object-group").hidden = Boolean(special) || !categoryId;
      setOptions(object, "Выберите объект", objects.map(item => [item.id, item.name]), special?.id ?? objectId);
      objectId = object.value;
      const target = resources.get(objectId);
      const isVm = target?.role === "vm_cpu";
      const isLlm = target?.role === "llm_users";
      const isVipnet = target?.role === "vipnet";
      const isWaf = target?.role === "waf" || available.some(item =>
        item.role === "waf" && String(item.parent) === objectId
      );
      const equipment = ["A", "А"].includes(target?.categoryCode.toUpperCase());
      const standard = Boolean(target && !isVm && !isLlm && !isVipnet);
      const variants = target?.variants
        ? available.filter(item => String(item.parent) === objectId).map(item => [item.id, item.name])
        : [];
      if (target?.variants && !release) variants.push([target.id, "Нет нужного варианта"]);
      if (target?.variants) setOptions(resource, "Выберите вариант", variants, resourceId);
      else setOptions(resource, "Выберите объект", target ? [[target.id, target.name]] : [], target?.id);
      resourceId = resource.value;
      const alternative = Boolean(target?.variants && resourceId === objectId);
      group("resource").querySelector("label").textContent = "Вариант";
      group("resource").hidden = !target?.variants && !group("resource").querySelector(".errorlist");
      group("amounts").hidden = !standard && !group("amounts").querySelector(".errorlist");
      setGroup(group("quantity"), standard);
      group("quantity").querySelector("label").textContent = equipment
        ? `Количество, ${target?.unit || "шт."}`
        : isWaf ? "Количество лицензий WAF"
          : `Количество${target?.unit ? ` · ${target.unit}` : ""}`;
      quantity.inputMode = equipment || isWaf ? "numeric" : "decimal";
      group("budget").hidden = !standard || release;
      updateRate();
      setGroup(group("alternative"), alternative);
      setGroup(group("quarter"), standard && !release && (equipment || ["SW", "G"].includes(target?.categoryCode)));
      const firstQuarter = Number(kind.value === "annual" ? 1 : year.dataset.currentQuarter);
      const previousQuarter = Number(quarter.dataset.previousQuarter);
      const options = [];
      if (year.value === quarter.dataset.previousYear && previousQuarter < firstQuarter) {
        options.push([previousQuarter, `${previousQuarter} квартал (ранее выбран)`]);
      }
      for (let q = firstQuarter; q <= 4; q++) options.push([q, `${q} квартал`]);
      setOptions(quarter, "Не указан", options, quarter.value);
      group("vipnet").hidden = !isVipnet;
      group("waf").hidden = !isWaf;
      if (isWaf) {
        const historyYear = Number(year.value) - 1;
        const history = catalog.waf[historyYear];
        if (prefill && (!quantity.value || quantity.value === String(previousHistory))) {
          quantity.value = history ?? "";
        }
        previousHistory = history;
        group("waf").textContent = history == null
          ? `За ${historyYear} год нет данных.`
          : `История за ${historyYear} год: ${history}. Количество можно изменить.`;
      }
      setGroup(row.querySelector("[data-recipients]"), equipment && standard);
      const native = row.querySelector("[data-recipient-native]");
      native.hidden = true;
      row.querySelector("[data-recipient-picker]").hidden = false;
      updateRecipients();
      setGroup(group("llm"), isLlm);
      setGroup(group("vm"), isVm);
      if (isVm) {
        const current = machine.value;
        const choices = [...machines].map(([id, value]) => [id, value.name]);
        if (!release) choices.push(["new", "Новая"]);
        setOptions(machine, "Выберите ВМ", choices, current);
        updateVm();
      }
    }

    group("catalog").hidden = false;
    group("delete").hidden = true;
    remove.hidden = false;
    remove.addEventListener("click", () => {
      const index = Number(row.dataset.index);
      if (index >= initial) {
        row.remove();
        for (const following of container.children) {
          const previous = Number(following.dataset.index);
          if (previous > index) updateIndex(following, previous, previous - 1);
        }
        total.value = Number(total.value) - 1;
      } else {
        deleted.checked = true;
        row.hidden = true;
        for (const input of row.querySelectorAll("input, select, textarea")) {
          if (input !== deleted) input.disabled = true;
        }
      }
      renumber();
      scheduleTotals();
      if (checked) checked.hidden = true;
      addButton.focus();
    });
    if (deleted.checked) {
      row.hidden = true;
      for (const input of row.querySelectorAll("input, select, textarea")) {
        if (input !== deleted) input.disabled = true;
      }
      return;
    }
    category.addEventListener("change", () => {
      categoryId = category.value;
      objectId = "";
      resourceId = "";
      clearDetails();
      update({ prefill: true });
    });
    object.addEventListener("change", () => {
      objectId = object.value;
      resourceId = "";
      clearDetails();
      update({ prefill: true });
    });
    resource.addEventListener("change", () => {
      resourceId = resource.value;
      basis.value = "";
      field("alternative").value = "";
      update();
    });
    field("alternative").addEventListener("input", updateRate);
    machine.addEventListener("change", () => {
      for (const key of ["vm_name", "vcpu", "ram", "hdd"]) field(key).value = "";
      updateVm();
    });
    group("vm-deltas").addEventListener("input", updateVm);
    recipients.addEventListener("change", updateRecipients);
    row.querySelector("[data-recipient-new]")?.addEventListener("click", () => {
      recipientSelect = recipients;
      dialog.showModal();
    });
    kind.addEventListener("change", () => {
      if (!row.isConnected) return;
      basis.value = "";
      if ((previousKind === "release") !== (kind.value === "release")) {
        for (const key of ["vcpu", "ram", "hdd"]) field(key).value = "";
      }
      previousKind = kind.value;
      update({ prefill: true });
    });
    update();
  }

  updateYear();
  kind.addEventListener("change", updateYear);
  for (const [index, row] of [...container.children].entries()) {
    row.dataset.index = index;
    bindPosition(row);
  }
  function onEdit(event) {
    if (checked) checked.hidden = true;
    if (event.target === kind || container.contains(event.target)) scheduleTotals();
  }
  form.addEventListener("input", onEdit);
  form.addEventListener("change", onEdit);
  if (!checked && form.querySelector(".errorlist")) {
    const visible = element => element.getClientRects().length && !element.disabled;
    const invalid = [...form.querySelectorAll('[aria-invalid="true"]')].find(visible)
      ?? [...form.querySelectorAll(".errorlist")].find(visible);
    if (invalid) {
      if (invalid.matches(".errorlist")) invalid.tabIndex = -1;
      invalid.focus();
    }
  }
  if (!checked) scheduleTotals();
  if (recipientForm) {
    const submit = recipientForm.querySelector('button[type="submit"]');
    const cancel = dialog.querySelector("[data-recipient-cancel]");
    const error = dialog.querySelector("[data-recipient-error]");
    cancel.addEventListener("click", () => dialog.close());
    dialog.addEventListener("cancel", (event) => {
      if (submit.disabled) event.preventDefault();
    });
    recipientForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (submit.disabled) return;
      submit.disabled = true;
      cancel.disabled = true;
      error.textContent = "";
      try {
        const response = await fetch(recipientForm.action, {
          method: "POST",
          headers: { Accept: "application/json" },
          body: new FormData(recipientForm),
        });
        const data = await response.json();
        if (!response.ok) {
          if (data.errors?.full_name) recipientForm.elements.full_name.focus();
          const messages = Object.values(data.errors ?? {}).flat();
          throw new Error(messages.map(({ message }) => message).join(" "));
        }
        const selects = [
          ...form.querySelectorAll('select[name$="-recipients"]'),
          template.content.querySelector('select[name$="-recipients"]'),
        ];
        for (const select of selects) {
          const id = String(data.id);
          if (![...select.options].some((option) => option.value === id)) {
            select.add(new Option(data.name, id, false, select === recipientSelect));
            select.dispatchEvent(new Event("change", { bubbles: true }));
          }
        }
        const contacts = form.elements.contact;
        if (contacts && ![...contacts.options].some(option => option.value === String(data.id))) {
          contacts.add(new Option(data.name, data.id));
        }
        recipientForm.reset();
        recipientForm.elements.creation_token.value = data.next_token;
        dialog.close();
        recipientSelect.closest("fieldset").querySelector("[data-recipient-new]").focus();
      } catch (failure) {
        error.textContent = failure instanceof SyntaxError
          ? "Не удалось создать получателя. Повторите попытку."
          : failure.message || "Не удалось создать получателя. Повторите попытку.";
      } finally {
        submit.disabled = false;
        cancel.disabled = false;
      }
    });
  }
  addButton.hidden = false;
  renumber();
  addButton.addEventListener("click", () => {
    const reusable = Number(total.value) >= maximum
      ? [...container.children].find(row => row.hidden)
      : null;
    const index = Number(reusable?.dataset.index ?? total.value);
    if (index >= maximum) return;
    const row = template.content.firstElementChild.cloneNode(true);
    updateIndex(row, "__prefix__", index);
    if (reusable) reusable.replaceWith(row);
    else {
      container.append(row);
      total.value = index + 1;
    }
    bindPosition(row);
    renumber();
    scheduleTotals();
    if (checked) checked.hidden = true;
    row.querySelector('select[name$="-category"]').focus();
  });
}
