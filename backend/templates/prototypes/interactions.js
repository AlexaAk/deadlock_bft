for (const form of document.querySelectorAll("form[data-demo]")) {
  const status = form.querySelector("[role=status]");
  const preview = form.querySelector("[data-demo-preview]");

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const button = event.submitter;
    if (!button) return;

    if (button.hasAttribute("data-needs-reason")) {
      const reason = form.querySelector("[data-demo-reason]");
      if (!reason.value.trim()) {
        reason.setCustomValidity("Укажите причину для этого действия.");
        reason.reportValidity();
        reason.setCustomValidity("");
        return;
      }
    }

    if (preview) preview.hidden = false;
    status.textContent = button.dataset.feedback;
  });

  for (const button of form.querySelectorAll('button[type="submit"]')) {
    button.disabled = false;
  }
}

const filter = document.querySelector("[data-list-filter]");
if (filter) {
  const rows = document.querySelectorAll("[data-request-status]");
  const empty = document.querySelector("[data-list-empty]");
  filter.addEventListener("submit", (event) => {
    event.preventDefault();
    const selected = filter.elements.status.value;
    let visible = 0;
    for (const row of rows) {
      row.hidden = selected !== "" && row.dataset.requestStatus !== selected;
      if (!row.hidden) visible += 1;
    }
    empty.hidden = visible !== 0;
    filter.querySelector("[role=status]").textContent = `Найдено: ${visible}`;
  });
  filter.querySelector("button").disabled = false;
}
