import mimetypes
import logging

from django.http import FileResponse, Http404
from django.views.decorators.http import require_safe

from apps.trips.models.trip import TripCategory
from apps.trips.models.trip_image import TripImage

logger = logging.getLogger(__name__)


@require_safe
def trip_media(request, path):
    """Serve only image files referenced by public trip or category records."""
    if not path.startswith(("trips/", "trip_categories/")):
        raise Http404

    trip_image = TripImage.objects.filter(image=path).only("image").first()
    if trip_image:
        image = trip_image.image
    else:
        category = TripCategory.objects.filter(image=path).only("image").first()
        if not category:
            logger.warning("Public media record not found for %s", path)
            raise Http404
        image = category.image

    try:
        image.open("rb")
    except (FileNotFoundError, OSError, ValueError):
        logger.exception("Unable to open public media file %s", path)
        raise Http404

    response = FileResponse(
        image,
        content_type=mimetypes.guess_type(path)[0] or "application/octet-stream",
    )
    response["Cache-Control"] = "public, max-age=86400"
    response["X-Content-Type-Options"] = "nosniff"
    return response
