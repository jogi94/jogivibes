document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-trip-gallery]').forEach((gallery) => {
        const images = Array.from(gallery.querySelectorAll('.trip-listing-card__image'));
        const dots = Array.from(gallery.querySelectorAll('[data-gallery-slide]'));
        if (images.length < 2 || dots.length !== images.length) return;

        dots.forEach((dot, index) => {
            dot.addEventListener('click', (event) => {
                event.preventDefault();
                event.stopPropagation();
                images.forEach((image, imageIndex) => image.classList.toggle('is-active', imageIndex === index));
                dots.forEach((item, dotIndex) => item.setAttribute('aria-pressed', String(dotIndex === index)));
            });
        });
    });
});
