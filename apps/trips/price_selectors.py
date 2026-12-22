from django.db.models import Q
from django.utils import timezone

from apps.trips.enums import PricingType
from apps.trips.models import Pricing


def current_standard_prices():
    now = timezone.now()
    return Pricing.objects.filter(
        pricing_type=PricingType.STANDARD, currency="INR", is_active=True, retired_at__isnull=True,
        effective_from__lte=now, schedule_package__is_available=True,
        schedule_package__retired_at__isnull=True, schedule_package__package__is_active=True,
        schedule_package__package__retired_at__isnull=True,
    ).filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now))
