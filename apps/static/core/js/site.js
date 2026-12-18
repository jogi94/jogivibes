document.addEventListener("click", (event) => {
    const trigger = event.target.closest("#mobile-menu-trigger");

    if (!trigger) {
        return;
    }

    const menu = document.getElementById("mobile-navigation");

    if (!menu) {
        return;
    }

    const isOpen = trigger.getAttribute("aria-expanded") === "true";
    const nextState = !isOpen;

    trigger.setAttribute("aria-expanded", String(nextState));

    trigger.setAttribute(
        "aria-label",
        nextState
            ? "Close navigation menu"
            : "Open navigation menu"
    );

    menu.hidden = !nextState;
});
document.addEventListener("click", event => {
    document.querySelectorAll(".nav-pop[open]").forEach(menu => {
        if (!menu.contains(event.target)) menu.open = false;
    });
});
document.addEventListener("keydown", event => {
    if (event.key !== "Escape") return;
    const menu = document.querySelector(".nav-pop[open]");
    if (menu) {
        menu.open = false;
        (menu.closest(".nav-group")?.querySelector("a") || menu.querySelector("summary")).focus();
    } else {
        const trigger = document.querySelector("#mobile-menu-trigger[aria-expanded=true]");
        if (trigger) { trigger.click(); trigger.focus(); }
    }
});

document.addEventListener("DOMContentLoaded", () => {
    const selector = ".public-site > .site-header";
    function mountNavbar(header) {
        const listeners = new AbortController();
        const options = { signal: listeners.signal };
        header.querySelectorAll(".nav-group > .nav-pop").forEach(menu => {
            const group = menu.parentElement;
            const link = group.querySelector("a");
            group.addEventListener("pointerenter", event => {
                if (event.pointerType === "mouse") menu.open = true;
            }, options);
            group.addEventListener("pointerleave", () => {
                if (!menu.contains(document.activeElement)) menu.open = false;
            }, options);
            link.addEventListener("keydown", event => {
                if (event.key !== "ArrowDown") return;
                event.preventDefault();
                menu.open = true;
                menu.querySelector("a").focus();
            }, options);
            group.addEventListener("focusout", event => {
                if (!group.contains(event.relatedTarget)) menu.open = false;
            }, options);
        });
        const sync = () => header.classList.toggle("is-scrolled", window.scrollY > 20);
        window.addEventListener("scroll", sync, { passive: true });
        sync();
        return () => { listeners.abort(); window.removeEventListener("scroll", sync); };
    }

    if (window.up) {
        up.compiler(selector, mountNavbar);
    } else {
        const header = document.querySelector(selector);
        if (!header) return;
        // Native navigation also restores pages from the back-forward cache.
        function mountPage() {
            const unmount = mountNavbar(header);
            window.addEventListener("pagehide", unmount, { once: true });
        }
        window.addEventListener("pageshow", mountPage);
    }
});
