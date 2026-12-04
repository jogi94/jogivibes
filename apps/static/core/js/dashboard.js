(() => {
    const dashboard = document.querySelector(".dashboard");
    if (!dashboard) return;

    const menuButton = dashboard.querySelector(".dashboard-menu-toggle");
    const sidebar = dashboard.querySelector("#dashboard-sidebar");
    if (!menuButton || !sidebar) return;

    const autoCollapseDelay = 30_000;
    let collapseTimer;

    function setSidebarOpen(isOpen) {
        window.clearTimeout(collapseTimer);
        dashboard.classList.toggle("sidebar-open", isOpen);
        menuButton.setAttribute("aria-expanded", String(isOpen));

        const label = isOpen ? "Collapse sidebar" : "Expand sidebar";
        menuButton.setAttribute("aria-label", label);
        menuButton.title = label;

        if (isOpen) {
            collapseTimer = window.setTimeout(() => setSidebarOpen(false), autoCollapseDelay);
        }
    }

    menuButton.addEventListener("click", () => {
        setSidebarOpen(!dashboard.classList.contains("sidebar-open"));
    });

    dashboard.addEventListener("keydown", (event) => {
        if (event.key !== "Escape" || event.defaultPrevented) return;
        if (!sidebar.contains(event.target) && !menuButton.contains(event.target)) return;
        if (!dashboard.classList.contains("sidebar-open")) return;

        event.preventDefault();
        setSidebarOpen(false);
        menuButton.focus();
    });

    window.addEventListener("pagehide", () => setSidebarOpen(false));
})();

document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-crm-copy]");
    if (!button) return;

    const panel = button.closest(".crm-action");
    const input = panel.querySelector("[data-crm-copy-source]");
    const feedback = panel.querySelector(".crm-action__copy-feedback");

    try {
        await navigator.clipboard.writeText(input.value);
        feedback.textContent = "Link copied.";
    } catch {
        input.focus();
        input.select();
        feedback.textContent = "Link selected. Use your keyboard or browser menu to copy it.";
    }
});

document.addEventListener("up:layer:opened", (event) => {
    event.origin?.closest?.(".lead-action-menu[popover]")?.hidePopover?.();
});
