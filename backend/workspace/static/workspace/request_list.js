(() => {
  const form = document.querySelector("[data-request-list-filter]");
  if (!form) return;

  const loading = document.querySelector("[data-request-list-loading]");
  const result = document.querySelector("[data-request-list-result]");
  function showLoading() {
    loading.hidden = false;
    result.hidden = true;
  }
  form.addEventListener("submit", showLoading);
  result.querySelector("[data-request-list-retry]")?.addEventListener("click", (event) => {
    if (!event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) showLoading();
  });
  window.addEventListener("pageshow", () => {
    loading.hidden = true;
    result.hidden = false;
  });
})();
