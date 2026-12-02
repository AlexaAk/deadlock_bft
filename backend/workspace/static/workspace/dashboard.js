(() => {
  const dashboard = document.querySelector("[data-dashboard-year]");
  if (!dashboard) return;

  dashboard.querySelector("[data-dashboard-filter]").addEventListener("submit", () => {
    dashboard.querySelector("[data-dashboard-loading]").textContent = "Загружаем сводку…";
  });

  dashboard.addEventListener("click", async (event) => {
    const link = event.target.closest("[data-dashboard-retry]");
    if (!link || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    const section = link.closest("[data-dashboard-block]");
    if (section.getAttribute("aria-busy") === "true") return;
    const url = new URL(link.href);
    url.searchParams.set("block", section.dataset.dashboardBlock);
    const status = section.querySelector("[role=status]");
    section.setAttribute("aria-busy", "true");
    status.textContent = "Загружаем данные…";
    try {
      const response = await fetch(url);
      if (!response.ok || response.redirected) throw new Error();
      const content = new DOMParser().parseFromString(await response.text(), "text/html");
      const candidates = [...content.querySelectorAll("[data-dashboard-block]")];
      const targets = [...dashboard.querySelectorAll("[data-dashboard-block]")].filter(
        target => target.dataset.dashboardBlock === section.dataset.dashboardBlock
      );
      const updates = targets.map((target) => candidates.find(
        candidate => candidate.id === target.id
          && candidate.dataset.dashboardBlock === target.dataset.dashboardBlock
          && candidate.dataset.year === dashboard.dataset.dashboardYear
      ));
      if (candidates.length !== targets.length || updates.some(update => !update)) {
        throw new Error();
      }
      const updated = updates[targets.indexOf(section)];
      targets.forEach((target, index) => target.replaceWith(updates[index]));
      updated.tabIndex = -1;
      updated.focus({ preventScroll: true });
    } catch {
      status.textContent = "Не удалось обновить данные. Повторите загрузку.";
    } finally {
      section.removeAttribute("aria-busy");
    }
  });
})();
