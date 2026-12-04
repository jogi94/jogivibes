from datetime import date
import hashlib
import logging
from django.conf import settings
from django.core.cache import cache
from django.db.models import F, Q
from django.db import transaction
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.views.generic import ListView, DetailView, FormView, TemplateView, DeleteView
from dynamic_preferences.registries import global_preferences_registry
from apps.bookings.services.manual_advance import quote_for_payment_request
from apps.trips.models import Trip
from apps.leads.models import Lead, Contact, EnquiryLink
from apps.leads.permissions import get_accessible_leads, get_accessible_lead
from apps.leads.selectors import get_enquiry_departure_schedules
from django.core.exceptions import ValidationError
from django.urls import reverse, reverse_lazy
from django.shortcuts import redirect
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views import View
from django.views.decorators.cache import never_cache
from django.utils.decorators import method_decorator
from apps.leads.email_verification import email_fingerprint, send_verification_email, verify_email_token
from apps.leads.forms import (
    EnquiryLinkForm,
    LeadInteractionForm,
    WebsiteEnquiryForm,
    ManualAdvanceForm,
    LeadReassignmentForm,
    LeadOfferForm,
    LeadStatusForm,
    LeadPhoneVerificationForm,
    EnquiryPhoneUpdateForm,
)
from apps.leads.services import (
    enquiry_contact,
    record_lead_interaction,
    change_lead_status,
    send_lead_phone_otp,
    verify_lead_phone_otp,
    update_lead,
    configure_lead_offer,
)
from apps.leads.permissions import is_crm_admin
from django.core.exceptions import ImproperlyConfigured
from django.core import signing

logger = logging.getLogger(__name__)
WEBSITE_ENQUIRY_SESSION_KEY = "website_enquiry_lead_id"
WEBSITE_ENQUIRY_EMAIL_KEY = "website_enquiry_email"
WEBSITE_ENQUIRY_EMAIL_FINGERPRINT_KEY = "website_enquiry_email_fingerprint"
WEBSITE_ENQUIRY_RESEND_KEY = "website_enquiry_resend_requested"


class CreateEnquiryLinkView(LoginRequiredMixin, UserPassesTestMixin, FormView):
    template_name = "leads/create_enquiry_link.html"
    form_class = EnquiryLinkForm

    def test_func(self):
        return self.request.user.is_active and self.request.user.is_staff

    def form_valid(self, form):
        link = EnquiryLink.objects.create(created_by=self.request.user, **form.cleaned_data)
        url = self.request.build_absolute_uri(reverse("leads:website_enquiry")) + "?ref=" + str(link.token)
        return self.render_to_response(self.get_context_data(form=form, share_url=url))


def allow_verification_delivery(key):
    # Console mail stays in the development terminal, so immediate retries are safe.
    if settings.DEBUG and settings.EMAIL_BACKEND == "django.core.mail.backends.console.EmailBackend":
        return True
    return cache.add(key, True, 300)


def legacy_enquiry(request):
    url = reverse("leads:website_enquiry", query=request.GET)
    return redirect(url, preserve_request=request.method == "POST")


class WebsiteEnquiryView(FormView):
    """Accept public enquiries without modifying existing contact details."""
    template_name = "leads/website_enquiry.html"
    form_class = WebsiteEnquiryForm
    success_url = reverse_lazy("leads:website_enquiry_success")

    def get_attribution(self):
        token = self.request.GET.get("ref", "")
        if not token:
            return None
        try:
            return EnquiryLink.objects.select_related("trip", "created_by").filter(
                token=token, trip__status="published"
            ).first()
        except (ValueError, ValidationError):
            return None

    def get_initial(self):
        initial = super().get_initial()
        link = self.get_attribution()
        initial["trip"] = link.trip_id if link else self.request.GET.get("trip", "")
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["departure_schedules"] = get_enquiry_departure_schedules()
        context["light_navigation"] = True
        context["invalid_enquiry_link"] = "ref" in self.request.GET and not self.get_attribution()
        return context

    def form_valid(self, form):
        data = form.cleaned_data
        link = self.get_attribution()
        if "ref" in self.request.GET and not link:
            form.add_error(None, "This enquiry link is invalid or no longer available. Please use the general enquiry form.")
            return self.form_invalid(form)
        if link and data["trip"].pk != link.trip_id:
            form.add_error("trip", "Please use the trip selected for this link.")
            return self.form_invalid(form)
        if data["website"]:
            self.request.session.pop(WEBSITE_ENQUIRY_SESSION_KEY, None)
            self.request.session.pop(WEBSITE_ENQUIRY_EMAIL_KEY, None)
            self.request.session.pop(WEBSITE_ENQUIRY_EMAIL_FINGERPRINT_KEY, None)
            return redirect(self.success_url)
        # Use the direct peer address, never a client-supplied forwarding header.
        ip = self.request.META.get("REMOTE_ADDR", "unknown")
        local_development = settings.DEBUG and ip in {"127.0.0.1", "::1"}
        if not local_development:
            key = "public-enquiry:" + hashlib.sha256(ip.encode()).hexdigest()
            if not cache.add(key, 1, 60):
                form.add_error(None, "Please wait a minute before sending another enquiry.")
                return self.form_invalid(form)
        with transaction.atomic():
            try:
                contact = enquiry_contact(
                    phone_number=data["phone_number"], full_name=data["full_name"],
                    email=data["email"], city=data["city"],
                )
            except ValidationError as error:
                form.add_error(None, error)
                return self.form_invalid(form)
            lead = Lead.objects.create(
                contact=contact, trip=data["trip"], group_size=data["group_size"],
                enquiry_link=link, created_by_id=link.created_by_id if link else None,
                assigned_to_id=link.created_by_id if link else None,
                source="WEBSITE", preferred_schedule=data["preferred_schedule"],
                preferred_departure_month=data["preferred_departure_month"],
                preferred_departure_date=getattr(data["preferred_schedule"], "start_date", None) or data.get("visit_start"),
                notes=data["message"],
            )
        submitted_email = data["email"]
        fingerprint = email_fingerprint(submitted_email)
        self.request.session[WEBSITE_ENQUIRY_SESSION_KEY] = lead.pk
        self.request.session[WEBSITE_ENQUIRY_EMAIL_KEY] = submitted_email
        self.request.session[WEBSITE_ENQUIRY_EMAIL_FINGERPRINT_KEY] = fingerprint
        # Do not send mail to a prior contact's address when the submission differs.
        email_key = f"enquiry-mail:{fingerprint}"
        if email_fingerprint(contact.email) == fingerprint and allow_verification_delivery(email_key):
            try:
                send_verification_email(lead)
            except Exception:
                cache.delete(email_key)
                logger.exception("Unable to send public enquiry verification email")
        elif settings.DEBUG:
            logger.warning("Public enquiry %s: verification skipped (address mismatch or delivery cooldown).", lead.pk)
        return redirect(self.success_url)


@method_decorator(never_cache, name="dispatch")
class WebsiteEnquiryReceivedView(View):
    def get(self, request):
        lead_id = request.session.get(WEBSITE_ENQUIRY_SESSION_KEY)
        verified = lead_id is not None and Lead.objects.filter(
            pk=lead_id,
            email_verified=True,
            verified_email=F("contact__email"),
        ).exclude(verified_email="").exists()

        if request.GET.get("status") == "1":
            return JsonResponse({"verified": verified})

        check_status = lead_id is not None and not verified
        submitted_email = ""
        needs_review = False
        if check_status:
            submitted_email = self.get_submitted_email(request, lead_id)
            contact_email = Lead.objects.filter(pk=lead_id).values_list("contact__email", flat=True).first()
            fingerprint = request.session.get(WEBSITE_ENQUIRY_EMAIL_FINGERPRINT_KEY)
            needs_review = bool(fingerprint and email_fingerprint(contact_email or "") != fingerprint)
            check_status = not needs_review
        else:
            request.session.pop(WEBSITE_ENQUIRY_EMAIL_KEY, None)

        return render(request, "leads/website_enquiry_received.html", {
            "verified": verified,
            "check_status": check_status,
            "needs_review": needs_review,
            "submitted_email": submitted_email,
            "resend_requested": request.session.pop(WEBSITE_ENQUIRY_RESEND_KEY, False),
        })

    def get_submitted_email(self, request, lead_id):
        submitted_email = request.session.get(WEBSITE_ENQUIRY_EMAIL_KEY)
        if submitted_email:
            return submitted_email

        # Older receipts kept only a fingerprint. Reveal the address only if it matches.
        fingerprint = request.session.get(WEBSITE_ENQUIRY_EMAIL_FINGERPRINT_KEY)
        if fingerprint:
            contact_email = Lead.objects.filter(pk=lead_id).values_list("contact__email", flat=True).first()
            if contact_email and email_fingerprint(contact_email) == fingerprint:
                return contact_email
        return ""

    def post(self, request):
        lead_id = request.session.get(WEBSITE_ENQUIRY_SESSION_KEY)
        if lead_id is None:
            return redirect("leads:website_enquiry")

        lead = Lead.objects.select_related("contact").filter(
            Q(created_by__isnull=True) | Q(enquiry_link__isnull=False),
            pk=lead_id, source="WEBSITE",
        ).first()
        if lead and not lead.email_verified and lead.contact.email:
            recipient = email_fingerprint(lead.contact.email)
            fingerprint = request.session.get(WEBSITE_ENQUIRY_EMAIL_FINGERPRINT_KEY)
            if fingerprint is None:
                # Older receipts can only resend a link that was already issued for this lead.
                matches_submission = bool(lead.email_verification_token)
            else:
                matches_submission = recipient == fingerprint

            resend_key = f"enquiry-mail-resend:{recipient}"
            if matches_submission and allow_verification_delivery(resend_key):
                try:
                    send_verification_email(lead)
                except Exception:
                    cache.delete(resend_key)
                    logger.exception("Unable to resend public enquiry verification email")
            elif settings.DEBUG:
                logger.warning("Public enquiry %s: resend skipped (%s).", lead.pk,
                               "address mismatch" if not matches_submission else "delivery cooldown")

        # Keep feedback identical when delivery is skipped to avoid revealing contact matches.
        request.session[WEBSITE_ENQUIRY_RESEND_KEY] = True
        return redirect("leads:website_enquiry_success")


def superuser_lead_deletion_enabled():
    """Return whether the global lead-deletion safeguard is enabled."""
    global_preferences = global_preferences_registry.manager()
    return global_preferences["leads__allow_superuser_lead_deletion"]



class LeadListView(LoginRequiredMixin, ListView):
    model = Lead
    template_name = "leads/lead_list.html"
    context_object_name = "leads"
    paginate_by = 25

    def get_queryset(self):
        queryset = (
            get_accessible_leads(self.request.user)
            .select_related(
                "contact",
                "trip",
                "campaign",
                "assigned_to",
                "preferred_schedule",
            )
            .order_by("-created")
        )

        search = self.request.GET.get("q", "").strip()
        status = self.request.GET.get("status", "").strip()
        trip_id = self.request.GET.get("trip", "").strip()
        month = self.request.GET.get("month", "").strip()

        if search:
            queryset = queryset.filter(
                Q(contact__full_name__icontains=search)
                | Q(contact__phone_number__icontains=search)
                | Q(contact__email__icontains=search)
            )

        if status and status in dict(Lead._meta.get_field("status").choices):
            queryset = queryset.filter(status=status)

        if trip_id.isdigit():
            queryset = queryset.filter(trip_id=int(trip_id))

        if month:
            try:
                year, month_number = map(int, month.split("-"))
                date(year, month_number, 1)
                queryset = queryset.filter(
                    preferred_departure_month__year=year,
                    preferred_departure_month__month=month_number,
                )
            except (ValueError, TypeError):
                pass

        return queryset

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["can_manage_lead"] = is_crm_admin(self.request.user)
        context["search_query"] = self.request.GET.get("q", "")
        context["selected_status"] = self.request.GET.get("status", "")
        context["selected_trip"] = self.request.GET.get("trip", "")
        context["selected_month"] = self.request.GET.get("month", "")
        context["status_choices"] = Lead._meta.get_field("status").choices
        context["trips"] = Trip.objects.order_by("name")
        context["can_delete_lead"] = (
                self.request.user.is_superuser and superuser_lead_deletion_enabled()
        )
        return context


class LeadDetailView(LoginRequiredMixin, DetailView):
    model = Lead
    template_name = "leads/lead_detail.html"
    context_object_name = "lead"

    def get_object(self, queryset=None):
        return get_accessible_lead(
            self.request.user,
            self.kwargs["pk"],
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["can_manage_lead"] = is_crm_admin(self.request.user)
        context["can_manage_offer"] = (
            context["can_manage_lead"]
            and "annapurna base camp" in self.object.trip.name.casefold()
        )
        context["interaction_form"] = LeadInteractionForm()
        context["status_form"] = LeadStatusForm(initial={"status": self.object.status})
        if self.request.user.is_staff:
            context["manual_advance_form"] = ManualAdvanceForm(lead=self.object)
            if quote_for_payment_request(self.object) is not None:
                token = signing.dumps(
                    {"lead": self.object.pk, "schedule": self.object.preferred_schedule_id, "group": self.object.group_size},
                    salt="leads.manual-payment",
                    compress=True,
                )
                context["payment_page_url"] = self.request.build_absolute_uri(
                    reverse("leads:payment_request", kwargs={"token": token})
                )
        context["interactions"] = self.object.interactions.select_related("created_by").order_by("-interaction_date")
        context["status_history"] = self.object.status_history.select_related("changed_by").order_by("-changed_at")
        context["lead_bookings"] = self.object.bookings.prefetch_related("payments").order_by("-created")
        return context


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
        return render(request, "leads/drawers/confirm_advance.html", {"lead": lead, "form": ManualAdvanceForm(lead=lead)})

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


class LeadDrawerView(LoginRequiredMixin, View):
    """Unpoly drawer endpoints for staff CRM actions."""

    def dispatch(self, request, *args, **kwargs):
        self.lead = get_accessible_lead(request.user, kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)


class LeadReassignmentDrawerView(LeadDrawerView):
    template_name = "leads/drawers/lead_reassign.html"

    def get(self, request, pk):
        if not is_crm_admin(request.user):
            raise Http404
        return render(request, self.template_name, {"lead": self.lead, "form": LeadReassignmentForm(initial={"assigned_to": self.lead.assigned_to_id})})

    def post(self, request, pk):
        if not is_crm_admin(request.user):
            raise Http404
        form = LeadReassignmentForm(request.POST)
        if form.is_valid():
            lead = update_lead(
                user=request.user, lead_id=pk, assigned_to=form.cleaned_data["assigned_to"],
                update_assignment=True,
            )
            return accept_saved_drawer(render(request, self.template_name, {"lead": lead, "saved": True}))
        return render(request, self.template_name, {"lead": self.lead, "form": form}, status=400)


class LeadOfferDrawerView(LeadDrawerView):
    template_name = "leads/drawers/lead_offer.html"

    def get(self, request, pk):
        if not is_crm_admin(request.user):
            raise Http404
        return render(request, self.template_name, {"lead": self.lead, "form": LeadOfferForm(lead=self.lead)})

    def post(self, request, pk):
        if not is_crm_admin(request.user):
            raise Http404
        form = LeadOfferForm(request.POST, lead=self.lead)
        if form.is_valid():
            try:
                configure_lead_offer(user=request.user, lead_id=pk, **form.cleaned_data)
                return accept_saved_drawer(render(request, self.template_name, {"lead": self.lead, "form": LeadOfferForm(lead=self.lead), "saved": True}))
            except ValidationError as error:
                form.add_error(None, error)
        return render(request, self.template_name, {"lead": self.lead, "form": form}, status=400)


class LeadTransactionsDrawerView(LeadDrawerView):
    def get(self, request, pk):
        bookings = self.lead.bookings.prefetch_related("payments").order_by("-created")
        return render(request, "leads/drawers/transactions.html", {"lead": self.lead, "bookings": bookings})


class LeadShareTripDrawerView(LeadDrawerView):
    def get(self, request, pk):
        path = reverse("leads:website_enquiry") + f"?trip={self.lead.trip_id}"
        return render(request, "leads/drawers/share_trip.html", {"lead": self.lead, "trip_url": request.build_absolute_uri(path)})


class LeadStatusDrawerView(LeadDrawerView):
    def get(self, request, pk):
        return render(request, "leads/drawers/status.html", {"lead": self.lead, "form": LeadStatusForm(initial={"status": self.lead.status})})

    def post(self, request, pk):
        form = LeadStatusForm(request.POST)
        if form.is_valid():
            try:
                change_lead_status(user=request.user, lead_id=pk, new_status=form.cleaned_data["status"], reason=form.cleaned_data["reason"])
                return accept_saved_drawer(render(request, "leads/drawers/status.html", {"lead": self.lead, "saved": True}))
            except ValidationError as error:
                form.add_error(None, error)
        return render(request, "leads/drawers/status.html", {"lead": self.lead, "form": form}, status=400)


class LeadInteractionDrawerView(LeadDrawerView):
    def get(self, request, pk):
        return render(request, "leads/drawers/interaction.html", {"lead": self.lead, "form": LeadInteractionForm()})

    def post(self, request, pk):
        form = LeadInteractionForm(request.POST)
        if form.is_valid():
            try:
                record_lead_interaction(user=request.user, lead_id=pk, **form.cleaned_data)
                return accept_saved_drawer(render(request, "leads/drawers/interaction.html", {"lead": self.lead, "saved": True}))
            except ValidationError as error:
                form.add_error(None, error)
        return render(request, "leads/drawers/interaction.html", {"lead": self.lead, "form": form}, status=400)


class LeadDeleteView(LoginRequiredMixin, UserPassesTestMixin, DeleteView):
    model = Lead
    template_name = "leads/lead_confirm_delete.html"
    context_object_name = "lead"
    success_url = reverse_lazy("leads:lead_list")

    def get_object(self, queryset=None):
        return get_accessible_lead(self.request.user, self.kwargs["pk"])

    def test_func(self):
        return (
            self.request.user.is_superuser
            and superuser_lead_deletion_enabled()
        )

    def form_valid(self, form):
        with transaction.atomic():
            self.object.interactions.all().delete()
            self.object.status_history.all().delete()
            return super().form_valid(form)



class LeadInteractionCreateView(LoginRequiredMixin, FormView):
    template_name = "leads/lead_detail.html"
    form_class = LeadInteractionForm

    def dispatch(self, request, *args, **kwargs):
        self.lead = get_accessible_lead(request.user, kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["lead"] = self.lead
        context["interaction_form"] = context["form"]
        context["status_form"] = LeadStatusForm(initial={"status": self.lead.status})
        context["interactions"] = self.lead.interactions.select_related("created_by").order_by("-interaction_date")
        context["status_history"] = self.lead.status_history.select_related("changed_by").order_by("-changed_at")
        return context

    def form_valid(self, form):
        try:
            record_lead_interaction(user=self.request.user, lead_id=self.lead.pk, **form.cleaned_data)
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("leads:lead_detail", kwargs={"pk": self.lead.pk})



@method_decorator(never_cache, name="dispatch")
class EnquiryEmailWaitingView(LoginRequiredMixin, UserPassesTestMixin, View):
    def test_func(self):
        self.lead = get_object_or_404(Lead.objects.select_related("contact"), pk=self.kwargs["pk"], created_by=self.request.user)
        return self.request.user.is_staff

    def get(self, request, pk):
        return render(request, "leads/enquiry_verify_email.html", {
            "lead": self.lead,
            "message": request.session.pop("lead_email_message", ""),
        })

    def post(self, request, pk):
        if self.lead.email_verified and self.lead.verified_email == self.lead.contact.email:
            request.session["lead_email_message"] = "This email is already verified."
        elif not cache.add(f"lead-email-resend:{self.lead.pk}", True, 60):
            request.session["lead_email_message"] = "Please wait a minute before sending another email."
        else:
            try:
                send_verification_email(self.lead)
                request.session["lead_email_message"] = "A new verification email was sent."
            except Exception:
                logger.exception("Unable to resend enquiry verification email")
                request.session["lead_email_message"] = "The email could not be sent. Please try again."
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
            response = render(request, "leads/website_enquiry_received.html", {"verified": True})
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
        context["phone_verified"] = self.request.session.pop(
            "lead_enquiry_phone_verified", False
        )
        return context


class LeadStatusUpdateView(LoginRequiredMixin, FormView):
    template_name = "leads/lead_detail.html"
    form_class = LeadStatusForm

    def dispatch(self, request, *args, **kwargs):
        self.lead = get_accessible_lead(request.user, kwargs["pk"])
        return super().dispatch(request, *args, **kwargs)

    def get_initial(self):
        initial = super().get_initial()
        initial["status"] = self.lead.status
        return initial

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["lead"] = self.lead
        context["status_form"] = context.get("form")
        context["interaction_form"] = LeadInteractionForm()
        context["interactions"] = self.lead.interactions.select_related("created_by").order_by("-interaction_date")
        context["status_history"] = self.lead.status_history.select_related("changed_by").order_by("-changed_at")
        return context

    def form_valid(self, form):
        try:
            change_lead_status(
                user=self.request.user,
                lead_id=self.lead.pk,
                new_status=form.cleaned_data["status"],
                reason=form.cleaned_data["reason"],
            )
        except ValidationError as error:
            form.add_error(None, error)
            return self.form_invalid(form)
        return super().form_valid(form)

    def get_success_url(self):
        return reverse("leads:lead_detail", kwargs={"pk": self.lead.pk})
