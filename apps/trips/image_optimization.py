"""Create web copies of trip photos while preserving the original."""
import logging
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)
MAX_WEB_DIMENSIONS = (1800, 1800)


def make_webp_copy(source, original_size):
    """Return a smaller WebP copy of a JPEG, if one can be generated."""
    try:
        with Image.open(source) as image:
            if image.format != "JPEG":
                return None
            # Let Pillow use JPEG decoder scaling before EXIF handling loads
            # pixels. The square bounding box also fits rotated photos.
            image.thumbnail(MAX_WEB_DIMENSIONS, Image.Resampling.LANCZOS)
            photo = ImageOps.exif_transpose(image)
            options = {"quality": 90, "method": 4}
            if photo.mode == "RGB" and photo.info.get("icc_profile"):
                options["icc_profile"] = photo.info["icc_profile"]
            if photo.mode not in ("RGB", "L"):
                photo = photo.convert("RGB")
            with BytesIO() as output:
                photo.save(output, format="WEBP", **options)
                if output.tell() < original_size:
                    return ContentFile(output.getvalue())
    except (OSError, ValueError, Image.DecompressionBombError):
        logger.warning("Could not optimize trip photo %s", source.name, exc_info=True)
    return None
