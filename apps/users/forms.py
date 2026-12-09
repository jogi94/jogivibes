from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, BaseUserCreationForm
from django.core.exceptions import ValidationError
import phonenumbers
from phonenumbers.geocoder import LOCALE_DATA

from apps.leads.utils import normalize_phone_number


def phone_country_choices():
    region_codes = {}
    for calling_code, regions in phonenumbers.COUNTRY_CODE_TO_REGION_CODE.items():
        for region in regions:
            if region != "001":
                region_codes.setdefault(region, calling_code)

    choices = []
    for region, calling_code in region_codes.items():
        localized_name = LOCALE_DATA.get(region, {}).get("en", "")
        while localized_name.startswith("*"):
            localized_name = LOCALE_DATA.get(region, {}).get(localized_name[1:], "")
        country_name = localized_name or region
        choices.append((region, f"{country_name} (+{calling_code})"))

    return sorted(choices, key=lambda choice: (choice[0] != "IN", choice[1]))


class UsernameOrEmailAuthenticationForm(AuthenticationForm):
    username = forms.CharField(
        max_length=254,
        label="Username or email",
        widget=forms.TextInput(attrs={
            "autofocus": True,
            "autocomplete": "username",
            "placeholder": "Enter your username or email",
        }),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # AuthenticationForm normally caps this field to USERNAME_FIELD's
        # length. Here that is the phone field (15 chars), but email is 254.
        self.fields["username"].max_length = 254
        self.fields["username"].widget.attrs["maxlength"] = 254


class TravellerSignupForm(BaseUserCreationForm):
    phone_country = forms.ChoiceField(
        choices=phone_country_choices(),
        label="Country/region calling code",
        initial="IN",
        widget=forms.Select(attrs={"autocomplete": "country", "aria-label": "Country calling code"}),
    )
    phone_number = forms.CharField(
        max_length=25,
        label="Phone number",
        help_text="Enter your number without the country code.",
        widget=forms.TextInput(attrs={
            "type": "tel",
            "autocomplete": "tel-national",
            "placeholder": "9876543210",
        }),
    )
    username = forms.CharField(
        max_length=150,
        label="Username",
        widget=forms.TextInput(attrs={"autocomplete": "username"}),
    )
    email = forms.EmailField(
        max_length=254,
        label="Email address",
        widget=forms.EmailInput(attrs={"autocomplete": "email"}),
    )

    class Meta:
        model = get_user_model()
        fields = ("username", "email", "phone_number")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.order_fields(("username", "email", "phone_country", "phone_number", "password1", "password2"))

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        user_model = get_user_model()
        matches = user_model._default_manager.filter(username__iexact=username)
        if self.instance.pk:
            matches = matches.exclude(pk=self.instance.pk)
        if matches.exists():
            raise forms.ValidationError("That username is already in use.")
        return username

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        user_model = get_user_model()
        matches = user_model._default_manager.filter(email__iexact=email)
        if self.instance.pk:
            matches = matches.exclude(pk=self.instance.pk)
        if matches.exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_phone_number(self):
        number = self.cleaned_data["phone_number"]
        region = self.cleaned_data.get("phone_country", "IN")
        try:
            normalized_number = normalize_phone_number(number, default_region=region)
        except ValidationError as error:
            raise forms.ValidationError(error.messages)
        user_model = get_user_model()
        if user_model.phone_number_in_use(normalized_number, exclude_pk=self.instance.pk):
            raise forms.ValidationError("An account with this phone number already exists. Log in instead.")
        return normalized_number
