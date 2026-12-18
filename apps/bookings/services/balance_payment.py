"""Record a verified payment against an existing booking."""

from decimal import Decimal, InvalidOperation

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Sum
from django.shortcuts import get_object_or_404

from apps.bookings.enums import BookingStatus, PaymentMethod, PaymentProvider
from apps.bookings.models import Booking, Payment, PaymentProof
from apps.bookings.services.payment import SETTLED_PAYMENT_STATUSES, create_payment, mark_payment_paid
from apps.leads.permissions import get_accessible_lead


def accessible_booking(user, lead_id, booking_id):
    if not user.is_authenticated or not user.is_staff:
        raise PermissionDenied
    lead = get_accessible_lead(user, lead_id)
    return get_object_or_404(Booking, pk=booking_id, originating_lead=lead)


def outstanding_balance(booking):
    paid = Payment.objects.filter(booking=booking, status__in=SETTLED_PAYMENT_STATUSES).aggregate(
        total=Sum("amount")
    )["total"] or Decimal("0.00")
    return max(Decimal("0.00"), booking.final_amount - paid)


@transaction.atomic
def record_balance_payment(*, user, lead_id, booking_id, amount, transaction_id, proof_image=None):
    booking = accessible_booking(user, lead_id, booking_id)
    booking = Booking.objects.select_for_update().get(pk=booking.pk)
    if booking.status != BookingStatus.CONFIRMED or booking.price_currency != "INR":
        raise ValidationError("Only confirmed INR bookings can receive a balance payment.")
    try:
        amount = Decimal(str(amount))
    except (InvalidOperation, ValueError, TypeError):
        raise ValidationError("Enter a valid payment amount.")
    balance = outstanding_balance(booking)
    if not amount.is_finite() or amount <= 0 or amount > balance:
        raise ValidationError(f"Enter a positive amount up to the outstanding balance of ₹{balance:,.2f}.")
    transaction_id = (transaction_id or "").strip()
    if not transaction_id:
        raise ValidationError("Enter the verified UPI transaction ID.")
    payment = create_payment(booking_id=booking.pk, amount=amount, currency="INR",
                             method=PaymentMethod.UPI, provider=PaymentProvider.MANUAL,
                             created_by=user, provider_transaction_id=transaction_id)
    mark_payment_paid(payment_id=payment.pk, processed_by=user)
    if proof_image:
        PaymentProof.objects.create(payment=payment, image=proof_image)
    return payment
