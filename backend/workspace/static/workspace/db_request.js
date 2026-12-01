const form = document.querySelector("[data-db-request]");
if (form) {
  const kind = form.elements["kind"];
  const year = form.querySelector("[data-current-year]");
  function updateYear() {
    year.value = kind.value === "annual" ? year.dataset.annualYear : year.dataset.currentYear;
  }
  kind.addEventListener("change", updateYear);
  updateYear();
  const addButton = form.querySelector("[data-db-add-row]");
  const total = form.elements["rows-TOTAL_FORMS"];
  const maximum = Number(form.elements["rows-MAX_NUM_FORMS"].value);
  const dialog = document.querySelector("[data-recipient-dialog]");
  const recipientForm = dialog?.querySelector("form");
  let recipientSelect;

  function bindRecipients(row) {
    const resource = row.querySelector('select[name$="-resource"]');
    const group = row.querySelector("[data-recipients]");
    const select = group.querySelector("select");
    const launch = group.querySelector("[data-recipient-new]");
    function update() {
      const equipment = resource.selectedOptions[0]?.hasAttribute("data-equipment");
      group.hidden = !equipment && !group.querySelector(".errorlist");
      select.disabled = !equipment;
    }
    resource.addEventListener("change", () => {
      update();
      if (select.disabled) select.selectedIndex = -1;
    });
    update();
    if (launch) {
      launch.hidden = false;
      launch.addEventListener("click", () => {
        recipientSelect = select;
        dialog.showModal();
      });
    }
  }

  for (const row of form.querySelectorAll("[data-db-rows] > fieldset")) {
    bindRecipients(row);
  }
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
          const messages = Object.values(data.errors ?? {}).flat();
          throw new Error(messages.map(({ message }) => message).join(" "));
        }
        const template = form.querySelector("[data-db-empty-row]");
        const selects = [
          ...form.querySelectorAll('select[name$="-recipients"]'),
          template.content.querySelector('select[name$="-recipients"]'),
        ];
        for (const select of selects) {
          const id = String(data.id);
          if (![...select.options].some((option) => option.value === id)) {
            select.add(new Option(data.name, id, false, select === recipientSelect));
          }
        }
        recipientForm.reset();
        recipientForm.elements.creation_token.value = data.next_token;
        dialog.close();
        recipientSelect.focus();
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
  addButton.disabled = Number(total.value) >= maximum;
  addButton.addEventListener("click", () => {
    const index = Number(total.value);
    if (index >= maximum) return;
    const row = form.querySelector("[data-db-empty-row]").content.cloneNode(true);
    for (const control of row.querySelectorAll("[name], [id], [for]")) {
      for (const attribute of ["name", "id", "for"]) {
        const value = control.getAttribute(attribute);
        if (value) control.setAttribute(attribute, value.replace("__prefix__", index));
      }
    }
    row.querySelector("legend").textContent = `Позиция ${index + 1}`;
    const firstInput = row.querySelector("select");
    bindRecipients(row.querySelector("fieldset"));
    form.querySelector("[data-db-rows]").append(row);
    total.value = index + 1;
    addButton.disabled = index + 1 >= maximum;
    firstInput.focus();
  });
}
