import mimetypes
from pathlib import Path

from django.conf import settings
from django.http import FileResponse, Http404
from django.views.decorators.http import require_safe



@require_safe
def trip_media(request, path):
    """Serve public trip images from the persistent media mount."""
    if not path.startswith(("trips/", "trip_categories/")):
        raise Http404

    try:
        media_root = Path(settings.MEDIA_ROOT).resolve()
        image_path = (media_root / path).resolve()
        image_path.relative_to(media_root)
        image = image_path.open("rb")
    except (FileNotFoundError, OSError, ValueError):
        raise Http404

    content_type = (
        "image/webp" if image_path.suffix.lower() == ".webp"
        else mimetypes.guess_type(path)[0] or "application/octet-stream"
    )
    response = FileResponse(image, content_type=content_type)
    response["Cache-Control"] = "public, max-age=86400"
    response["X-Content-Type-Options"] = "nosniff"
    return response
