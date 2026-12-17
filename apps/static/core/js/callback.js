(() => {
    const dialog = document.getElementById("callback");
    if (!dialog?.showModal) return;
    const options = JSON.parse(document.getElementById("callback-options").textContent);
    const form = dialog.querySelector("form");
    const select = form.elements.trip;
    const error = form.querySelector('[role="alert"]');
    const submit = form.querySelector(".cb-submit");
    const choices = [...form.querySelectorAll('[name="kind"]')];
    for (const choice of choices) {
        choice.disabled = choice.value !== "unsure" && !options.some(o => o.kind === choice.value);
        choice.addEventListener("change", update);
    }
    choices.find(choice => !choice.disabled).checked = true;

    function update() {
        const choice = choices.find(item => item.checked);
        const kind = choice.value;
        dialog.querySelector(".cb-art").style.backgroundImage = 'url("' + choice.dataset.art + '")';
        select.disabled = select.closest("label").hidden = kind === "unsure";
        error.hidden = true;
        if (select.disabled) return;
        const title = kind === "yatra" ? "Choose a yatra" : "Choose a " + kind;
        dialog.querySelector(".cb-place span").textContent = title;
        select.replaceChildren(new Option(title, ""));
        for (const item of options.filter(o => o.kind === kind)) {
            select.add(new Option(item.name, item.id));
        }
    }
    function open() {
        if (!dialog.isConnected) return;
        if (document.hidden || document.querySelector("dialog[open]") ||
            document.activeElement.matches("input,textarea,select,[contenteditable]")) {
            setTimeout(open, 2000);
            return;
        }
        update();
        dialog.showModal();
    }
    setTimeout(open, 6000);
    form.querySelector(".cb-cancel").addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", event => {
        if (event.target === dialog) dialog.close();
    });
    form.addEventListener("submit", async event => {
        event.preventDefault();
        if (submit.disabled) return;
        submit.disabled = true;
        error.hidden = true;
        try {
            const response = await fetch(form.action, {method: "POST", body: new FormData(form)});
            const result = await response.json();
            if (!response.ok || !result.ok) {
                error.textContent = result.error || "Please check your details.";
                error.hidden = false;
                return;
            }
            form.hidden = true;
            dialog.querySelector("h2").textContent = "Request received";
            const message = dialog.querySelector(".cb-success");
            message.hidden = false;
            message.focus();
        } catch {
            error.textContent = "Unable to confirm your request. Please try again.";
            error.hidden = false;
        } finally {
            submit.disabled = false;
        }
    });
})();
