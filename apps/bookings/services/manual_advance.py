"""Staff-confirmed UPI advances for the first Annapurna offer."""

from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from apps.bookings.enums import BookingStatus, PaymentMethod, PaymentProvider, TripScheduleStatus
from apps.bookings.models import Booking, CapacityPool, PaymentProof, TripSchedule
from apps.bookings.services.availability import get_schedule_availability
from apps.bookings.services.create_booking import create_booking
from apps.bookings.services.payment import create_payment, mark_payment_paid
from apps.leads.permissions import get_accessible_lead
from apps.leads.permissions import is_crm_admin
from apps.leads.enums import LeadStatus
from apps.leads.services import change_lead_status
from apps.trips.annapurna_offer import annapurna_quote
from apps.trips.enums import PricingType, TripStatus
from apps.trips.models import Pricing


@transaction.atomic
def configure_advance_pool(*, user, lead_id, schedule_ids, pool_id=None):
    """Explicitly group unpooled departures after staff identify the same trek."""
    if not user.is_staff or not is_crm_admin(user):
        raise PermissionDenied("Only CRM administrators may configure shared capacity.")
    lead = get_accessible_lead(user, lead_id)
    if not lead.trip_id or "annapurna base camp" not in lead.trip.name.casefold():
        raise ValidationError("This setup is only for Annapurna Base Camp.")
    if not lead.preferred_schedule_id or lead.preferred_schedule_id not in schedule_ids:
        raise ValidationError("Include the enquiry's selected departure.")
    pool = None
    if pool_id:
        pool = CapacityPool.objects.select_for_update().filter(
            pk=pool_id, trip_id=lead.trip_id, capacity=10
        ).first()
        if not pool:
            raise ValidationError("Choose a 10-seat pool for this trip.")
    schedules = list(TripSchedule.objects.select_for_update().filter(
        pk__in=schedule_ids, trip_id=lead.trip_id
    ).order_by("pk"))
    if len(schedules) != len(set(schedule_ids)):
        raise ValidationError("Choose departures belonging to this trip.")
    if any(s.capacity_pool_id and (not pool or s.capacity_pool_id != pool.pk) for s in schedules):
        raise ValidationError("A selected departure already belongs to another pool. Review its setup first.")
    # Count existing reservations once per distinct pool or unpooled schedule.
    from apps.bookings.services.availability import get_schedule_availability
    counted = set()
    consumed = 0
    for schedule in schedules:
        key = ("pool", schedule.capacity_pool_id) if schedule.capacity_pool_id else ("schedule", schedule.pk)
        if key not in counted:
            availability = get_schedule_availability(schedule.pk)
            consumed += (availability.confirmed_quantity + availability.held_quantity
                         + availability.pending_offer_quantity)
            counted.add(key)
    if pool and ("pool", pool.pk) not in counted:
        existing = pool.schedules.first()
        if existing:
            availability = get_schedule_availability(existing.pk)
            consumed += (availability.confirmed_quantity + availability.held_quantity
                         + availability.pending_offer_quantity)
    if consumed > 10:
        raise ValidationError("Existing reservations exceed the shared 10-seat limit.")
    if not pool:
        pool = CapacityPool.objects.create(trip=lead.trip, name=f"Annapurna departure {lead.preferred_schedule_id}", capacity=10,
                                           created_by=user, modified_by=user)
    TripSchedule.objects.filter(pk__in=schedule_ids).update(capacity_pool=pool, modified_by=user)
    return pool


def _advance_city(lead, schedule):
    if not schedule:
        raise ValidationError("Select an open departure first.")
    if schedule.status not in (TripScheduleStatus.PUBLISHED, TripScheduleStatus.ACTIVE):
        raise ValidationError("The selected departure is not open for booking.")
    if schedule.start_date < timezone.localdate():
        raise ValidationError("The selected departure has already passed.")
    if (not lead.trip_id or schedule.trip_id != lead.trip_id
            or (schedule.capacity_pool_id and schedule.capacity_pool.trip_id != lead.trip_id)):
        raise ValidationError("This departure does not belong to the enquiry's trip.")
    city = (schedule.joining_point or "").strip()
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
        is_active=True,
        retired_at__isnull=True,
        effective_from__lte=now,
    ).filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now))


def _agreed_quote(lead, schedule, city, pricing_id=None):
    offer = lead.offers.first()
    if offer:
        prices = Pricing.objects.filter(
            pk=offer.pricing_id, amount=offer.published_amount, currency="INR",
            pricing_type=PricingType.STANDARD, schedule_package__trip_schedule=schedule,
            schedule_package__is_available=True, schedule_package__retired_at__isnull=True,
            schedule_package__package__is_active=True,
            schedule_package__package__retired_at__isnull=True,
            schedule_package__package__trip_id=schedule.trip_id,
        )
    else:
        prices = _advance_prices(schedule, city)
    if pricing_id is not None:
        prices = prices.filter(pk=pricing_id)
    price = prices.first()
    if not price:
        raise ValidationError("The selected schedule and price do not match the agreed offer.")
    quote = annapurna_quote(city, lead.group_size, unit_price=offer.amount if offer else price.amount)
    quote["offer_id"] = offer.pk if offer else None
    return price, quote


def quote_for_payment_request(lead):
    """Return a quote only while the enquiry can be booked."""
    if not lead.trip_id or lead.trip.status != TripStatus.PUBLISHED:
        return None
    quote = manual_advance_quote(lead)
    if quote and get_schedule_availability(lead.preferred_schedule_id).available_quantity >= lead.group_size:
        return quote
    return None


def manual_advance_quote(lead):
    """Show staff the agreed amounts independently of public payment link availability."""
    schedule = lead.preferred_schedule
    try:
        city = _advance_city(lead, schedule)
        _, quote = _agreed_quote(lead, schedule, city)
    except (ValidationError, ValueError):
        return None
    return quote


@transaction.atomic
def confirm_manual_advance(*, user, lead_id, pricing, amount, transaction_id, proof_image=None):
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
    if not pricing.pk:
        raise ValidationError("Select a saved price.")
    pricing, quote = _agreed_quote(lead, schedule, city, pricing.pk)
    transaction_id = (transaction_id or "").strip()
    if not transaction_id:
        raise ValidationError("Enter the verified UPI transaction ID.")
    try:
        amount = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError):
        raise ValidationError("Enter a valid payment amount.")
    total = quote["total"]
    if not amount.is_finite():
        raise ValidationError({"amount": "Enter a valid payment amount."})
    minimum = quote["advance"]
    if amount < minimum:
        raise ValidationError({"amount": (
            f"The minimum advance is ₹{minimum:,.2f}. "
            f"The amount received is ₹{minimum - amount:,.2f} short."
        )})
    if amount > total:
        raise ValidationError({"amount": f"The amount received cannot exceed the trip total of ₹{total:,.2f}."})
    booking = create_booking(schedule_id=schedule.pk, booked_by=user, pricing=pricing,
                             capacity_quantity=lead.group_size, created_by=user,
                             discount_amount=pricing.amount * lead.group_size - total)
    booking.originating_lead = lead
    booking.save(update_fields=["originating_lead", "modified"])
    payment = create_payment(booking_id=booking.pk, amount=amount, currency="INR",
                             method=PaymentMethod.UPI, provider=PaymentProvider.MANUAL,
                             created_by=user, provider_transaction_id=transaction_id)
    mark_payment_paid(payment_id=payment.pk, processed_by=user)
    if proof_image:
        PaymentProof.objects.create(payment=payment, image=proof_image)
    if lead.status != LeadStatus.CONVERTED:
        change_lead_status(user=user, lead_id=lead.pk, new_status=LeadStatus.CONVERTED,
                           reason="Advance verified and booking confirmed.")
    return booking
