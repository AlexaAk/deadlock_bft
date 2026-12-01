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
    form.querySelector("[data-db-rows]").append(row);
    total.value = index + 1;
    addButton.disabled = index + 1 >= maximum;
    firstInput.focus();
  });
}
