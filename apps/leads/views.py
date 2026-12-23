from datetime import date
import hashlib
import logging
from django.conf import settings
from django.contrib import messages
from django.core.cache import cache
from django.db import transaction
from django.db.models import F, Min, Q
from django.db.models import Max
from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.views.generic import ListView, DetailView, FormView, DeleteView
from dynamic_preferences.registries import global_preferences_registry
from apps.bookings.services.manual_advance import quote_for_payment_request
from apps.trips.price_selectors import current_standard_prices
from apps.trips.models import Trip
from apps.leads.models import Contact, Lead, EnquiryLink
from apps.leads.permissions import get_accessible_leads, get_accessible_lead
from apps.leads.selectors import enquiry_schedules_for_trip, get_enquiry_departure_schedules
from django.core.exceptions import ValidationError
from django.urls import reverse, reverse_lazy
from django.shortcuts import redirect
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views import View
from django.views.decorators.cache import never_cache
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.decorators import method_decorator
from apps.leads.email_verification import email_fingerprint, send_verification_email
from apps.leads.forms import (
    EnquiryLinkForm,
    LeadInteractionForm,
    PublicEnquiryWizardForm,
    ManualAdvanceForm,
    LeadReassignmentForm,
    LeadOfferForm,
    LeadStatusForm,
    LeadPhoneChangeForm,
)
from apps.leads.services import (
    change_contact_phone,
    create_website_enquiry,
    record_lead_interaction,
    change_lead_status,
    update_lead,
    configure_lead_offer,
)
from apps.leads.permissions import is_crm_admin
from django.core import signing

from apps.leads.payment_views import PaymentRequestView, ConfirmManualAdvanceView, accept_saved_drawer
from apps.leads.verification_views import (
    EnquiryEmailWaitingView, EnquiryEmailStatusView, EnquiryEmailConfirmView,
    EnquiryPhoneVerificationView, EnquiryPhoneUpdateView, PublicEnquirySuccessView,
)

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
    form_class = PublicEnquiryWizardForm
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

    def get_selected_trip(self):
        link = self.get_attribution()
        if link:
            return link.trip
        trip_value = self.request.GET.get("trip", "")
        if not trip_value:
            return None
        try:
            lookup = {"pk": trip_value} if trip_value.isdigit() else {"slug": trip_value}
            return Trip.objects.filter(**lookup, status="published").first()
        except (TypeError, ValueError, ValidationError):
            return None

    def get(self, request, *args, **kwargs):
        # Keep previously shared numeric links working and preserve campaign parameters.
        if request.GET.get("trip", "").isdigit() and "ref" not in request.GET:
            trip = self.get_selected_trip()
            if trip and not trip.slug.isdigit():
                query = request.GET.copy()
                query["trip"] = trip.slug
                return redirect(reverse("leads:website_enquiry", query=query))
        return super().get(request, *args, **kwargs)

    def get_initial(self):
        initial = super().get_initial()
        selected_trip = self.get_selected_trip()
        initial["trip"] = selected_trip.pk if selected_trip else None
        schedule_id = self.request.GET.get("preferred_schedule", "")
        if selected_trip and schedule_id.isdigit():
            schedule = enquiry_schedules_for_trip(selected_trip.pk).filter(pk=schedule_id).first()
            if schedule:
                initial.update({
                    "joining_point": schedule.joining_point,
                    "preferred_departure_month": schedule.start_date.strftime("%Y-%m"),
                    "preferred_schedule": schedule.pk,
                    "scheduled_departure": schedule.pk,
                })
        return initial

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs["lock_trip"] = self.get_attribution() is not None
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["departure_schedules"] = get_enquiry_departure_schedules()
        context["light_navigation"] = True
        link = self.get_attribution()
        context["trip_locked"] = link is not None
        context["locked_trip"] = link.trip if link else None
        context["wizard_step"] = 2 if self.get_selected_trip() else 1
        selected_trip = self.get_selected_trip()
        referrer = self.request.META.get("HTTP_REFERER", "")
        if not url_has_allowed_host_and_scheme(
            referrer, allowed_hosts={self.request.get_host()}, require_https=self.request.is_secure(),
        ):
            referrer = ""
        context["enquiry_back_url"] = referrer or (
            reverse("trips:trip_detail", args=[selected_trip.slug]) if selected_trip else reverse("home")
        )
        context["back_to_referrer"] = selected_trip is not None and not link
        form = context["form"]
        if form.is_bound and isinstance(form, PublicEnquiryWizardForm):
            if form.errors.keys() & {"trip"}:
                context["wizard_step"] = 2 if link else 1
            elif form.errors.keys() & {"travel_timing", "scheduled_departure", "travel_date", "travel_month", "group_size",
                                       "joining_point", "preferred_departure_month", "preferred_schedule"}:
                context["wizard_step"] = 2
            else:
                context["wizard_step"] = 3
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
        try:
            lead = create_website_enquiry(
                data=data, link=link, callback_contact_id=self.request.session.get("new_callback_contact"),
            )
        except ValidationError as error:
            if hasattr(error, "error_dict"):
                for field, errors in error.error_dict.items():
                    form.add_error(field if field in form.fields else None, errors)
            else:
                form.add_error(None, error)
            return self.form_invalid(form)
        contact = lead.contact
        submitted_email = data["email"]
        fingerprint = email_fingerprint(submitted_email)
        self.request.session[WEBSITE_ENQUIRY_SESSION_KEY] = lead.pk
        self.request.session[WEBSITE_ENQUIRY_EMAIL_KEY] = submitted_email
        self.request.session[WEBSITE_ENQUIRY_EMAIL_FINGERPRINT_KEY] = fingerprint
        # Do not send mail to a prior contact's address when the submission differs.
        email_key = f"enquiry-mail:{lead.pk}:{fingerprint}"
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
        verified_trip_id = Lead.objects.filter(
            pk=lead_id,
            email_verified=True,
            verified_email=F("contact__email"),
        ).exclude(verified_email="").values_list("trip_id", flat=True).first()
        verified = verified_trip_id is not None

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

        from apps.trips.itinerary_views import verified_itinerary_lead
        itinerary_lead = verified_itinerary_lead(request, trip_id=verified_trip_id) if verified else None
        itinerary_download_url = ""
        if itinerary_lead:
            from apps.trips.itinerary_views import itinerary_download_links
            fallback_url, direct_url = itinerary_download_links(itinerary_lead)
            itinerary_download_url = direct_url or fallback_url
        return render(request, "leads/website_enquiry_received.html", {
            "itinerary_trip": itinerary_lead.trip if itinerary_lead else None,
            "itinerary_download_url": itinerary_download_url,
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
    model = Contact
    template_name = "leads/lead_list.html"
    context_object_name = "contacts"
    paginate_by = 25

    def get_active_tab(self):
        tab = self.request.GET.get("tab")
        if tab in ("due", "today"):
            return "due"
        return tab if tab in ("unassigned", "new_today") else "all"

    def get_filtered_leads(self):
        queryset = get_accessible_leads(self.request.user).select_related(
            "contact", "trip", "campaign", "assigned_to", "preferred_schedule"
        )

        search = self.request.GET.get("q", "").strip()
        status = self.request.GET.get("status", "").strip()
        trip_id = self.request.GET.get("trip", "").strip()
        month = self.request.GET.get("month", "").strip()

        tab = self.get_active_tab()
        if tab == "due":
            queryset = queryset.filter(next_follow_up_date__lte=timezone.localdate())
        elif tab == "new_today":
            queryset = queryset.filter(created__date=timezone.localdate())
        elif tab == "unassigned":
            queryset = queryset.filter(assigned_to__isnull=True)

        source = self.request.GET.get("source")
        if source in dict(Lead._meta.get_field("source").choices):
            queryset = queryset.filter(source=source)
        created = self.request.GET.get("created")
        if created:
            try:
                queryset = queryset.filter(created__date=date.fromisoformat(created))
            except ValueError:
                pass

        follow_up = self.request.GET.get("follow_up")
        if follow_up:
            try:
                follow_up_date = date.fromisoformat(follow_up)
            except ValueError:
                pass
            else:
                queryset = queryset.filter(next_follow_up_date=follow_up_date)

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

        if tab == "due":
            return queryset.order_by("next_follow_up_date", "-created", "-pk")
        return queryset.order_by("-created", "-pk")

    def get_queryset(self):
        matching_lead_ids = self.get_filtered_leads().order_by().values("pk")
        if self.get_active_tab() == "due":
            return (
                Contact.objects.filter(leads__in=matching_lead_ids)
                .annotate(earliest_due=Min("leads__next_follow_up_date"))
                .order_by("earliest_due", "full_name", "pk")
            )
        return (
            Contact.objects.filter(leads__in=matching_lead_ids)
            .annotate(last_enquiry=Max("leads__created"))
            .distinct()
            .order_by("-last_enquiry", "full_name", "pk")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        contacts = context["contacts"]
        contact_ids = [contact.pk for contact in contacts]
        leads_by_contact = {contact_id: [] for contact_id in contact_ids}
        for lead in self.get_filtered_leads().filter(contact_id__in=contact_ids):
            if lead.next_follow_up_date:
                lead.days_until_follow_up = (lead.next_follow_up_date - today).days
                lead.days_overdue = max(0, -lead.days_until_follow_up)
            leads_by_contact[lead.contact_id].append(lead)
        for contact in contacts:
            contact.visible_leads = leads_by_contact[contact.pk]
        context["contact_groups"] = contacts
        # Keep a flat list in context for existing extensions that consume it.
        context["leads"] = [lead for contact in contacts for lead in contact.visible_leads]
        context["active_tab"] = self.get_active_tab()
        context["follow_up"] = self.request.GET.get("follow_up", "")
        context["can_manage_lead"] = is_crm_admin(self.request.user)
        context["search_query"] = self.request.GET.get("q", "")
        context["selected_source"] = self.request.GET.get("source", "")
        context["source_choices"] = Lead._meta.get_field("source").choices
        context["created_date"] = self.request.GET.get("created", "")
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
        context["phone_is_verified"] = bool(
            self.object.phone_verified
            and self.object.verified_phone_number == self.object.contact.phone_number
        )
        context["email_is_verified"] = bool(
            self.object.contact.email
            and self.object.email_verified
            and self.object.verified_email == self.object.contact.email
        )
        context["can_verify_phone"] = (
            context["can_manage_lead"]
            and not context["phone_is_verified"]
        )
        context["can_verify_email"] = (
            context["can_manage_lead"]
            and bool(self.object.contact.email)
            and not context["email_is_verified"]
        )
        context["can_resend_email"] = (
            self.request.user.is_staff
            and bool(self.object.contact.email)
            and not (
                self.object.email_verified
                and self.object.verified_email == self.object.contact.email
            )
        )
        context["can_manage_offer"] = (
            context["can_manage_lead"]
            and self.object.trip_id is not None
        )
        context["interaction_form"] = LeadInteractionForm()
        context["status_form"] = LeadStatusForm(initial={"status": self.object.status})
        if self.request.user.is_staff:
            offer = self.object.offers.select_related("pricing__schedule_package").first()
            if offer and offer.pricing.schedule_package.trip_schedule_id == self.object.preferred_schedule_id:
                context["agreed_offer"] = offer
            context["manual_advance_form"] = ManualAdvanceForm(lead=self.object)
            if (quote := quote_for_payment_request(self.object)) is not None:
                token = signing.dumps(
                    {"lead": self.object.pk, "schedule": self.object.preferred_schedule_id, "group": self.object.group_size, "offer": quote["offer_id"]},
                    salt="leads.manual-payment",
                    compress=True,
                )
                context["payment_page_url"] = self.request.build_absolute_uri(
                    reverse("leads:payment_request", kwargs={"token": token})
                )
        context["interactions"] = self.object.interactions.select_related("created_by").order_by("-interaction_date")
        context["lead_bookings"] = self.object.bookings.prefetch_related("payments").order_by("-created")
        context["other_leads"] = (
            get_accessible_leads(self.request.user)
            .filter(contact_id=self.object.contact_id)
            .exclude(pk=self.object.pk)
            .select_related("trip")
            .order_by("-created")
        )
        return context


class LeadContactVerificationView(LoginRequiredMixin, View):
    """Allow CRM admins to manually verify a lead's current contact details."""

    def post(self, request, pk):
        if not is_crm_admin(request.user):
            raise Http404

        lead = get_accessible_lead(request.user, pk)
        contact_type = request.POST.get("contact_type")

        if contact_type == "phone":
            phone_number = lead.contact.phone_number
            if lead.phone_verified and lead.verified_phone_number == phone_number:
                messages.info(request, "This phone number is already verified.")
            else:
                lead.phone_verified = True
                lead.verified_phone_number = phone_number
                lead.modified_by = request.user
                lead.save(
                    update_fields=[
                        "phone_verified",
                        "verified_phone_number",
                        "modified_by",
                        "modified",
                    ]
                )
                messages.success(request, "Phone number marked as verified.")
        elif contact_type == "email":
            email = lead.contact.email
            if not email:
                messages.error(request, "Add an email address before verifying it.")
            elif lead.email_verified and lead.verified_email == email:
                messages.info(request, "This email address is already verified.")
            else:
                lead.email_verified = True
                lead.verified_email = email
                lead.email_verification_token = ""
                lead.modified_by = request.user
                lead.save(
                    update_fields=[
                        "email_verified",
                        "verified_email",
                        "email_verification_token",
                        "modified_by",
                        "modified",
                    ]
                )
                messages.success(request, "Email address marked as verified.")
        else:
            messages.error(request, "Choose a valid contact detail to verify.")

        return redirect("leads:lead_detail", pk=lead.pk)


class LeadPhoneChangeView(LoginRequiredMixin, View):
    template_name = "leads/drawers/change_phone.html"

    def get(self, request, pk):
        if not is_crm_admin(request.user):
            raise Http404
        lead = get_accessible_lead(request.user, pk)
        return render(request, self.template_name, {"lead": lead, "form": LeadPhoneChangeForm()})

    def post(self, request, pk):
        if not is_crm_admin(request.user):
            raise Http404
        lead = get_accessible_lead(request.user, pk)
        form = LeadPhoneChangeForm(request.POST)
        if form.is_valid():
            try:
                lead = change_contact_phone(user=request.user, lead_id=pk, **form.cleaned_data)
            except ValidationError as error:
                form.add_error(None, error)
            else:
                return accept_saved_drawer(render(request, self.template_name, {
                    "lead": lead, "saved": True,
                }))
        return render(request, self.template_name, {"lead": lead, "form": form}, status=400)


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

    def render_offer_form(self, request, form, status=200):
        return render(request, self.template_name, {
            "lead": self.lead,
            "form": form,
            "published_prices": current_standard_prices().filter(
                schedule_package__trip_schedule__trip=self.lead.trip,
                schedule_package__trip_schedule__status__in=["published", "active"],
                schedule_package__trip_schedule__start_date__gte=timezone.localdate(),
            ).select_related("schedule_package__trip_schedule", "schedule_package__package").order_by(
                "schedule_package__trip_schedule__start_date", "schedule_package__package__name"
            ),
            "offer_history": self.lead.offers.select_related(
                "created_by", "pricing__schedule_package__trip_schedule", "pricing__schedule_package__package"
            ),
        }, status=status)

    def get(self, request, pk):
        if not is_crm_admin(request.user):
            raise Http404
        return self.render_offer_form(request, LeadOfferForm(lead=self.lead))

    def post(self, request, pk):
        if not is_crm_admin(request.user):
            raise Http404
        form = LeadOfferForm(request.POST, lead=self.lead)
        if form.is_valid():
            try:
                lead = configure_lead_offer(user=request.user, lead_id=pk, **form.cleaned_data)
                return accept_saved_drawer(render(request, self.template_name, {"lead": lead, "saved": True}))
            except ValidationError as error:
                form.add_error(None, error)
        return self.render_offer_form(request, form, status=400)


class LeadTransactionsDrawerView(LeadDrawerView):
    def get(self, request, pk):
        from django.db import connection
        from django.db.models import BooleanField, Exists, OuterRef, Prefetch, Value
        from apps.bookings.models import Payment, PaymentProof
        from apps.bookings.enums import BookingStatus, RefundStatus
        from apps.bookings.services.payment import SETTLED_PAYMENT_STATUSES

        # History must remain available while the payment proof migration is
        # being rolled out alongside the application.
        proof_table = PaymentProof._meta.db_table
        if proof_table in connection.introspection.table_names():
            has_proof = Exists(PaymentProof.objects.filter(payment_id=OuterRef("pk")))
        else:
            has_proof = Value(False, output_field=BooleanField())
        payments = Payment.objects.annotate(has_proof=has_proof)
        bookings = self.lead.bookings.prefetch_related(
            Prefetch("payments", queryset=payments), "refunds"
        ).order_by("-created")
        for booking in bookings:
            booking.amount_paid = sum(
                payment.amount for payment in booking.payments.all()
                if payment.status in SETTLED_PAYMENT_STATUSES
            )
            booking.amount_refunded = sum(
                refund.amount for refund in booking.refunds.all()
                if refund.status == RefundStatus.COMPLETED
            )
            # Refunds do not reopen the original payment obligation.
            booking.unpaid_amount = (
                0 if booking.status == BookingStatus.CANCELLED
                else max(0, booking.final_amount - booking.amount_paid)
            )
        return render(request, "leads/drawers/transactions.html", {"lead": self.lead, "bookings": bookings})


class LeadShareTripDrawerView(LeadDrawerView):
    def get(self, request, pk):
        if not self.lead.trip_id:
            raise Http404
        link = EnquiryLink.objects.filter(
            trip=self.lead.trip,
            created_by=request.user,
            campaign_name="",
            reference_name="",
        ).order_by("-created").first()
        if link is None:
            link = EnquiryLink.objects.create(
                trip=self.lead.trip,
                created_by=request.user,
            )
        path = reverse("leads:website_enquiry") + f"?ref={link.token}"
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



class LeadNotesDrawerView(LeadDrawerView):
    def get(self, request, pk):
        return render(request, "leads/drawers/notes.html", {"lead": self.lead})

    def post(self, request, pk):
        notes = request.POST.get("notes", "").strip()
        self.lead.notes = notes
        self.lead.modified_by = request.user
        self.lead.save(update_fields=["notes", "modified_by", "modified"])
        return accept_saved_drawer(render(request, "leads/drawers/notes.html", {"lead": self.lead, "saved": True}))


class LeadInteractionHistoryDrawerView(LeadDrawerView):
    def get(self, request, pk):
        interactions = self.lead.interactions.select_related("created_by").order_by("-interaction_date")
        return render(request, "leads/drawers/interaction_history.html", {
            "lead": self.lead,
            "interactions": interactions,
        })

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
