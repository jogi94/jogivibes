
from django import forms
from datetime import date, timedelta
from apps.bookings.models import TripSchedule
from apps.leads.enums import (
    ContactResult,
    InteractionChannel,
    InteractionType,
    LeadInterestLevel,
    AcquisitionSource,
    LeadStatus
)
from apps.leads.models import Contact
from apps.leads.selectors import enquiry_joining_points, enquiry_schedules_for_trip
from apps.trips.models import Trip
from apps.trips.price_selectors import current_standard_prices
from apps.trips.enums import TripStatus
from apps.leads.utils import normalize_phone_number
from django.core.exceptions import ValidationError
from django.utils import timezone
from django.contrib.auth import get_user_model
from apps.trips.models import Package


class EnquiryLinkForm(forms.Form):
    trip = forms.ModelChoiceField(queryset=Trip.objects.none())
    campaign_name = forms.CharField(max_length=255, required=False, label="Campaign name")
    reference_name = forms.CharField(max_length=255, required=False, label="Reference person's name")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trip"].queryset = Trip.objects.filter(status=TripStatus.PUBLISHED)


class LeadInteractionForm(forms.Form):
    interaction_date = forms.DateTimeField(
        input_formats=["%Y-%m-%dT%H:%M"],
        widget=forms.DateTimeInput(
            attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M")
    )
    channel = forms.ChoiceField(choices=InteractionChannel.choices)
    interaction_type = forms.ChoiceField(choices=InteractionType.choices)
    contact_result = forms.ChoiceField(choices=ContactResult.choices)
    summary = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}))
    objection = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))
    interest_after_interaction = forms.ChoiceField(choices=[("", "Keep current interest level")]
                                 + list(LeadInterestLevel.choices), required=False)
    next_action = forms.CharField(required=False, max_length=255)
    next_follow_up_date = forms.DateField(required=False, widget=forms.DateInput(attrs={"type": "date"}))


class WebsiteEnquiryForm(forms.Form):
    full_name = forms.CharField(max_length=255, label="Full Name",
        widget=forms.TextInput(attrs={
            "placeholder": "Enter your full name",
        }))
    phone_number = forms.CharField(max_length=16, label="Phone Number",
        widget=forms.TextInput(attrs={
            "placeholder": "Enter your phone number",
            "type": "tel",
        }))
    email = forms.EmailField(required=True,
        widget=forms.EmailInput(attrs={
            "placeholder": "Enter your email address",
        }))
    city = forms.CharField(max_length=100, required=False,
        widget=forms.TextInput(attrs={
            "placeholder": "Your city",
        }))
    trip = forms.ModelChoiceField(queryset=Trip.objects.none(), label="Interested Trip")
    group_size = forms.IntegerField(min_value=1, max_value=10, initial=1, label="Number of Travelers")
    joining_point = forms.ChoiceField(
        choices=[("", "Select a departure city")], label="Departure City"
    )
    preferred_departure_month = forms.ChoiceField(
        choices=[("", "Select a month")], label="Preferred Departure Month"
    )
    preferred_schedule = forms.ModelChoiceField(
        queryset=TripSchedule.objects.none(),
        label="Departure Date",
        empty_label="Select a departure date",
    )
    message = forms.CharField(required=False, label="Additional Requirements",
        widget=forms.Textarea(attrs={
            "rows": 4,
            "placeholder": "Tell us about your travel plans...",
        }))
    website = forms.CharField(
        required=False,
        widget=forms.HiddenInput(attrs={"autocomplete": "off", "tabindex": "-1"}),
        label="",
    )

    consent = forms.BooleanField(label="I agree to be contacted about this enquiry")

    def __init__(self, *args, lock_trip=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trip"].queryset = Trip.objects.filter(
            status=TripStatus.PUBLISHED
        )
        self.fields["trip"].disabled = lock_trip
        trip_id = (
            self.initial.get("trip")
            if lock_trip or not self.is_bound
            else self.data.get("trip") or self.initial.get("trip")
        )
        schedules = enquiry_schedules_for_trip(trip_id)
        if not schedules.exclude(joining_point="").exists():
            for name in ("joining_point", "preferred_departure_month", "preferred_schedule"):
                self.fields[name].required = False
        if str(trip_id or "").isdigit():
            self.fields["joining_point"].choices = [
                ("", "Select a departure city"),
                *((point, point) for point in enquiry_joining_points(schedules)),
            ]
            joining_point = self.data.get("joining_point") if self.is_bound else self.initial.get("joining_point")
            schedules = schedules.filter(joining_point=joining_point) if joining_point else schedules.none()
            months = schedules.dates("start_date", "month")
            self.fields["preferred_departure_month"].choices = [
                ("", "Select a month"),
                *((month.strftime("%Y-%m"), month.strftime("%B %Y")) for month in months),
            ]
            month_value = self.data.get("preferred_departure_month") if self.is_bound else self.initial.get("preferred_departure_month")
            try:
                month = date.fromisoformat(f"{month_value}-01")
            except (TypeError, ValueError):
                pass
            else:
                self.fields["preferred_schedule"].queryset = schedules.filter(
                    start_date__year=month.year, start_date__month=month.month
                )
        self.fields["preferred_schedule"].label_from_instance = (
            lambda schedule: schedule.start_date.strftime("%d %B %Y")
        )

    def clean_trip(self):
        trip = self.cleaned_data["trip"]
        submitted = self.data.get(self.add_prefix("trip"))
        if self.fields["trip"].disabled and submitted and submitted != str(trip.pk):
            raise forms.ValidationError("Please use the trip selected for this link.")
        return trip

    def clean_preferred_departure_month(self):
        month = self.cleaned_data["preferred_departure_month"]
        return date.fromisoformat(f"{month}-01") if month else None

    def clean_phone_number(self):
        try:
            return normalize_phone_number(self.cleaned_data["phone_number"])
        except ValidationError as error:
            raise forms.ValidationError(error.messages)


class PublicEnquiryWizardForm(WebsiteEnquiryForm):
    travel_timing = forms.ChoiceField(
        label="Choose a departure",
        choices=[
            ("scheduled", "Upcoming departures"),
            ("date", "Select your own date"),
        ],
        widget=forms.RadioSelect,
    )
    scheduled_departure = forms.ModelChoiceField(
        label="Departure Date", queryset=TripSchedule.objects.none(),
        empty_label="Choose an option", required=False,
    )
    travel_date = forms.DateField(
        label="Preferred travel date", required=False, input_formats=["%Y-%m-%d"],
        widget=forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
    )
    travel_month = forms.DateField(
        label="Preferred travel month", required=False, input_formats=["%Y-%m"],
        widget=forms.DateInput(format="%Y-%m", attrs={"type": "month", "placeholder": "YYYY-MM"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        trip_field = self.fields["trip"]
        trip_field.empty_label = None
        trip_field.widget = forms.RadioSelect(choices=trip_field.choices)
        self.fields["trip"].label = "Which trip are you interested in?"
        self.fields["group_size"].label = "How many people are travelling?"
        self.fields["city"].label = "City (optional)"
        self.fields["message"].label = "Anything else we should know? (optional)"
        for name, autocomplete in (("full_name", "name"), ("phone_number", "tel"),
                                   ("email", "email"), ("city", "address-level2")):
            self.fields[name].widget.attrs["autocomplete"] = autocomplete

        self.legacy_submission = self.is_bound and "travel_timing" not in self.data
        if self.legacy_submission:
            self.fields["travel_timing"].required = False
            self.fields["scheduled_departure"].disabled = True
            self.initial.pop("scheduled_departure", None)
            return

        timing = self.data.get("travel_timing") if self.is_bound else self.initial.get("travel_timing")
        # Accept submissions from older copies of the public form.
        if timing == "month":
            self.fields["travel_timing"].choices += [("month", "I know the month")]
        elif timing == "flexible":
            self.fields["travel_timing"].choices += [("flexible", "My dates are flexible")]
        for name in ("joining_point", "preferred_departure_month", "preferred_schedule"):
            self.fields[name].required = False
            self.fields[name].disabled = True
            self.initial.pop(name, None)
        departure = self.fields["scheduled_departure"]
        departure.queryset = enquiry_schedules_for_trip(self["trip"].value())
        departure.label_from_instance = lambda schedule: " · ".join(filter(None, (
            schedule.start_date.strftime("%d %B %Y"), schedule.joining_point,
        )))
        for name, active_mode in (("scheduled_departure", "scheduled"),
                                  ("travel_date", "date"), ("travel_month", "month")):
            if self.is_bound and timing != active_mode:
                self.fields[name].disabled = True
                self.initial.pop(name, None)
        today = timezone.localdate()
        self.fields["travel_date"].widget.attrs["min"] = today.isoformat()
        self.fields["travel_month"].widget.attrs["min"] = today.strftime("%Y-%m")

    def clean(self):
        data = super().clean()
        if self.legacy_submission:
            return data

        timing = data.get("travel_timing")
        today = timezone.localdate()
        data["preferred_departure_month"] = None
        data["preferred_schedule"] = None
        if timing == "scheduled" and "scheduled_departure" in data:
            schedule = data["scheduled_departure"]
            if not schedule:
                self.add_error("scheduled_departure", "Choose an upcoming departure for this trip.")
            else:
                data["preferred_schedule"] = schedule
                data["preferred_departure_month"] = schedule.start_date.replace(day=1)
        elif timing == "date" and "travel_date" in data:
            travel_date = data["travel_date"]
            if not travel_date or travel_date < today:
                self.add_error("travel_date", "Choose today or a future travel date.")
                return data
            data["preferred_departure_date"] = travel_date
            data["preferred_departure_month"] = travel_date.replace(day=1)
        elif timing == "month" and "travel_month" in data:
            travel_month = data["travel_month"]
            if not travel_month or travel_month < today.replace(day=1):
                self.add_error("travel_month", "Choose this month or a future month.")
            else:
                data["preferred_departure_month"] = travel_month
        return data


class KumbhEnquiryForm(WebsiteEnquiryForm):
    visit_month = forms.TypedChoiceField(
        label="When would you like to visit?", required=False, coerce=date.fromisoformat, empty_value=None,
        choices=[("", "My dates are flexible")] + [
            (date(2027, month, 1).isoformat(), date(2027, month, 1).strftime("%B %Y"))
            for month in range(1, 5)
        ],
    )

    visit_start = forms.TypedChoiceField(
        label="Preferred start date", required=False, coerce=date.fromisoformat, empty_value=None,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("joining_point", "preferred_departure_month", "preferred_schedule"):
            del self.fields[name]
        first = date(2027, 1, 1)
        last = date(2027, 4, 30)
        days = (first + timedelta(days=i) for i in range((last - first).days + 1))
        # The opening Friday covers the first partial week. Regular starts are Wednesday and Saturday.
        self.fields["visit_start"].choices = [("", "Any start date this month")] + [
            (day.isoformat(), day.strftime("%A, %d %B"))
            for day in days if day == first or day.weekday() in (2, 5)
        ]
        self.order_fields(["full_name", "phone_number", "email", "city", "trip",
                           "group_size", "visit_month", "visit_start", "message", "website", "consent"])

    def clean(self):
        data = super().clean()
        start = data.get("visit_start")
        if start and start.replace(day=1) != data.get("visit_month"):
            self.add_error("visit_start", "Choose a start date within your selected month.")
        data.update(preferred_departure_month=data.get("visit_month"), preferred_schedule=None)
        return data


class AdvanceCapacityForm(forms.Form):
    def __init__(self, *args, lead, **kwargs):
        super().__init__(*args, **kwargs)
        from apps.bookings.models import CapacityPool, TripSchedule
        self.fields["schedules"] = forms.ModelMultipleChoiceField(
            queryset=TripSchedule.objects.filter(trip_id=lead.trip_id, capacity_pool__isnull=True)
            .order_by("start_date", "joining_point"),
            label="Unassigned departures in this trek",
            initial=[lead.preferred_schedule_id],
            widget=forms.CheckboxSelectMultiple,
        )
        self.fields["schedules"].label_from_instance = lambda schedule: (
            f"{schedule.joining_point or 'Pickup'} · {schedule.start_date:%d %b %Y}"
            + (f" · Trek starts {schedule.trek_start_date:%d %b %Y}" if schedule.trek_start_date else "")
        )
        self.fields["pool"] = forms.ModelChoiceField(
            queryset=CapacityPool.objects.filter(trip_id=lead.trip_id, capacity=10),
            required=False, label="Existing shared pool",
            empty_label="Create a new 10-seat pool",
        )


class PaymentProofForm(forms.Form):
    payment_image = forms.FileField(
        required=False, label="Payment screenshot",
        widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
        help_text="JPG, PNG or WebP, up to 5 MB.",
    )

    def clean_payment_image(self):
        from apps.bookings.services.payment_proof import prepare_payment_image
        return prepare_payment_image(self.cleaned_data.get("payment_image"))


class ManualAdvanceForm(PaymentProofForm):
    from apps.trips.models import Pricing
    pricing = forms.ModelChoiceField(queryset=Pricing.objects.none(), label="Agreed trip price")
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0.01, label="Amount received (INR)")
    transaction_id = forms.CharField(max_length=255, label="Verified UPI transaction ID")
    verified = forms.BooleanField(label="I verified this payment in Paytm or the linked bank account")

    def __init__(self, *args, lead=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(["pricing", "amount", "transaction_id", "payment_image", "verified"])
        if lead and lead.preferred_schedule_id:
            self.fields["pricing"].queryset = self.Pricing.objects.filter(
                schedule_package__trip_schedule_id=lead.preferred_schedule_id,
                schedule_package__is_available=True,
                is_active=True, retired_at__isnull=True, pricing_type="standard",
            )
            offer = lead.offers.first()
            if offer:
                field = self.fields["pricing"]
                field.queryset = self.Pricing.objects.filter(
                    pk=offer.pricing_id, schedule_package__trip_schedule_id=lead.preferred_schedule_id,
                    schedule_package__is_available=True, schedule_package__retired_at__isnull=True,
                    schedule_package__package__is_active=True, schedule_package__package__retired_at__isnull=True,
                    pricing_type="standard", currency="INR",
                )
                field.label_from_instance = lambda price: (
                    f"{price.schedule_package.package.name} · ₹{offer.amount:,.2f} per traveller"
                )


class BalancePaymentForm(PaymentProofForm):
    amount = forms.DecimalField(max_digits=12, decimal_places=2, min_value=0.01, label="Amount received (INR)")
    transaction_id = forms.CharField(max_length=255, label="Verified UPI transaction ID")
    verified = forms.BooleanField(label="I verified this payment in Paytm or the linked bank account")


class LeadReassignmentForm(forms.Form):
    assigned_to = forms.ModelChoiceField(
        queryset=get_user_model().objects.none(),
        required=False,
        empty_label="Unassigned",
        label="Assign to",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["assigned_to"].queryset = get_user_model().objects.filter(
            is_active=True, is_staff=True
        ).order_by("first_name", "last_name", "phone_number")


class OfferScheduleField(forms.ModelChoiceField):
    def label_from_instance(self, schedule):
        city = (schedule.joining_point or "").strip()
        return f"{schedule.start_date:%d %b %Y} · {city or 'City missing'}"


class LeadOfferForm(forms.Form):
    schedule = OfferScheduleField(queryset=TripSchedule.objects.none(), label="Departure and price per traveller")
    package = forms.ModelChoiceField(queryset=Package.objects.none())

    amount = forms.DecimalField(required=False, max_digits=12, decimal_places=2, min_value=1,
                                label="Agreed price per traveller (INR)",
                                help_text="Leave blank to use the published price. A discount applies only to this enquiry.")
    reason = forms.CharField(required=False, max_length=500, label="Discount reason")

    def __init__(self, *args, lead=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.lead = lead
        if lead:
            self.fields["schedule"].queryset = TripSchedule.objects.filter(
                trip=lead.trip,
                status__in=["published", "active"],
                start_date__gte=timezone.localdate(),
            ).order_by("start_date", "joining_point")
            self.fields["package"].queryset = Package.objects.filter(
                trip=lead.trip, is_active=True, retired_at__isnull=True
            ).order_by("name")
            if lead.preferred_schedule_id:
                self.initial.setdefault("schedule", lead.preferred_schedule_id)

    def clean(self):
        data = super().clean()
        schedule = data.get("schedule")
        package = data.get("package")
        if not schedule or not package or "amount" not in data:
            return data
        price = current_standard_prices().filter(
            schedule_package__trip_schedule=schedule, schedule_package__package=package
        ).first()
        if not price:
            self.add_error("package", "No active published INR price for this departure and package.")
        elif data["amount"] is None:
            data["amount"] = price.amount
        elif data["amount"] > price.amount:
            self.add_error("amount", "The agreed price cannot exceed the published price.")
        elif data["amount"] < price.amount and not data.get("reason"):
            self.add_error("reason", "Enter a reason for this discount.")
        return data


class LeadPhoneVerificationForm(forms.Form):
    verification_code = forms.CharField(
        required=False,
        max_length=10,
        label="Verification code",
        widget=forms.TextInput(attrs={
            "placeholder": "Enter the code sent by SMS",
            "inputmode": "numeric",
            "autocomplete": "one-time-code",
        }),
    )


class EnquiryPhoneUpdateForm(forms.Form):
    phone_number = forms.CharField(
        max_length=16,
        label="Enquirer mobile number",
        widget=forms.TextInput(attrs={"type": "tel", "placeholder": "Enter the correct mobile number"}),
    )

    def clean_phone_number(self):
        try:
            return normalize_phone_number(self.cleaned_data["phone_number"])
        except ValidationError as error:
            raise forms.ValidationError(error.messages)




class LeadPhoneChangeForm(EnquiryPhoneUpdateForm):
    phone_number = forms.CharField(
        max_length=32,
        label="New phone number",
        widget=forms.TextInput(attrs={"type": "tel", "autocomplete": "tel"}),
    )
    reason = forms.CharField(max_length=500, widget=forms.Textarea(attrs={"rows": 3}))


class LeadStatusForm(forms.Form):
    status = forms.ChoiceField(choices=LeadStatus.choices, label="Lead Status")
    reason = forms.CharField(
        required=False, label="Reason for Status Change",
        widget=forms.Textarea(attrs={
            "rows": 3,
            "placeholder": "Why are you changing this lead's status?",
        }))
