"""Views for manual payment requests and confirmation."""
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core import signing
from django.core.exceptions import ValidationError
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache

from apps.bookings.services.manual_advance import manual_advance_quote, quote_for_payment_request
from apps.leads.forms import AdvanceCapacityForm, BalancePaymentForm, ManualAdvanceForm, PaymentProofForm
from apps.leads.models import Lead
from apps.leads.permissions import get_accessible_lead, is_crm_admin


@method_decorator(never_cache, name="dispatch")
class PaymentRequestView(View):
    """A short-lived shareable quote. Viewing it never confirms payment."""
    def get(self, request, token):
        try:
            data = signing.loads(token, salt="leads.manual-payment", max_age=7 * 24 * 60 * 60)
            lead = Lead.objects.select_related("trip", "preferred_schedule__capacity_pool").get(pk=data["lead"])
            if lead.preferred_schedule_id != data["schedule"] or lead.group_size != data["group"]:
                raise ValueError("The enquiry changed")
        except (signing.BadSignature, Lead.DoesNotExist, KeyError, TypeError, ValueError) as error:
            raise Http404("This payment request is unavailable.") from error
        quote = quote_for_payment_request(lead)
        if quote is None or data.get("offer") != quote["offer_id"]:
            raise Http404("This payment request is unavailable.")
        response = render(request, "leads/payment_request.html", {
            "quote": quote, "schedule": lead.preferred_schedule, "qr_url": settings.PAYMENT_QR_URL,
        })
        response["Referrer-Policy"] = "no-referrer"
        return response


def accept_saved_drawer(response):
    """Close the current Unpoly drawer after the save has succeeded."""
    response["X-Up-Accept-Layer"] = "null"
    return response


class ConfirmManualAdvanceView(LoginRequiredMixin, View):
    def get(self, request, pk):
        lead = get_accessible_lead(request.user, pk)
        return self.render_form(request, lead, ManualAdvanceForm(lead=lead))

    def render_form(self, request, lead, form, status=200, capacity_form=None):
        context = {"lead": lead, "form": form}
        from apps.bookings.enums import BookingStatus
        from apps.bookings.services.balance_payment import outstanding_balance
        existing = list(lead.bookings.filter(status=BookingStatus.CONFIRMED))
        for booking in existing:
            booking.balance_due = outstanding_balance(booking)
        if existing:
            context["existing_bookings"] = existing
        schedule = lead.preferred_schedule
        if schedule and (not schedule.capacity_pool_id or schedule.capacity_pool.capacity != 10):
            context["capacity_required"] = True
            if not schedule.capacity_pool_id and request.user.is_staff and is_crm_admin(request.user):
                context["capacity_form"] = capacity_form or AdvanceCapacityForm(lead=lead)
        if (quote := quote_for_payment_request(lead)) is not None:
            token = signing.dumps(
                {"lead": lead.pk, "schedule": lead.preferred_schedule_id, "group": lead.group_size, "offer": quote["offer_id"]},
                salt="leads.manual-payment", compress=True,
            )
            from django.urls import reverse
            context["payment_page_url"] = request.build_absolute_uri(reverse("leads:payment_request", args=[token]))
        context["quote"] = quote or manual_advance_quote(lead)
        return render(request, "leads/drawers/confirm_advance.html", context, status=status)

    def post(self, request, pk):
        from apps.bookings.services.manual_advance import confirm_manual_advance, configure_advance_pool
        from apps.bookings.services.create_booking import CapacityError
        lead = get_accessible_lead(request.user, pk)
        if request.POST.get("action") == "configure_capacity":
            from django.core.exceptions import PermissionDenied
            if not request.user.is_staff or not is_crm_admin(request.user):
                raise PermissionDenied
            capacity_form = AdvanceCapacityForm(request.POST, lead=lead)
            if capacity_form.is_valid():
                try:
                    configure_advance_pool(user=request.user, lead_id=pk,
                        schedule_ids=list(capacity_form.cleaned_data["schedules"].values_list("pk", flat=True)),
                        pool_id=getattr(capacity_form.cleaned_data["pool"], "pk", None))
                    lead.refresh_from_db()
                    return self.render_form(request, lead, ManualAdvanceForm(lead=lead))
                except ValidationError as error:
                    capacity_form.add_error(None, error)
            return self.render_form(request, lead, ManualAdvanceForm(lead=lead), status=400,
                                    capacity_form=capacity_form)
        form = ManualAdvanceForm(request.POST, request.FILES, lead=lead)
        if form.is_valid():
            try:
                booking = confirm_manual_advance(user=request.user, lead_id=pk,
                    pricing=form.cleaned_data["pricing"], amount=form.cleaned_data["amount"],
                    transaction_id=form.cleaned_data["transaction_id"],
                    proof_image=form.cleaned_data.get("payment_image"))
                return accept_saved_drawer(render(request, "leads/drawers/confirm_advance.html", {"lead": lead, "saved": f"Payment recorded and booking #{booking.pk} confirmed."}))
            except ValidationError as error:
                form.add_error(None, error)
            except (CapacityError, ValueError) as error:
                form.add_error(None, str(error))
        return self.render_form(request, lead, form, status=400)


@method_decorator(never_cache, name="dispatch")
class BalancePaymentView(LoginRequiredMixin, View):
    def get(self, request, pk, booking_id):
        from apps.bookings.services.balance_payment import accessible_booking, outstanding_balance
        booking = accessible_booking(request.user, pk, booking_id)
        balance = outstanding_balance(booking)
        return self.render_form(request, pk, booking, balance, BalancePaymentForm(initial={"amount": balance}))

    def render_form(self, request, pk, booking, balance, form, status=200):
        return render(request, "leads/drawers/balance_payment.html", {
            "lead": get_accessible_lead(request.user, pk), "booking": booking,
            "balance": balance, "form": form,
        }, status=status)

    def post(self, request, pk, booking_id):
        from django.shortcuts import redirect
        from apps.bookings.services.balance_payment import (
            accessible_booking, outstanding_balance, record_balance_payment,
        )
        booking = accessible_booking(request.user, pk, booking_id)
        form = BalancePaymentForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                record_balance_payment(user=request.user, lead_id=pk, booking_id=booking_id,
                    amount=form.cleaned_data["amount"], transaction_id=form.cleaned_data["transaction_id"],
                    proof_image=form.cleaned_data.get("payment_image"))
                return redirect("leads:lead_transactions", pk=pk)
            except ValidationError as error:
                form.add_error(None, error)
        return self.render_form(request, pk, booking, outstanding_balance(booking), form, status=400)


@method_decorator(never_cache, name="dispatch")
class PaymentProofReadView(LoginRequiredMixin, View):
    def post(self, request, pk):
        from django.core.exceptions import PermissionDenied
        from apps.bookings.services.payment_proof import payment_suggestions
        if not request.user.is_staff:
            raise PermissionDenied
        get_accessible_lead(request.user, pk)
        form = PaymentProofForm(request.POST, request.FILES)
        if not form.is_valid() or not form.cleaned_data.get("payment_image"):
            return JsonResponse({"error": "Choose a valid payment image first."}, status=400)
        try:
            return JsonResponse(payment_suggestions(form.cleaned_data["payment_image"]))
        except ValidationError as error:
            return JsonResponse({"error": error.messages[0]}, status=503)


@method_decorator(never_cache, name="dispatch")
class PaymentProofDownloadView(LoginRequiredMixin, View):
    def get(self, request, pk, payment_id):
        from io import BytesIO
        from django.core.exceptions import PermissionDenied
        from django.shortcuts import get_object_or_404
        from apps.bookings.models import PaymentProof
        if not request.user.is_staff:
            raise PermissionDenied
        lead = get_accessible_lead(request.user, pk)
        proof = get_object_or_404(PaymentProof, payment_id=payment_id,
                                  payment__booking__originating_lead=lead)
        response = FileResponse(BytesIO(bytes(proof.image)), content_type="image/png",
                                filename=f"payment-{payment_id}.png", as_attachment=True)
        response["X-Content-Type-Options"] = "nosniff"
        return response
