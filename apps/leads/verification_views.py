"""Views for existing enquiry email and phone verification flows."""
import logging

from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured, PermissionDenied, ValidationError
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.generic import FormView, TemplateView, View

from apps.leads.email_verification import email_fingerprint, send_verification_email, verify_email_token
from apps.leads.forms import EnquiryPhoneUpdateForm, LeadPhoneVerificationForm
from apps.leads.models import Contact, Lead
from apps.leads.permissions import get_accessible_lead
from apps.leads.services import send_lead_phone_otp, verify_lead_phone_otp

logger = logging.getLogger(__name__)


@method_decorator(never_cache, name="dispatch")
class EnquiryEmailWaitingView(LoginRequiredMixin, UserPassesTestMixin, View):
    def test_func(self):
        try:
            self.lead = get_accessible_lead(self.request.user, self.kwargs["pk"])
        except PermissionDenied:
            self.lead = get_object_or_404(
                Lead.objects.select_related("contact"),
                pk=self.kwargs["pk"],
                created_by=self.request.user,
            )
        return self.request.user.is_staff

    def get(self, request, pk):
        return render(request, "leads/enquiry_verify_email.html", {
            "lead": self.lead,
            "message": request.session.pop("lead_email_message", ""),
        })

    def post(self, request, pk):
        if self.lead.email_verified and self.lead.verified_email == self.lead.contact.email:
            feedback = "This email is already verified."
        elif not cache.add(f"lead-email-resend:{self.lead.pk}", True, 60):
            feedback = "Please wait a minute before sending another email."
        else:
            try:
                send_verification_email(self.lead)
                feedback = "A new verification email was sent."
            except Exception:
                logger.exception("Unable to resend enquiry verification email")
                feedback = "The email could not be sent. Please try again."

        if request.GET.get("return_to") == "lead":
            messages.info(request, feedback)
            return redirect("leads:lead_detail", pk=pk)

        request.session["lead_email_message"] = feedback
        return redirect("leads:enquiry_email_waiting", pk=pk)



@method_decorator(never_cache, name="dispatch")
class EnquiryEmailStatusView(LoginRequiredMixin, UserPassesTestMixin, View):
    def test_func(self):
        self.lead = get_object_or_404(Lead.objects.select_related("contact"), pk=self.kwargs["pk"], created_by=self.request.user)
        return self.request.user.is_staff

    def get(self, request, pk):
        return JsonResponse({"verified": bool(self.lead.email_verified and self.lead.verified_email == self.lead.contact.email)})


@method_decorator(never_cache, name="dispatch")
class EnquiryEmailConfirmView(View):
    def get(self, request, token):
        response = render(request, "leads/enquiry_confirm_email.html", {"token": token})
        response["Referrer-Policy"] = "same-origin"
        return response

    def post(self, request, token):
        verified = verify_email_token(token)
        if verified:
            itinerary_lead = None
            if verified.source == "WEBSITE":
                request.session["itinerary_verified_lead"] = verified.pk
                request.session["itinerary_verified_email"] = email_fingerprint(verified.contact.email)
                if verified.trip.status == "published":
                    from apps.trips.itinerary_views import (
                        itinerary_download_links,
                        verified_itinerary_lead,
                    )
                    itinerary_lead = verified_itinerary_lead(request, verified.trip_id)
            itinerary_trip = itinerary_lead.trip if itinerary_lead else None
            download_url = ""
            auto_download_url = ""
            if itinerary_lead:
                download_url, auto_download_url = itinerary_download_links(itinerary_lead)
            response = render(request, "leads/website_enquiry_received.html",
                              {
                                  "verified": True,
                                  "itinerary_trip": itinerary_trip,
                                  "itinerary_download_url": download_url,
                                  "auto_download_url": auto_download_url,
                              })
        else:
            response = render(request, "leads/enquiry_confirm_email.html", {"result": True}, status=400)
        response["Referrer-Policy"] = "no-referrer"
        return response


class EnquiryPhoneVerificationView(LoginRequiredMixin, UserPassesTestMixin, FormView):
    template_name = "leads/enquiry_verify_phone.html"
    form_class = LeadPhoneVerificationForm

    def test_func(self):
        self.lead = get_object_or_404(
            Lead.objects.select_related("contact"),
            pk=self.kwargs["pk"],
            created_by=self.request.user,
        )
        return self.request.user.is_staff and not self.lead.phone_verified

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["lead"] = self.lead
        context["otp_message"] = self.request.session.pop("lead_otp_message", "")
        return context

    def form_valid(self, form):
        if self.request.POST.get("action") == "resend":
            try:
                send_lead_phone_otp(
                    user=self.request.user,
                    lead=self.lead,
                    phone_number=self.lead.contact.phone_number,
                )
                self.request.session["lead_otp_message"] = "A new code was sent to the enquirer’s mobile."
            except (ValidationError, ImproperlyConfigured):
                self.request.session["lead_otp_message"] = "We could not send a new code. Check the SMS setup and try again."
            return redirect("leads:enquiry_verify", pk=self.lead.pk)

        code = form.cleaned_data["verification_code"].strip()
        if not code:
            form.add_error("verification_code", "Enter the code shared by the enquirer.")
            return self.form_invalid(form)
        try:
            valid = verify_lead_phone_otp(
                user=self.request.user,
                lead=self.lead,
                phone_number=self.lead.contact.phone_number,
                code=code,
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        if not valid:
            form.add_error("verification_code", "That code was not accepted. Try again or update the mobile number.")
            return self.form_invalid(form)

        self.lead.phone_verified = True
        self.lead.verified_phone_number = self.lead.contact.phone_number
        self.lead.modified_by = self.request.user
        self.lead.save(update_fields=["phone_verified", "verified_phone_number", "modified_by", "modified"])
        self.request.session["lead_enquiry_phone_verified"] = True
        return redirect("leads:enquiry_success")


class EnquiryPhoneUpdateView(LoginRequiredMixin, UserPassesTestMixin, FormView):
    template_name = "leads/enquiry_edit_phone.html"
    form_class = EnquiryPhoneUpdateForm

    def test_func(self):
        self.lead = get_object_or_404(
            Lead.objects.select_related("contact"),
            pk=self.kwargs["pk"],
            created_by=self.request.user,
        )
        return self.request.user.is_staff and not self.lead.phone_verified

    def get_initial(self):
        return {"phone_number": self.lead.contact.phone_number}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["lead"] = self.lead
        return context

    def form_valid(self, form):
        phone_number = form.cleaned_data["phone_number"]
        if Contact.objects.filter(phone_number=phone_number).exclude(pk=self.lead.contact_id).exists():
            form.add_error("phone_number", "This number is already linked to another contact. Please confirm the enquirer’s number.")
            return self.form_invalid(form)
        self.lead.contact.phone_number = phone_number
        self.lead.contact.save()
        try:
            send_lead_phone_otp(
                user=self.request.user,
                lead=self.lead,
                phone_number=self.lead.contact.phone_number,
            )
            self.request.session["lead_otp_message"] = "A new code was sent to the updated mobile number."
        except (ValidationError, ImproperlyConfigured):
            self.request.session["lead_otp_message"] = "The number was updated, but we could not send a code. Use Resend code to try again."
        return redirect("leads:enquiry_verify", pk=self.lead.pk)


class PublicEnquirySuccessView(TemplateView):
    template_name = "leads/enquiry_success.html"

    def dispatch(self, request, *args, **kwargs):

        self.phone_verified = request.session.pop(
            "lead_enquiry_phone_verified", False
        )
        if not self.phone_verified:
            raise Http404("Enquiry success page not found.")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["light_navigation"] = True
        context["phone_verified"] = self.phone_verified
        return context
