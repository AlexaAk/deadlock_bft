{
  const form = document.querySelector("[data-employee-save]");
  const button = form.querySelector('button[type="submit"]');
  const status = form.querySelector("[data-employee-status]");

  form.querySelector('[aria-invalid="true"]')?.focus();

  form.addEventListener("submit", (event) => {
    if (button.disabled) {
      event.preventDefault();
      return;
    }
    button.disabled = true;
    status.textContent = "Сохранение…";
  });

  window.addEventListener("pageshow", () => {
    button.disabled = false;
    status.textContent = "";
  });
}
