import mimetypes
from pathlib import Path

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.http import FileResponse, Http404
from django.utils._os import safe_join
from django.views.decorators.http import require_safe



@require_safe
def trip_media(request, path):
    """Serve public trip images from the persistent media mount."""
    if not path.startswith(("trips/", "trip_categories/")):
        raise Http404

    try:
        image_path = Path(safe_join(settings.MEDIA_ROOT, path))
        image = image_path.open("rb")
    except (FileNotFoundError, OSError, ValueError, SuspiciousFileOperation):
        raise Http404

    response = FileResponse(
        image,
        content_type=mimetypes.guess_type(path)[0] or "application/octet-stream",
    )
    response["Cache-Control"] = "public, max-age=86400"
    response["X-Content-Type-Options"] = "nosniff"
    return response
