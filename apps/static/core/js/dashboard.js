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
