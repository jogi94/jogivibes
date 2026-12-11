(() => {
    let timer;
    let pending;
    async function update(form) {
        const params = new URLSearchParams(new FormData(form));
        for (const [key, value] of [...params]) if (!value) params.delete(key);
        const url = `${form.action || location.pathname}?${params}`;
        if (pending) pending.abort();
        pending = new AbortController();
        try {
            const response = await fetch(url, {signal: pending.signal, headers: {'X-Requested-With': 'XMLHttpRequest'}});
            if (!response.ok) throw new Error('Unable to update leads');
            const documentFragment = new DOMParser().parseFromString(await response.text(), 'text/html');
            const next = documentFragment.querySelector('#lead-results');
            const current = document.querySelector('#lead-results');
            if (!next || !current) throw new Error('Missing lead results');
            current.replaceWith(next);
            if (window.up) up.hello(next);
            history.replaceState(history.state, '', url);
            const tabs = document.querySelector('.lead-tabs');
            const updatedTabs = documentFragment.querySelector('.lead-tabs');
            if (tabs && updatedTabs) tabs.replaceWith(updatedTabs);
            const clear = form.querySelector('a');
            const updatedClear = documentFragment.querySelector('.lead-filters a');
            if (clear && updatedClear) clear.href = updatedClear.href;
        } catch (error) {
            if (error.name !== 'AbortError') form.requestSubmit();
        }
    }
    document.addEventListener('click', event => {
        const toggle = event.target.closest('[data-lead-toggle]');
        if (!toggle) return;
        const expanded = toggle.getAttribute('aria-expanded') === 'true';
        toggle.setAttribute('aria-expanded', String(!expanded));
        for (const row of toggle.closest('tbody').querySelectorAll('[data-lead-group-row]')) {
            row.hidden = expanded;
        }
    });
    document.addEventListener('input', event => {
        const form = event.target.closest('.lead-filters');
        if (!form || event.target.type !== 'search' || event.isComposing) return;
        clearTimeout(timer);
        timer = setTimeout(() => update(form), 350);
    });
    document.addEventListener('change', event => {
        const form = event.target.closest('.lead-filters');
        if (!form || event.target.type === 'search') return;
        clearTimeout(timer);
        update(form);
    });
})();
