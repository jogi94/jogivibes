from django import forms
from django.core.files import File
from django.core.files.uploadedfile import UploadedFile
from pathlib import Path
import shutil
import subprocess
import tempfile

from apps.trips.enums import Season
from apps.trips.models import PackageItem, Trip


class MultipleImageInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    widget = MultipleImageInput

    def clean(self, data, initial=None):
        if isinstance(data, (list, tuple)):
            return [super(MultipleImageField, self).clean(image, initial) for image in data]
        if data:
            return [super().clean(data, initial)]
        return []


class TripForm(forms.ModelForm):
    seasons = forms.MultipleChoiceField(
        choices=Season.choices,
        widget=forms.CheckboxSelectMultiple(attrs={"class": "trip-season-options"}),
        required=False,
        label="Seasons",
        help_text="Select all seasons in which this trip is offered.",
    )
    images = MultipleImageField(
        required=False,
        label="Trip images",
        help_text="Select multiple images at once. On edit, new images are added and existing images are kept.",
        widget=MultipleImageInput(attrs={"accept": "image/*"}),
    )

    def clean_video(self):
        video = self.cleaned_data.get("video")
        if not isinstance(video, UploadedFile):
            if video is False:
                self.instance.web_video = ""
            return video
        if Path(video.name).suffix.lower() not in (".mp4", ".mov", ".webm", ".m4v"):
            raise forms.ValidationError("Choose an MP4, MOV or WebM video.")
        if not shutil.which("ffmpeg"):
            raise forms.ValidationError("Video processing is unavailable. Install FFmpeg and try again.")
        try:
            with tempfile.TemporaryDirectory(prefix="trip-video-") as directory:
                source = Path(directory) / "source"
                output = Path(directory) / "optimized.mp4"
                with source.open("wb") as destination:
                    for chunk in video.chunks():
                        destination.write(chunk)
                subprocess.run(["ffmpeg", "-nostdin", "-y", "-v", "error", "-i", str(source),
                    "-map", "0:v:0", "-an", "-vf", "scale='min(1280,iw)':-2,fps=24",
                    "-c:v", "libx264", "-preset", "fast", "-crf", "28",
                    "-movflags", "+faststart", str(output)], check=True, timeout=300,
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                self._optimized_video = tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024)
                with output.open("rb") as encoded:
                    shutil.copyfileobj(encoded, self._optimized_video)
                self._optimized_video.seek(0)
                self._optimized_video_name = Path(video.name).stem + ".mp4"
                video.seek(0)
        except (OSError, subprocess.SubprocessError):
            raise forms.ValidationError("The video could not be processed. Please try another file.")
        return video

    def save(self, commit=True):
        instance = super().save(commit=False)
        optimized = getattr(self, "_optimized_video", None)
        if optimized is not None:
            try:
                instance.web_video.save(self._optimized_video_name, File(optimized), save=False)
            finally:
                optimized.close()
        if commit:
            instance.save()
            self.save_m2m()
        return instance

    class Meta:
        model = Trip
        fields = (
            "name",
            "slug",
            "category",
            "status",
            "is_featured",
            "description",
            "destination",
            "difficulty",
            "seasons",
            "duration_days",
            "max_altitude_m",
            "video",
        )


class PackageItemForm(forms.ModelForm):
    is_included = forms.TypedChoiceField(
        label="List",
        choices=(("True", "What's included"), ("False", "Not included")),
        coerce=lambda value: value == "True",
    )

    class Meta:
        model = PackageItem
        fields = ("name", "description", "is_included")
        widgets = {"description": forms.Textarea(attrs={"rows": 2})}
