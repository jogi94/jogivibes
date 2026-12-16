(() => {
    const form = document.querySelector('[data-enquiry-wizard]');
    if (!form) return;

    const sections = Array.from(form.querySelectorAll('[data-step]'));
    const progress = document.querySelector('[data-progress]');
    const tripSummary = form.querySelector('[data-trip-summary]');
    const departures = JSON.parse(document.getElementById('departure-schedules').textContent);
    const departureSelect = form.querySelector('[name="scheduled_departure"]');
    const scheduledTiming = form.querySelector('[name="travel_timing"][value="scheduled"]');
    const customTiming = form.querySelector('[name="travel_timing"][value="date"]');
    const back = form.querySelector('[data-back]');
    const next = form.querySelector('[data-next]');
    const send = form.querySelector('[data-send]');
    const lockedTripId = form.dataset.lockedTrip;
    const backUrl = form.dataset.backUrl;
    const backToReferrer = form.dataset.backToReferrer === "true";
    const firstStep = lockedTripId ? 2 : 1;
    const tripChoice = () => form.querySelector('[name="trip"]:checked');
    let tripId = lockedTripId || tripChoice()?.value;
    let step = Number(form.dataset.startStep);

    function syncDepartures() {
        const selected = departureSelect.value;
        const options = departures.filter(departure => String(departure.trip_id) === tripId);
        departureSelect.options.length = 1;
        for (const departure of options) {
            const label = [departure.label, departure.joining_point].filter(Boolean).join(' · ');
            departureSelect.add(new Option(label, departure.id));
        }
        if (options.some(departure => String(departure.id) === selected)) departureSelect.value = selected;

        const available = options.length > 0;
        scheduledTiming.closest('label').hidden = true;
        customTiming.closest('label').hidden = true;
        scheduledTiming.disabled = !available;
        customTiming.disabled = available;
        scheduledTiming.checked = available;
        customTiming.checked = !available;
        form.querySelector('.enquiry-options legend').textContent = available
            ? 'Pick your departure'
            : 'When are you planning to travel?';
        const help = form.querySelector('[data-date-help]');
        help.textContent = available
            ? 'Select the date and joining city that work best for you.'
            : 'Choose your preferred date and we’ll help you plan your trip.';
        help.hidden = false;
        syncTiming();
    }

    function syncTiming() {
        const timing = form.querySelector('[name="travel_timing"]:checked')?.value;
        for (const wrapper of form.querySelectorAll('[data-timing-field]')) {
            const active = wrapper.dataset.timingField === timing;
            const input = wrapper.querySelector('input, select');
            wrapper.hidden = !active;
            input.disabled = !active;
            input.required = active;
        }
    }

    function showStep(number, moveFocus = true) {
        step = number;
        const active = sections.find(section => Number(section.dataset.step) === step);
        for (const section of sections) section.hidden = section !== active;
        for (const [index, item] of Array.from(progress.children).entries()) {
            const current = index + 1 === step;
            item.classList.toggle('is-complete', index + 1 < step);
            if (current) item.setAttribute('aria-current', 'step');
            else item.removeAttribute('aria-current');
        }

        if (!lockedTripId) {
            const selected = tripChoice();
            tripSummary.hidden = !selected;
            tripSummary.querySelector('[data-trip-name]').textContent =
                selected?.nextElementSibling.textContent ?? '';
        }
        back.hidden = step === firstStep;
        next.hidden = step === 3;
        send.hidden = step !== 3;
        if (moveFocus) {
            active.querySelector('h2').focus({preventScroll: true});
            active.scrollIntoView({block: 'nearest'});
        }
    }

    function firstInvalidControl(section) {
        return Array.from(section.querySelectorAll('input, select, textarea'))
            .find(control => !control.checkValidity());
    }

    function advance() {
        const active = sections.find(section => Number(section.dataset.step) === step);
        const invalid = firstInvalidControl(active);
        if (invalid) invalid.reportValidity();
        else if (step < 3) showStep(step + 1);
    }

    form.addEventListener('change', event => {
        if (event.target.name === 'travel_timing') syncTiming();
        if (event.target.name === 'trip') {
            tripId = tripChoice()?.value;
            syncDepartures();
        }
    });
    back.addEventListener('click', () => {
        if (step === 2 && backToReferrer && backUrl) {
            window.location.assign(backUrl);
            return;
        }
        showStep(step - 1);
    });
    next.addEventListener('click', advance);
    form.addEventListener('submit', event => {
        if (step < 3) {
            event.preventDefault();
            advance();
            return;
        }
        for (const section of sections) {
            const invalid = firstInvalidControl(section);
            if (invalid) {
                event.preventDefault();
                showStep(Number(section.dataset.step));
                invalid.reportValidity();
                break;
            }
        }
    });

    form.noValidate = true;
    progress.hidden = false;
    syncDepartures();
    showStep(step, false);
})();
