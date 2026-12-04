document.addEventListener("DOMContentLoaded", () => {
    const trip = document.getElementById("id_trip");
    const joiningPoint = document.getElementById("id_joining_point");
    const month = document.getElementById("id_preferred_departure_month");
    const schedule = document.getElementById("id_preferred_schedule");
    const dateField = document.getElementById("departure-date-field");
    const data = document.getElementById("departure-schedules");
    if (!trip || !joiningPoint || !month || !schedule || !dateField || !data) return;

    const monthField = month.closest(".lead-form-field");
    if (!monthField) return;
    const schedules = JSON.parse(data.textContent);

    function updateDates(selected = "") {
        schedule.replaceChildren(new Option("Select a departure date", ""));
        const matches = schedules.filter(item =>
            String(item.trip_id) === trip.value && item.joining_point === joiningPoint.value && item.date.slice(0, 7) === month.value
        );
        for (const item of matches) {
            schedule.add(new Option(item.label, String(item.id)));
        }
        schedule.value = selected;
        dateField.hidden = !month.value;
        schedule.disabled = !month.value;
    }

    function updateMonths(selectedMonth = "", selectedSchedule = "") {
        monthField.hidden = !joiningPoint.value;
        month.disabled = !joiningPoint.value;
        const matches = schedules.filter(item => String(item.trip_id) === trip.value && item.joining_point === joiningPoint.value);
        const months = new Map();
        for (const item of matches) months.set(item.date.slice(0, 7), item.month_label);
        month.replaceChildren(new Option(
            trip.value && !months.size ? "No departures available" : "Select a month", ""
        ));
        for (const [value, label] of months) month.add(new Option(label, value));
        month.value = selectedMonth;
        updateDates(selectedSchedule);
    }

    function updateJoiningPoints(selectedPoint = "", selectedMonth = "", selectedSchedule = "") {
        const points = [...new Set(schedules.filter(item =>
            String(item.trip_id) === trip.value && item.joining_point
        ).map(item => item.joining_point))].sort();
        if (trip.form.hasAttribute("data-flexible-dates")) {
            const available = points.length > 0;
            joiningPoint.closest(".lead-form-field").hidden = !available;
            joiningPoint.disabled = !available;
            for (const field of [joiningPoint, month, schedule]) field.required = available;
        }
        joiningPoint.replaceChildren(new Option(
            trip.value && !points.length ? "No departures available" : "Select a departure city", ""
        ));
        for (const point of points) joiningPoint.add(new Option(point, point));
        joiningPoint.value = selectedPoint;
        updateMonths(selectedMonth, selectedSchedule);
    }

    const initialPoint = joiningPoint.value;
    const initialMonth = month.value;
    const initialSchedule = schedule.value;
    trip.addEventListener("change", () => updateJoiningPoints());
    joiningPoint.addEventListener("change", () => updateMonths());
    month.addEventListener("change", () => updateDates());
    updateJoiningPoints(initialPoint, initialMonth, initialSchedule);
});


document.addEventListener("DOMContentLoaded", () => {
    const month = document.getElementById("id_visit_month");
    const start = document.getElementById("id_visit_start");
    if (!month || !start) return;
    const options = Array.from(start.options);
    function updateStarts() {
        const selected = start.value;
        const prefix = month.value.slice(0, 7);
        const matches = options.filter(option => !option.value || (prefix && option.value.startsWith(prefix)));
        start.replaceChildren(...matches);
        start.value = matches.some(option => option.value === selected) ? selected : "";
        start.disabled = !prefix;
        start.closest(".lead-form-field").hidden = !prefix;
    }
    month.addEventListener("change", updateStarts);
    updateStarts();
});

document.addEventListener("DOMContentLoaded", () => {
    const fields = document.querySelectorAll('.public-enquiry-form [aria-invalid="true"]:enabled');
    for (const field of fields) {
        if (field.getClientRects().length) {
            field.focus();
            break;
        }
    }
});
