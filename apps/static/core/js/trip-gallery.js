document.addEventListener("DOMContentLoaded", () => {
    const dialog = document.querySelector(".trip-photo-dialog");
    if (!dialog || !dialog.showModal) return;
    const image = dialog.querySelector("img");
    const photos = [...document.querySelectorAll(".trip-gallery-photo")];
    const counter = dialog.querySelector(".trip-photo-count");
    let activePhoto = 0;

    function showPhoto(index) {
        activePhoto = (index + photos.length) % photos.length;
        const link = photos[activePhoto];
        image.src = link.href;
        image.alt = link.querySelector("img").alt;
        counter.textContent = `${activePhoto + 1} / ${photos.length}`;
    }

    photos.forEach((link, index) => {
        link.addEventListener("click", event => {
            event.preventDefault();
            showPhoto(index);
            dialog.showModal();
        });
    });
    dialog.querySelector(".trip-photo-close").addEventListener("click", () => dialog.close());
    dialog.querySelector(".trip-photo-prev").addEventListener("click", () => showPhoto(activePhoto - 1));
    dialog.querySelector(".trip-photo-next").addEventListener("click", () => showPhoto(activePhoto + 1));
    dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });
    dialog.addEventListener("keydown", event => {
        if (event.key === "ArrowLeft") {
            event.preventDefault();
            showPhoto(activePhoto - 1);
        } else if (event.key === "ArrowRight") {
            event.preventDefault();
            showPhoto(activePhoto + 1);
        }
    });

    const videoDialog = document.querySelector(".trip-video-dialog");
    const videoTile = document.querySelector(".trip-gallery-video");
    if (!videoDialog || !videoTile) return;
    const video = videoTile.querySelector("video");
    const expand = videoTile.querySelector(".trip-video-expand");
    const enlarged = videoDialog.querySelector(".trip-video-dialog-content");
    function moveVideo(parent, before = null) {
        const time = video.currentTime;
        parent.insertBefore(video, before);
        if (Number.isFinite(time)) video.currentTime = time;
        video.play().catch(() => {});
    }
    expand.addEventListener("click", () => {
        videoDialog.showModal();
        moveVideo(enlarged);
    });
    videoDialog.querySelector(".trip-video-close").addEventListener("click", () => videoDialog.close());
    videoDialog.addEventListener("click", event => { if (event.target === videoDialog) videoDialog.close(); });
    videoDialog.addEventListener("close", () => moveVideo(videoTile, expand));
});
