document.addEventListener('DOMContentLoaded', () => {
    const share = document.getElementById('trip-share');
    const wishlist = document.getElementById('trip-wishlist');
    const message = document.getElementById('trip-action-message');
    if (!share || !wishlist || !message) return;

    share.addEventListener('click', async () => {
        try {
            if (navigator.share) {
                await navigator.share({ title: document.title, url: window.location.href });
            } else if (navigator.clipboard) {
                await navigator.clipboard.writeText(window.location.href);
                message.textContent = 'Trip link copied.';
            } else {
                message.textContent = 'Copy the page address to share this trip.';
            }
        } catch (error) {
            if (error.name !== 'AbortError') message.textContent = 'Copy the page address to share this trip.';
        }
    });

    const key = 'jogivibes-wishlist';
    const readWishlist = () => {
        try {
            const saved = JSON.parse(localStorage.getItem(key) || '[]');
            return Array.isArray(saved) ? saved : [];
        } catch (_) { return []; }
    };
    const updateButton = (saved) => {
        wishlist.setAttribute('aria-pressed', String(saved));
        wishlist.title = saved ? 'Remove from wishlist' : 'Add to wishlist';
        const icon = wishlist.querySelector('i');
        icon.classList.toggle('ti-heart', !saved);
        icon.classList.toggle('ti-heart-filled', saved);
    };
    updateButton(readWishlist().includes(wishlist.dataset.trip));
    wishlist.addEventListener('click', () => {
        const slug = wishlist.dataset.trip;
        const saved = readWishlist();
        const removing = saved.includes(slug);
        try {
            localStorage.setItem(key, JSON.stringify(removing ? saved.filter(item => item !== slug) : [...saved, slug]));
            updateButton(!removing);
            message.textContent = removing ? 'Removed from wishlist.' : 'Saved to wishlist on this browser.';
        } catch (_) {
            message.textContent = 'Unable to save your wishlist in this browser.';
        }
    });
});

document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-inclusion-carousel]').forEach(section => {
        const cards = section.querySelector('.trip-inclusion-cards');
        const controls = section.querySelector('.trip-inclusion-controls');
        const previous = section.querySelector('[data-carousel-prev]');
        const next = section.querySelector('[data-carousel-next]');
        if (!cards || !controls || !previous || !next) return;
        const update = () => {
            const max = cards.scrollWidth - cards.clientWidth;
            controls.hidden = max <= 1;
            previous.disabled = cards.scrollLeft <= 1;
            next.disabled = cards.scrollLeft >= max - 1;
        };
        const move = direction => {
            const first = cards.querySelector('.trip-inclusion-card');
            if (!first) return;
            const gap = parseFloat(getComputedStyle(cards).columnGap) || 0;
            cards.scrollBy({ left: direction * (first.getBoundingClientRect().width + gap), behavior: 'smooth' });
        };
        previous.addEventListener('click', () => move(-1));
        next.addEventListener('click', () => move(1));
        cards.addEventListener('scroll', update, { passive: true });
        window.addEventListener('resize', update);
        update();
    });
});

document.addEventListener('DOMContentLoaded', () => {
    const description = document.getElementById('trip-description');
    const toggle = document.querySelector('.trip-description-toggle');
    if (!description || !toggle) return;
    const update = () => {
        if (toggle.getAttribute('aria-expanded') === 'true') return;
        description.classList.add('is-collapsed');
        const overflows = description.scrollHeight > description.clientHeight + 1;
        toggle.hidden = !overflows;
        if (!overflows) description.classList.remove('is-collapsed');
    };
    update();
    window.addEventListener('resize', update);
    toggle.addEventListener('click', () => {
        const expanded = toggle.getAttribute('aria-expanded') === 'true';
        description.classList.toggle('is-collapsed', expanded);
        toggle.setAttribute('aria-expanded', String(!expanded));
        toggle.textContent = expanded ? 'Show more' : 'Show less';
    });
});

document.addEventListener('DOMContentLoaded', () => {
    const triggers = document.querySelectorAll('[data-get-itinerary], [data-book-schedule]');
    const dialog = document.getElementById('trip-booking-dialog');
    const booking = document.getElementById('trip-enquiry');
    if (!triggers.length || !dialog || !booking || typeof dialog.showModal !== 'function') return;
    const message = document.getElementById('trip-itinerary-message');
    const joiningPoint = document.getElementById('id_joining_point');
    const month = document.getElementById('id_preferred_departure_month');
    const schedule = document.getElementById('id_preferred_schedule');
    const intentField = dialog.querySelector('[name="booking_intent"]');
    const setIntent = intent => {
        const download = intent === 'itinerary';
        intentField.value = intent;
        dialog.querySelector('#trip-booking-title').textContent = download
            ? 'Fill Form To Download Itinerary' : 'Book Your Trip';
        dialog.querySelector('button[type="submit"]').textContent = download
            ? 'GET ITINERARY' : 'SEND ENQUIRY';
        dialog.querySelector('[data-booking-description]').hidden = download;
        message.textContent = download
            ? 'Verify your email to unlock the itinerary.'
            : 'We’ll confirm availability after you send your details.';
    };
    let lastTrigger = triggers[0];
    const preselectDeparture = trigger => {
        if (!trigger.dataset.bookSchedule || !joiningPoint || !month || !schedule) return;
        joiningPoint.value = trigger.dataset.bookJoiningPoint || '';
        joiningPoint.dispatchEvent(new Event('change', { bubbles: true }));
        month.value = trigger.dataset.bookMonth || '';
        month.dispatchEvent(new Event('change', { bubbles: true }));
        schedule.value = trigger.dataset.bookSchedule;
    };
    triggers.forEach(trigger => {
        trigger.addEventListener('click', event => {
            try {
                const intent = trigger.dataset.bookingIntent || (trigger.dataset.bookSchedule ? 'booking' : 'itinerary');
                setIntent(intent);
                preselectDeparture(trigger);
                dialog.showModal();
                dialog.scrollTop = 0;
                lastTrigger = trigger;
                event.preventDefault();
            } catch (_) {
                // The link opens the trip enquiry page if the dialog cannot open.
            }
        });
    });
    dialog.querySelector('.trip-booking-cancel').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', event => {
        if (event.target !== dialog) return;
        const { left, right, top, bottom } = dialog.getBoundingClientRect();
        if (event.clientX < left || event.clientX > right ||
            event.clientY < top || event.clientY > bottom) dialog.close();
    });
    dialog.addEventListener('close', () => {
        lastTrigger.focus({ preventScroll: true });
    });
    if (dialog.dataset.hasErrors === 'true') {
        setIntent(intentField.value);
        try { dialog.showModal(); } catch (_) { dialog.setAttribute('open', ''); }
    }
});

document.addEventListener('DOMContentLoaded', () => {
    const buttons = document.querySelectorAll('[data-wishlist-trip]');
    const read = () => {
        try {
            const value = JSON.parse(localStorage.getItem('jogivibes-wishlist') || '[]');
            return Array.isArray(value) ? value : [];
        } catch (_) { return []; }
    };
    const refresh = () => {
        const saved = read();
        buttons.forEach(button => {
            const active = saved.includes(button.dataset.wishlistTrip);
            button.setAttribute('aria-pressed', String(active));
            button.setAttribute('aria-label', `${active ? 'Remove' : 'Add'} ${button.dataset.tripName} ${active ? 'from' : 'to'} wishlist`);
            const icon = button.querySelector('i');
            if (icon) {
                icon.classList.toggle('ti-heart-filled', active);
                icon.classList.toggle('ti-heart', !active);
            }
        });
    };
    buttons.forEach(button => button.addEventListener('click', () => {
        const saved = read();
        const slug = button.dataset.wishlistTrip;
        try {
            localStorage.setItem('jogivibes-wishlist', JSON.stringify(saved.includes(slug) ? saved.filter(item => item !== slug) : [...saved, slug]));
            refresh();
        } catch (_) {
            const message = document.getElementById('trip-action-message');
            if (message) message.textContent = 'Unable to save your wishlist in this browser.';
        }
    }));
    window.addEventListener('storage', refresh);
    refresh();
});
