import shutil
import subprocess
import tempfile
from pathlib import Path
from unittest import skipUnless

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.trips.forms import TripForm
from apps.trips.models import Destination, Trip, TripImage


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                            "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class TripVideoTests(TestCase):
    def setUp(self):
        destination = Destination.objects.create(name="Nepal", slug="nepal", country="Nepal")
        self.trip = Trip.objects.create(name="Test trek", slug="test-trek", destination=destination,
                                        duration_days=3, status="published")

    def test_gallery_video_and_photos(self):
        self.trip.web_video = "videos/test.mp4"
        self.trip.save()
        for index in range(5):
            TripImage.objects.create(trip=self.trip, image=f"photos/{index}.png", sort_order=index)
        response = self.client.get(reverse("trips:trip_detail", args=[self.trip.slug]))
        self.assertContains(response, 'autoplay muted loop playsinline')
        self.assertContains(response, 'class="trip-gallery-photo"', count=4)
        self.assertContains(response, 'class="trip-photo-dialog"')

    @skipUnless(shutil.which("ffmpeg"), "FFmpeg is required for video conversion")
    def test_uploaded_video_is_converted(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=blue:s=320x240:d=1",
                            "-c:v", "libx264", "-y", str(source)], check=True)
            with override_settings(MEDIA_ROOT=directory):
                form = TripForm(data={"name": "Test trek", "slug": "test-trek", "status": "published",
                                      "destination": self.trip.destination_id, "duration_days": 3},
                                files={"video": SimpleUploadedFile("clip.mp4", source.read_bytes(), content_type="video/mp4")},
                                instance=self.trip)
                self.assertTrue(form.is_valid(), form.errors)
                trip = form.save()
                self.assertTrue(trip.video.storage.exists(trip.video.name))
                self.assertTrue(trip.web_video.storage.exists(trip.web_video.name))
