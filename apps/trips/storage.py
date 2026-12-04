from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


@deconstructible
class PrivateItineraryStorage(FileSystemStorage):
    """Store itinerary PDFs outside MEDIA_ROOT so they cannot be fetched directly."""

    def __init__(self):
        super().__init__(
            location=settings.PRIVATE_MEDIA_ROOT,
            base_url=None,
            file_permissions_mode=0o640,
            directory_permissions_mode=0o750,
        )
