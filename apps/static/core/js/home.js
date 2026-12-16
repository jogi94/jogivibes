document.addEventListener("DOMContentLoaded", () => {
    const hero = document.querySelector(".hero-section");
    if (!hero) return;
    const scrollLink = hero.querySelector(".hero-scroll");
    function updateScrollLink() {
        scrollLink.hidden = window.scrollY > 0;
    }
    window.addEventListener("scroll", updateScrollLink, { passive: true });
    updateScrollLink();

    const copy = hero.querySelector(".hero-copy");
    const cards = [...hero.querySelectorAll(".hero-trip-card")];
    const dots = [...hero.querySelectorAll("button.indicator-dot")];
    const title = copy.querySelector("h1");
    const description = copy.querySelector("p");
    const link = copy.querySelector("a");
    const background = document.querySelector(".hero-background-current");
    const slides = [
        { title: title.textContent, description: description.textContent, image: copy.dataset.image, url: copy.dataset.url },
        ...cards.map(card => ({ title: card.dataset.title, description: card.dataset.description, image: card.dataset.background, url: card.dataset.url })),
    ];
    let active = 0;
    let swapTimer;
    function show(index) {
        clearTimeout(swapTimer);
        if (reducedMotion.matches || index === active) {
            copy.classList.remove("is-changing");
            renderSlide(index);
            return;
        }
        copy.classList.add("is-changing");
        swapTimer = setTimeout(() => {
            renderSlide(index);
            copy.classList.remove("is-changing");
        }, 180);
    }

    function renderSlide(index) {
        active = index;
        const slide = slides[index];
        title.textContent = slide.title;
        description.textContent = slide.description;
        background.style.backgroundImage = 'url("' + slide.image + '")';
        link.href = slide.url;
        hero.querySelector(".current-slide").textContent = String(index + 1).padStart(2, "0");
        dots.forEach((dot, i) => {
            dot.classList.toggle("active", i === index);
            dot.setAttribute("aria-current", String(i === index));
        });
        cards.forEach((card, i) => {
            const other = slides[(index + i + 1) % slides.length];
            card.querySelector("img").src = other.image;
            card.querySelector("img").alt = other.title;
            card.querySelector("span").textContent = other.title;
            card.setAttribute("aria-label", "View " + other.title);
        });
    }
    const track = hero.querySelector(".hero-card-track");
    const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
    let timer;
    let movement;
    let heldPointer = null;

    function advance() {
        if (document.hidden || !hero.isConnected || movement) return;
        const distance = cards[0].offsetWidth + parseFloat(getComputedStyle(track).columnGap);
        movement = track.animate([
            { transform: "translateX(0)" },
            { transform: `translateX(-${distance}px)` },
        ], { duration: 650, easing: "ease-in-out" });
        swapTimer = setTimeout(() => copy.classList.add("is-changing"), 470);
        movement.onfinish = () => {
            movement = null;
            clearTimeout(swapTimer);
            renderSlide((active + 1) % slides.length);
            copy.classList.remove("is-changing");
        };
    }

    function scheduleRotation() {
        clearInterval(timer);
        if (heldPointer === null && cards.length && !reducedMotion.matches) {
            timer = setInterval(advance, 2000);
        }
    }

    function choose(index) {
        movement?.cancel();
        movement = null;
        show(index);
        scheduleRotation();
    }

    hero.addEventListener("pointerdown", event => {
        if (!event.isPrimary || event.button !== 0 || event.target.closest(".hero-trip-card")) return;
        heldPointer = event.pointerId;
        clearInterval(timer);
        // Cancel a pending automatic slide swap as well as the next rotation.
        if (movement) choose(active);
    });

    function resumeRotation(event) {
        if (heldPointer === null || (event.type !== "blur" && event.pointerId !== heldPointer)) return;
        heldPointer = null;
        scheduleRotation();
    }

    window.addEventListener("pointerup", resumeRotation, true);
    window.addEventListener("pointercancel", resumeRotation, true);
    window.addEventListener("blur", resumeRotation);

    cards.forEach((card, i) => card.addEventListener("click", () => choose((active + i + 1) % slides.length)));
    dots.forEach((dot, i) => dot.addEventListener("click", () => choose(i)));
    hero.classList.add("is-ready");
    hero.querySelector(".hero-carousel").classList.add("is-ready");
    reducedMotion.addEventListener("change", () => choose(active));
    scheduleRotation();
});

// Keep the featured row moving while allowing visitors to browse it themselves.
document.addEventListener("DOMContentLoaded", () => {
    const row = document.querySelector(".featured-carousel");
    if (!row) return;
    const motion = matchMedia("(prefers-reduced-motion: reduce)");
    let paused = false;
    let interactingUntil = 0;
    row.addEventListener("focusin", () => { paused = true; });
    row.addEventListener("focusout", event => {
        if (!row.contains(event.relatedTarget)) paused = false;
    });
    row.addEventListener("touchstart", () => { interactingUntil = Date.now() + 8000; }, { passive: true });
    row.addEventListener("wheel", () => { interactingUntil = Date.now() + 8000; }, { passive: true });
    setInterval(() => {
        if (motion.matches || paused || document.hidden || Date.now() < interactingUntil) return;
        const card = row.querySelector(".home-trip-card");
        if (!card || row.querySelectorAll(".home-trip-card").length <= 4 || row.scrollWidth <= row.clientWidth + 1) return;
        const gap = parseFloat(getComputedStyle(row).columnGap) || 0;
        const end = row.scrollWidth - row.clientWidth;
        const next = row.scrollLeft >= end - 2 ? 0 : Math.min(end, row.scrollLeft + card.offsetWidth + gap);
        row.scrollTo({ left: next, behavior: "smooth" });
    }, 2000);
});
