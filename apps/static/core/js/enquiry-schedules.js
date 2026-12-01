document.addEventListener("DOMContentLoaded", () => {
    const trip = document.getElementById("id_trip");
    const month = document.getElementById("id_preferred_departure_month");
    const schedule = document.getElementById("id_preferred_schedule");
    const dateField = document.getElementById("departure-date-field");
    const data = document.getElementById("departure-schedules");
    if (!trip || !month || !schedule || !dateField || !data) return;

    const schedules = JSON.parse(data.textContent);

    function updateDates(selected = "") {
        schedule.replaceChildren(new Option("Select a departure date", ""));
        const matches = schedules.filter(item =>
            String(item.trip_id) === trip.value && item.date.slice(0, 7) === month.value
        );
        for (const item of matches) {
            schedule.add(new Option(item.label, String(item.id)));
        }
        schedule.value = selected;
        dateField.hidden = !month.value;
    }

    function updateMonths(selectedMonth = "", selectedSchedule = "") {
        const matches = schedules.filter(item => String(item.trip_id) === trip.value);
        const months = new Map();
        for (const item of matches) months.set(item.date.slice(0, 7), item.month_label);
        month.replaceChildren(new Option(
            trip.value && !months.size ? "No departures available" : "Select a month", ""
        ));
        for (const [value, label] of months) month.add(new Option(label, value));
        month.value = selectedMonth;
        updateDates(selectedSchedule);
    }

    const initialMonth = month.value;
    const initialSchedule = schedule.value;
    trip.addEventListener("change", () => updateMonths());
    month.addEventListener("change", () => updateDates());
    updateMonths(initialMonth, initialSchedule);
});
