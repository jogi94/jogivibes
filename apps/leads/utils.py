import phonenumbers

from django.core.exceptions import ValidationError


def normalize_phone_number(phone_number: str, default_region: str = "IN") -> str:
    """
    Normalize phone numbers to E.164 format.

    Numbers without a leading + are interpreted using default_region.
    Explicit international numbers keep their own country code.
    """

    if not phone_number:
        raise ValidationError("Phone number is required.")

    phone_number = phone_number.strip()
    try:
        region = None if phone_number.startswith("+") else default_region
        parsed_number = phonenumbers.parse(phone_number, region)

        if not phonenumbers.is_valid_number(parsed_number):
            raise ValidationError("Enter a valid phone number.")

        return phonenumbers.format_number(parsed_number, phonenumbers.PhoneNumberFormat.E164)
    except phonenumbers.NumberParseException:
        raise ValidationError("Enter a valid international phone number.")
