document.addEventListener("DOMContentLoaded", () => {
    const dialog = document.querySelector(".trip-photo-dialog");
    if (!dialog || !dialog.showModal) return;
    const image = dialog.querySelector("img");
    document.querySelectorAll(".trip-gallery-photo").forEach(link => {
        link.addEventListener("click", event => {
            event.preventDefault();
            image.src = link.href;
            image.alt = link.querySelector("img").alt;
            dialog.showModal();
        });
    });
    dialog.querySelector(".trip-photo-close").addEventListener("click", () => dialog.close());
    dialog.addEventListener("click", event => { if (event.target === dialog) dialog.close(); });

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
