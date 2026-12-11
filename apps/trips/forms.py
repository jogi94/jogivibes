from django import forms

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

    class Meta:
        model = Trip
        fields = (
            "name",
            "slug",
            "category",
            "status",
            "description",
            "destination",
            "difficulty",
            "seasons",
            "duration_days",
            "max_altitude_m",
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
