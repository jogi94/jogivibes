from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.bookings.enums import PaymentStatus, TripScheduleStatus
from apps.bookings.models import Booking, CapacityPool, Payment, TripSchedule
from apps.bookings.services.availability import get_schedule_availability
from apps.bookings.services.create_booking import CapacityError
from apps.bookings.services.manual_advance import confirm_manual_advance
from apps.leads.forms import ManualAdvanceForm
from apps.leads.models import Contact, Lead
from apps.trips.models import Destination, Package, Pricing, SchedulePackage, Trip
from apps.users.models import CustomUser


@override_settings(STORAGES={"default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
                             "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class ManualAdvanceTests(TestCase):
    def setUp(self):
        self.staff = CustomUser.objects.create_user("9876500000", username="staff", is_staff=True, is_superuser=True)
        dest = Destination.objects.create(name="Nepal", slug="nepal", country="Nepal")
        self.trip = Trip.objects.create(name="Annapurna Base Camp", slug="abc", destination=dest, duration_days=6)
        pool = CapacityPool.objects.create(trip=self.trip, name="Group", capacity=10)
        day = timezone.localdate() + timedelta(days=30)
        self.schedule = TripSchedule.objects.create(trip=self.trip, capacity_pool=pool, joining_point="Pokhara", start_date=day, end_date=day + timedelta(days=6), status=TripScheduleStatus.PUBLISHED)
        self.other = TripSchedule.objects.create(trip=self.trip, capacity_pool=pool, joining_point="Delhi", start_date=day, end_date=day + timedelta(days=6), status=TripScheduleStatus.PUBLISHED)
        package = Package.objects.create(trip=self.trip, name="Trek", slug="trek")
        package_for_schedule = SchedulePackage.objects.create(trip_schedule=self.schedule, package=package)
        self.pricing = Pricing.objects.create(schedule_package=package_for_schedule, amount=Decimal("22000"), currency="INR", effective_from=timezone.now()-timedelta(days=1))
        other_package = SchedulePackage.objects.create(trip_schedule=self.other, package=package)
        Pricing.objects.create(schedule_package=other_package, amount=Decimal("30000"), currency="INR", effective_from=timezone.now()-timedelta(days=1))
        self.lead = self.new_lead("9876543210", self.schedule, 7)

    def new_lead(self, phone, schedule, quantity):
        contact = Contact.objects.create(full_name="Traveller", phone_number=phone, email="traveller@example.com")
        return Lead.objects.create(contact=contact, trip=self.trip, preferred_schedule=schedule, group_size=quantity)

    def confirm(self, lead, amount, tx):
        return confirm_manual_advance(user=self.staff, lead_id=lead.pk, pricing=self.pricing, amount=amount, transaction_id=tx)

    def test_revised_offer_invalidates_previous_payment_link(self):
        self.trip.status = "published"
        self.trip.save()
        self.client.force_login(self.staff)
        url = reverse("leads:lead_offer", args=[self.lead.pk])
        payment = reverse("leads:confirm_manual_advance", args=[self.lead.pk])
        data = dict(schedule=self.schedule.pk, package=self.pricing.schedule_package.package_id,
                    amount="20000", reason="Group discount")
        self.assertEqual(self.client.post(url, data).status_code, 200)
        link = self.client.get(payment).context["payment_page_url"]
        self.assertContains(self.client.get(link), "42000.00")
        self.assertContains(self.client.get(url), "Group discount")
        self.assertEqual(self.client.post(url, dict(data, amount="", reason="")).status_code, 200)
        self.assertEqual(self.client.get(link).status_code, 404)
        self.assertEqual(list(self.lead.offers.values_list("amount", flat=True)), [22000, 20000])

    def test_staff_cannot_negotiate_price(self):
        from django.core.exceptions import PermissionDenied
        from apps.leads.services import configure_lead_offer
        self.staff.is_superuser = False
        with self.assertRaises(PermissionDenied):
            configure_lead_offer(user=self.staff, lead_id=self.lead.pk, schedule=self.schedule,
                                 package=self.pricing.schedule_package.package, amount=20000, reason="Group")
        self.assertFalse(self.lead.offers.exists())

    def test_revised_price_shows_minimum_and_shortfall(self):
        lead = self.new_lead("9876543211", self.other, 1)
        self.client.force_login(self.staff)
        offer_url = reverse("leads:lead_offer", args=[lead.pk])
        for amount in ("26000", "27000"):
            response = self.client.post(offer_url, dict(schedule=self.other.pk,
                package=self.pricing.schedule_package.package_id, amount=amount, reason="Negotiated"))
            self.assertEqual(response.status_code, 200)
        url = reverse("leads:confirm_manual_advance", args=[lead.pk])
        self.assertContains(self.client.get(url), "₹8,100")
        data = dict(pricing=lead.offers.first().pricing_id, transaction_id="TEST-27", verified="on")
        for amount, warning in [("7800", "₹300.00 short"), ("27001", "cannot exceed")]:
            response = self.client.post(url, dict(data, amount=amount))
            self.assertContains(response, warning, status_code=400)
            self.assertContains(response, 'role="alert" style="color: #b42318', status_code=400)
            self.assertFalse(lead.bookings.exists())
        self.assertContains(self.client.post(url, dict(data, amount="8100")), "Payment recorded")

    def test_history_shows_remaining_agreed_balance(self):
        from apps.bookings.services.payment import create_payment, mark_payment_paid
        from apps.bookings.enums import PaymentMethod, PaymentProvider
        lead = self.new_lead("9876543211", self.other, 1)
        self.client.force_login(self.staff)
        self.client.post(reverse("leads:lead_offer", args=[lead.pk]), dict(
            schedule=self.other.pk, package=self.pricing.schedule_package.package_id,
            amount="26000", reason="Negotiated"))
        self.pricing = lead.offers.get().pricing
        booking = self.confirm(lead, "7800", "ADV-1")
        payment = create_payment(booking_id=booking.pk, amount=Decimal("18200"), currency="INR",
                                 method=PaymentMethod.UPI, provider=PaymentProvider.MANUAL,
                                 created_by=self.staff, provider_transaction_id="BAL-1")
        url = reverse("leads:lead_transactions", args=[lead.pk])
        history = self.client.get(url)
        self.assertContains(history, "₹26,000")
        self.assertContains(history, "₹7,800")
        self.assertContains(history, "Unpaid amount")
        self.assertContains(history, "₹18,200")
        mark_payment_paid(payment_id=payment.pk, processed_by=self.staff)
        self.assertContains(self.client.get(url), "Unpaid amount</dt><dd>₹0</dd>")

    def test_admin_discount_is_per_enquiry(self):
        from apps.bookings.services.manual_advance import quote_for_payment_request
        from apps.leads.forms import LeadOfferForm
        self.trip.status = "published"
        self.trip.save()
        data = dict(schedule=self.other.pk, package=self.pricing.schedule_package.package_id, amount="26000")
        self.assertIn("reason", LeadOfferForm(data, lead=self.lead).errors)
        data["reason"] = "Returning traveller"
        self.client.force_login(self.staff)
        url = reverse("leads:lead_offer", args=[self.lead.pk])
        self.assertContains(self.client.get(url), "₹30,000")
        response = self.client.post(url, data)
        self.assertContains(response, "Trip offer saved")
        self.lead.refresh_from_db()
        offer = self.lead.offers.get()
        self.assertEqual(offer.created_by, self.staff)
        self.assertEqual(offer.reason, data["reason"])
        self.assertEqual(offer.pricing.amount, 30000)
        detail = self.client.get(reverse("leads:lead_detail", args=[self.lead.pk]))
        self.assertContains(detail, "Agreed price <strong>₹26,000</strong> per traveller")
        self.assertContains(detail, "Published ₹30,000")
        self.assertEqual(quote_for_payment_request(self.lead)["advance"], 54600)
        other = self.new_lead("9876543211", self.other, 1)
        self.assertEqual(quote_for_payment_request(other)["total"], 30000)
        self.pricing = offer.pricing
        with self.assertRaises(ValidationError):
            self.confirm(self.lead, "54599", "LOW")
        booking = self.confirm(self.lead, "54600", "AGREED")
        self.assertEqual(booking.discount_amount, 28000)
        self.assertEqual(booking.final_amount, 182000)

    def test_payment_and_shared_capacity(self):
        booking = self.confirm(self.lead, "46200", "UPI-001")
        self.assertEqual(booking.payments.get().status, PaymentStatus.PAID)
        self.assertEqual(get_schedule_availability(self.other.pk).available_quantity, 3)
        self.assertEqual(booking.originating_lead, self.lead)
        self.lead.refresh_from_db()
        self.assertEqual(self.lead.status, "CONVERTED")
        self.assertEqual(self.lead.status_history.count(), 1)
        self.assertIn(self.pricing, list(ManualAdvanceForm(lead=self.lead).fields["pricing"].queryset))
        with self.assertRaises(ValidationError):
            self.confirm(self.lead, "46200", "UPI-002")
        self.assertEqual(Booking.objects.count(), 1)

    def test_insufficient_advance_does_not_create_booking(self):
        with self.assertRaises(ValidationError):
            self.confirm(self.lead, "46199", "UPI-003")
        self.assertFalse(Booking.objects.exists())

    def test_failed_capacity_check_does_not_record_payment(self):
        self.confirm(self.lead, "46200", "UPI-004")
        another = self.new_lead("9876543211", self.schedule, 4)
        with self.assertRaises(CapacityError):
            self.confirm(another, "26400", "UPI-005")
        self.assertEqual(Booking.objects.count(), 1)
        self.assertEqual(Payment.objects.count(), 1)

    def test_staff_can_confirm_from_lead_page(self):
        self.client.force_login(self.staff)
        url = reverse("leads:confirm_manual_advance", kwargs={"pk": self.lead.pk})
        response = self.client.post(url, {"pricing": self.pricing.pk, "amount": "46200", "transaction_id": "UI-001", "verified": "on"})
        self.assertContains(response, "Payment recorded and booking #")
        page = self.client.get(reverse("leads:lead_detail", kwargs={"pk": self.lead.pk}))
        self.assertContains(page, "Converted")
        history = self.client.get(reverse("leads:lead_transactions", kwargs={"pk": self.lead.pk}))
        self.assertContains(history, "UI-001")
        self.assertEqual(Booking.objects.count(), 1)

    def test_staff_cannot_confirm_without_verification_checkbox(self):
        self.client.force_login(self.staff)
        url = reverse("leads:confirm_manual_advance", kwargs={"pk": self.lead.pk})
        response = self.client.post(url, {"pricing": self.pricing.pk, "amount": "46200", "transaction_id": "UI-002"})
        self.assertEqual(response.status_code, 400)
        self.assertFalse(Booking.objects.exists())

    def test_duplicate_transaction_rolls_back_second_booking(self):
        self.confirm(self.lead, "46200", "UPI-DUPLICATE")
        another = self.new_lead("9876543212", self.schedule, 1)
        with self.assertRaises(ValidationError):
            self.confirm(another, "6600", "UPI-DUPLICATE")
        self.assertEqual(Booking.objects.count(), 1)
        self.assertEqual(Payment.objects.count(), 1)
        self.assertEqual(get_schedule_availability(self.other.pk).available_quantity, 3)
