for (const formset of document.querySelectorAll("[data-snapshot-formset]")) {
  const rows = formset.querySelector("[data-snapshot-rows]");
  const total = formset.querySelector('input[name$="-TOTAL_FORMS"]');
  const template = formset.querySelector("template");
  const add = formset.querySelector("[data-snapshot-add]");

  function prepareRow(row) {
    const remove = row.querySelector("[data-snapshot-remove]");
    const flag = row.querySelector('input[name$="-DELETE"]');
    const fields = row.querySelectorAll("input:not([name$='-DELETE']), select");
    function hideRow() {
      row.hidden = true;
      for (const field of fields) field.disabled = true;
    }
    flag.closest("label").hidden = true;
    remove.hidden = false;
    if (flag.checked) hideRow();
    remove.addEventListener("click", () => {
      flag.checked = true;
      hideRow();
      if (!add.disabled) add.focus();
    });
  }

  for (const row of rows.querySelectorAll("[data-snapshot-row]")) {
    prepareRow(row);
  }
  add.hidden = false;
  add.addEventListener("click", () => {
    const index = Number(total.value);
    const fragment = template.content.cloneNode(true);
    for (const element of fragment.querySelectorAll("[name], [id], [for]")) {
      for (const attribute of ["name", "id", "for"]) {
        const value = element.getAttribute(attribute);
        if (value) element.setAttribute(attribute, value.replaceAll("__prefix__", index));
      }
    }
    const row = fragment.querySelector("[data-snapshot-row]");
    prepareRow(row);
    rows.append(fragment);
    total.value = index + 1;
    add.disabled = Number(total.value) >= 200;
    row.querySelector("select").focus();
  });
  add.disabled = Number(total.value) >= 200;
}
