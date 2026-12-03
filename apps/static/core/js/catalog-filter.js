(() => {
    const form = document.querySelector(".catalog-filter");
    const results = document.querySelector("#catalog-results");
    if (!form || !results) return;

    const button = form.querySelector("button");
    const clear = form.querySelector(".field-button--secondary[href]");
    button.hidden = true;
    let timer;
    let pending;

    function update(delay, fallbackUrl = null) {
        clearTimeout(timer);
        pending?.abort();
        const request = new AbortController();
        pending = request;
        const url = new URL(clear.href);
        for (const [key, value] of new FormData(form)) {
            if (value) url.searchParams.set(key, value);
        }
        clear.hidden = !url.search;
        timer = setTimeout(async () => {
            try {
                const response = await fetch(url, {signal: request.signal});
                if (!response.ok) throw new Error("Catalogue unavailable");
                const html = await response.text();
                if (request.signal.aborted) return;
                const page = new DOMParser().parseFromString(html, "text/html");
                const next = page.querySelector("#catalog-results");
                if (!next) throw new Error("Missing catalogue results");
                results.replaceChildren(...next.childNodes);
                history.replaceState(history.state, "", url);
            } catch (error) {
                if (!request.signal.aborted) {
                    if (fallbackUrl) window.location.assign(fallbackUrl);
                    else button.hidden = false;
                }
            }
        }, delay);
    }

    clear.addEventListener("click", event => {
        event.preventDefault();
        for (const control of form.elements) {
            if (control.name === "q") control.value = "";
            else if (control.tagName === "SELECT") control.selectedIndex = 0;
        }
        update(0, clear.href);
    });

    form.addEventListener("input", event => {
        if (event.target.name === "q" && !event.isComposing) update(180);
    });
    form.addEventListener("compositionend", () => update(180));
    form.addEventListener("change", event => {
        if (event.target.matches("select")) update(0);
    });
    form.addEventListener("submit", event => {
        if (button.hidden) {
            event.preventDefault();
            update(0);
        }
    });
})();
