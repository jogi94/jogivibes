document.addEventListener("DOMContentLoaded", () => {
    const hero = document.querySelector(".hero-section");
    if (!hero) return;
    const copy = hero.querySelector(".hero-copy");
    const cards = [...hero.querySelectorAll(".hero-trip-card")];
    const dots = [...hero.querySelectorAll(".indicator-dot")];
    const title = copy.querySelector("h1");
    const description = copy.querySelector("p");
    const link = copy.querySelector("a");
    const background = document.querySelector(".hero-background-current");
    const slides = [
        { title: title.textContent, description: description.textContent, image: copy.dataset.image, slug: copy.dataset.category },
        ...cards.map(card => ({ title: card.dataset.title, description: card.dataset.description, image: card.dataset.background, slug: card.dataset.category })),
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
        const url = new URL(link.href);
        url.searchParams.set("category", slide.slug);
        link.href = url;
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
        if (cards.length && !reducedMotion.matches) {
            timer = setInterval(advance, 4000);
        }
    }

    function choose(index) {
        movement?.cancel();
        movement = null;
        show(index);
        scheduleRotation();
    }

    cards.forEach((card, i) => card.addEventListener("click", () => choose((active + i + 1) % slides.length)));
    dots.forEach((dot, i) => dot.addEventListener("click", () => choose(i)));
    hero.classList.add("is-ready");
    hero.querySelector(".hero-carousel").classList.add("is-ready");
    reducedMotion.addEventListener("change", () => choose(active));
    scheduleRotation();
});
