"""Views for manual payment requests and confirmation."""
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core import signing
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.cache import never_cache

from apps.bookings.services.manual_advance import quote_for_payment_request
from apps.leads.forms import LeadInteractionForm, LeadStatusForm, ManualAdvanceForm
from apps.leads.models import Lead
from apps.leads.permissions import get_accessible_lead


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
        if quote is None:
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
        context = {"lead": lead, "form": ManualAdvanceForm(lead=lead)}
        if quote_for_payment_request(lead) is not None:
            token = signing.dumps(
                {"lead": lead.pk, "schedule": lead.preferred_schedule_id, "group": lead.group_size},
                salt="leads.manual-payment", compress=True,
            )
            from django.urls import reverse
            context["payment_page_url"] = request.build_absolute_uri(reverse("leads:payment_request", args=[token]))
        return render(request, "leads/drawers/confirm_advance.html", context)

    def post(self, request, pk):
        from apps.bookings.services.manual_advance import confirm_manual_advance
        from apps.bookings.services.create_booking import CapacityError
        lead = get_accessible_lead(request.user, pk)
        form = ManualAdvanceForm(request.POST, lead=lead)
        if form.is_valid():
            try:
                booking = confirm_manual_advance(user=request.user, lead_id=pk,
                    pricing=form.cleaned_data["pricing"], amount=form.cleaned_data["amount"],
                    transaction_id=form.cleaned_data["transaction_id"])
                return accept_saved_drawer(render(request, "leads/drawers/confirm_advance.html", {"lead": lead, "saved": f"Payment recorded and booking #{booking.pk} confirmed."}))
            except (ValidationError, CapacityError, ValueError) as error:
                form.add_error(None, str(error))
        context = {"lead": lead, "manual_advance_form": form,
                   "interaction_form": LeadInteractionForm(),
                   "status_form": LeadStatusForm(initial={"status": lead.status}),
                   "interactions": lead.interactions.select_related("created_by").order_by("-interaction_date"),
                   "status_history": lead.status_history.select_related("changed_by").order_by("-changed_at"),
                   "lead_bookings": lead.bookings.prefetch_related("payments").order_by("-created")}
        return render(request, "leads/drawers/confirm_advance.html", {"lead": lead, "form": form}, status=400)
