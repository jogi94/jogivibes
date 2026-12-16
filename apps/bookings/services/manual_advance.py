"""Staff-confirmed UPI advances for the first Annapurna offer."""

from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.bookings.enums import BookingStatus, PaymentMethod, PaymentProvider, TripScheduleStatus
from apps.bookings.models import Booking
from apps.bookings.services.availability import get_schedule_availability
from apps.bookings.services.create_booking import create_booking
from apps.bookings.services.payment import create_payment, mark_payment_paid
from apps.leads.permissions import get_accessible_lead
from apps.leads.enums import LeadStatus
from apps.leads.services import change_lead_status
from apps.trips.annapurna_offer import ANNAPURNA_PRICES, ADVANCE_RATE, annapurna_quote
from apps.trips.enums import PricingType, TripStatus
from apps.trips.models import Pricing


def _advance_city(lead, schedule):
    if not schedule or not schedule.capacity_pool_id or schedule.capacity_pool.capacity != 10:
        raise ValidationError("A shared 10-seat capacity pool must be configured first.")
    if schedule.status not in (TripScheduleStatus.PUBLISHED, TripScheduleStatus.ACTIVE):
        raise ValidationError("The selected departure is not open for booking.")
    if schedule.start_date < timezone.localdate():
        raise ValidationError("The selected departure has already passed.")
    if (not lead.trip_id or "annapurna base camp" not in lead.trip.name.casefold()
            or schedule.trip_id != lead.trip_id or schedule.capacity_pool.trip_id != lead.trip_id):
        raise ValidationError("This payment flow is only for an Annapurna Base Camp enquiry.")
    city = next((name for name in ANNAPURNA_PRICES if name.casefold() == schedule.joining_point.strip().casefold()), None)
    if city is None:
        raise ValidationError("This departure has no agreed advance price.")
    if lead.bookings.filter(status__in=(BookingStatus.PENDING, BookingStatus.CONFIRMED)).exists():
        raise ValidationError("This enquiry already has an active booking.")
    return city


def _advance_prices(schedule, city):
    now = timezone.now()
    return Pricing.objects.filter(
        schedule_package__trip_schedule=schedule,
        schedule_package__is_available=True,
        schedule_package__retired_at__isnull=True,
        schedule_package__package__is_active=True,
        schedule_package__package__retired_at__isnull=True,
        schedule_package__package__trip_id=schedule.trip_id,
        pricing_type=PricingType.STANDARD,
        currency="INR",
        amount=ANNAPURNA_PRICES[city],
        is_active=True,
        retired_at__isnull=True,
        effective_from__lte=now,
    ).filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now))


def quote_for_payment_request(lead):
    """Return a quote only while the enquiry can be booked."""
    if not lead.trip_id or lead.trip.status != TripStatus.PUBLISHED:
        return None
    schedule = lead.preferred_schedule
    try:
        city = _advance_city(lead, schedule)
        quote = annapurna_quote(city, lead.group_size)
    except (ValidationError, ValueError):
        return None
    if not _advance_prices(schedule, city).exists():
        return None
    if get_schedule_availability(schedule.pk).available_quantity < lead.group_size:
        return None
    return quote


@transaction.atomic
def confirm_manual_advance(*, user, lead_id, pricing, amount, transaction_id):
    """Record an independently verified payment and allocate seats atomically.

    Staff must check the transaction in Paytm or the linked bank before calling.
    This function does not query Paytm and must not be exposed to customers.
    """
    if not user.is_authenticated or not user.is_staff:
        raise PermissionDenied("Only staff may confirm a manual payment.")
    lead = get_accessible_lead(user, lead_id)
    # Lock only the lead row. PostgreSQL cannot lock the nullable side of the
    # joins to schedule and pool, which select_related would introduce.
    lead = type(lead).objects.select_for_update().get(pk=lead.pk)
    schedule = lead.preferred_schedule
    city = _advance_city(lead, schedule)
    pricing = _advance_prices(schedule, city).filter(pk=pricing.pk).first()
    if pricing is None:
        raise ValidationError("The selected schedule and price do not match the agreed offer.")
    transaction_id = (transaction_id or "").strip()
    if not transaction_id:
        raise ValidationError("Enter the verified UPI transaction ID.")
    try:
        amount = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError("Enter a valid payment amount.")
    total = ANNAPURNA_PRICES[city] * lead.group_size
    if not amount.is_finite() or amount < total * ADVANCE_RATE or amount > total:
        raise ValidationError("The payment must cover the advance and cannot exceed the total.")
    booking = create_booking(schedule_id=schedule.pk, booked_by=user, pricing=pricing,
                             capacity_quantity=lead.group_size, created_by=user)
    booking.originating_lead = lead
    booking.save(update_fields=["originating_lead", "modified"])
    payment = create_payment(booking_id=booking.pk, amount=amount, currency="INR",
                             method=PaymentMethod.UPI, provider=PaymentProvider.MANUAL,
                             created_by=user, provider_transaction_id=transaction_id)
    mark_payment_paid(payment_id=payment.pk, processed_by=user)
    if lead.status != LeadStatus.CONVERTED:
        change_lead_status(user=user, lead_id=lead.pk, new_status=LeadStatus.CONVERTED,
                           reason="Advance verified and booking confirmed.")
    return booking
