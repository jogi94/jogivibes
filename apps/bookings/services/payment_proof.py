"""Private payment images and optional local OCR suggestions."""

from io import BytesIO
import re
import subprocess
import warnings

from django.core.exceptions import ValidationError
from PIL import Image, UnidentifiedImageError

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 16_000_000


def prepare_payment_image(upload):
    if not upload:
        return None
    if upload.size > MAX_UPLOAD_BYTES:
        raise ValidationError("Payment images must be 5 MB or smaller.")
    try:
        upload.seek(0)
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(upload) as image:
                if image.format not in {"JPEG", "PNG", "WEBP"} or image.width * image.height > MAX_PIXELS:
                    raise ValidationError("Use a JPG, PNG or WebP image up to 16 megapixels.")
                image.load()
                clean = image.convert("RGB")
                output = BytesIO()
                clean.save(output, format="PNG")
                return output.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as error:
        raise ValidationError("Choose a valid JPG, PNG or WebP image.") from error
    finally:
        if not upload.closed:
            upload.seek(0)


def payment_suggestions(image_bytes):
    """Read locally and return only unambiguous suggestions for staff review."""
    try:
        result = subprocess.run(
            ["tesseract", "stdin", "stdout", "-l", "eng"],
            input=image_bytes, capture_output=True, timeout=20, check=True,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise ValidationError("Image reading is unavailable. Enter the payment details manually.") from error
    text = result.stdout.decode("utf-8", errors="replace")
    amounts = set(re.findall(r"(?:₹|INR\s*|Rs\.?\s*)\s*([\d,]+(?:\.\d{1,2})?)", text, re.I))
    references = set(re.findall(r"\b\d{12}\b", text))
    return {
        "amount": next(iter(amounts)).replace(",", "") if len(amounts) == 1 else "",
        "transaction_id": next(iter(references)) if len(references) == 1 else "",
    }
