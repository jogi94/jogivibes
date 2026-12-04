from datetime import timedelta
from io import BytesIO
from xml.sax.saxutils import escape

from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.forms import BaseFormSet, formset_factory
from django.http import FileResponse
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from apps.bookings.models import TripSchedule


class RouteDayForm(forms.Form):
    offset = forms.IntegerField(label="Days from trek start", min_value=-365, max_value=365,
                               help_text="Use 0 for the trek start and negative numbers for earlier travel days.")
    title = forms.CharField(max_length=200)
    description = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), max_length=6000,
                                  help_text="Use {city} for the pickup city and {date} for this day’s date.")


class RouteDays(BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors):
            return
        days = self.days()
        if len({day["offset"] for day in days}) != len(days):
            raise ValidationError("Use a different day offset for each entry.")

    def days(self):
        return sorted(
            ({key: form.cleaned_data[key] for key in RouteDayForm.base_fields}
             for form in self.forms if form.cleaned_data and not form.cleaned_data.get("DELETE")),
            key=lambda day: day["offset"],
        )


DayForms = formset_factory(RouteDayForm, formset=RouteDays, extra=1, can_delete=True,
                           max_num=150, validate_max=True)


class ItineraryPdfForm(forms.Form):
    itinerary_pdf = forms.FileField(
        required=False,
        label="Itinerary PDF",
        validators=[FileExtensionValidator(["pdf"])],
        widget=forms.ClearableFileInput(attrs={"accept": "application/pdf"}),
    )
    remove_pdf = forms.BooleanField(required=False, label="Remove the uploaded PDF")

    def clean(self):
        cleaned_data = super().clean()
        upload = cleaned_data.get("itinerary_pdf")
        if upload and cleaned_data.get("remove_pdf"):
            raise ValidationError("Choose a PDF to upload or remove the current PDF, not both.")
        if upload:
            if upload.size > 25 * 1024 * 1024:
                self.add_error("itinerary_pdf", "The PDF must be 25 MB or smaller.")
            else:
                position = upload.tell()
                signature = upload.read(5)
                upload.seek(position)
                if signature != b"%PDF-":
                    self.add_error("itinerary_pdf", "Choose a valid PDF file.")
        return cleaned_data


class DepartureForm(forms.ModelForm):
    class Meta:
        model = TripSchedule
        fields = ("joining_point", "start_date", "trek_start_date", "end_date", "capacity", "capacity_pool", "status")
        labels = {"start_date": "Pickup date", "joining_point": "Pickup city"}
        widgets = {field: forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
                   for field in ("start_date", "trek_start_date", "end_date")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["capacity_pool"].queryset = self.instance.trip.capacity_pools.all()
        self.fields["joining_point"].required = True


def itinerary_days(days, schedule):
    anchor = schedule.trek_start_date or schedule.start_date
    result = []
    for day in days:
        date = anchor + timedelta(days=day["offset"])
        if schedule.start_date <= date <= schedule.end_date:
            def resolve(value):
                return value.replace("{date}", date.strftime("%d %b %Y")).replace("{city}", schedule.joining_point)
            result.append({"date": date, "title": resolve(day["title"]), "description": resolve(day["description"])})
    return result


def render_pdf(trip, schedule, days):
    stream = BytesIO()
    pdf = SimpleDocTemplate(stream, title=f"{trip.name} itinerary", topMargin=18 * mm, bottomMargin=18 * mm)
    styles = getSampleStyleSheet()

    def paragraph(value, style):
        return Paragraph(escape(value).replace("\n", "<br/>"), styles[style])

    content = [paragraph("Jogi Vibes", "Heading2"), paragraph(trip.name, "Title"),
               paragraph(f"Pickup · {schedule.joining_point} · {schedule.start_date:%d %b %Y}", "Normal"),
               paragraph(f"Trek starts · {schedule.trek_start_date or schedule.start_date:%d %b %Y}", "Normal")]
    for day in days:
        content.extend([Spacer(1, 4 * mm), paragraph(f"{day['date']:%d %b %Y} · {day['title']}", "Heading2"),
                        paragraph(day["description"], "BodyText")])
    pdf.build(content)
    stream.seek(0)
    return FileResponse(stream, as_attachment=True, filename=f"{trip.slug}-{schedule.start_date}-{schedule.pk}.pdf",
                        content_type="application/pdf")
