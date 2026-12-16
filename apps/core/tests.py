from datetime import datetime, timedelta, timezone as dt_timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.test import TestCase

from django.urls import reverse
from django.utils import timezone
from dynamic_preferences.registries import global_preferences_registry

from apps.bookings.enums import TripScheduleStatus
from apps.bookings.models import TripSchedule
from apps.trips.enums import TripStatus
from apps.trips.models.destination import Destination
from apps.trips.models.trip import Trip, TripCategory


class EventVisibilityTests(TestCase):
    def setUp(self):
        self.preferences = global_preferences_registry.manager()
        self.preferences["website__hide_empty_events"] = True
        self.addCleanup(self.reset_preference)
        self.category, _ = TripCategory.objects.update_or_create(
            slug="events", defaults={"name": "Events", "image": "trip_categories/custom.webp"}
        )

    def reset_preference(self):
        self.preferences["website__hide_empty_events"] = True

    def check_visibility(self, visible):
        response = self.client.get(reverse("home"))
        for key in ("carousel_categories", "carousel_slides"):
            items = [c for c in response.context[key] if c.slug == "events"]
            self.assertEqual(len(items), int(visible))
            if visible:
                self.assertEqual(items[0].carousel_url, reverse("events"))
                self.assertEqual(items[0].carousel_image_url, self.category.image.url)
        self.assertEqual(any(i["label"] == "Events" for i in response.context["public_menu"]), visible)

    def test_empty_preference(self):
        self.check_visibility(False)
        self.preferences["website__hide_empty_events"] = False
        self.check_visibility(False)

    def test_disabled_hides_active_event_but_keeps_weekend_trip(self):
        destination = Destination.objects.create(
            name="Ganga", slug="haridwar-rishikesh", country="India"
        )
        for slug, is_event in [("festival", True), ("weekend", False)]:
            Trip.objects.create(
                name=slug, slug=slug, destination=destination, duration_days=2,
                is_event=is_event, status=TripStatus.PUBLISHED,
            )
        self.check_visibility(True)
        self.preferences["website__hide_empty_events"] = False
        self.check_visibility(False)
        response = self.client.get(reverse("home"))
        self.assertNotContains(response, "festival")
        self.assertNotContains(response, reverse("events"))
        self.assertContains(response, "weekend")

    def test_event_opens_hero_without_reordering_gallery(self):
        destination = Destination.objects.create(name="Test", slug="test", country="India")
        trek = TripCategory.objects.create(name="Treks", slug="treks")
        for category in (trek, self.category):
            Trip.objects.create(
                name=category.name, slug=category.slug, category=category,
                destination=destination, duration_days=2, status=TripStatus.PUBLISHED,
                is_event=category == self.category,
            )
        response = self.client.get(reverse("home"))
        self.assertEqual(response.context["carousel_categories"], [trek, self.category])
        self.assertEqual(response.context["carousel_slides"], [self.category, trek])
        self.assertContains(response, '<h1 class="hero-title">Events</h1>')
        self.assertContains(response, f"background-image: url('{self.category.image.url}')")
        self.preferences["website__hide_empty_events"] = False
        response = self.client.get(reverse("home"))
        self.assertContains(response, '<h1 class="hero-title">Treks</h1>')

    def test_public_dates(self):
        trip = Trip.objects.create(name="Festival", slug="festival", duration_days=2,
            destination=Destination.objects.create(name="Test", slug="test", country="India"),
            is_event=True)
        self.check_visibility(False)
        trip.status = TripStatus.PUBLISHED
        trip.save()
        self.check_visibility(True)
        today = timezone.localdate()
        schedule = TripSchedule.objects.create(trip=trip, status=TripScheduleStatus.PUBLISHED,
            start_date=today-timedelta(days=2), end_date=today-timedelta(days=1))
        self.check_visibility(False)
        schedule.end_date = today
        schedule.save()
        self.check_visibility(True)


class TrekCollectionTests(TestCase):
    def test_collection_is_independent_of_featured_status(self):
        category = TripCategory.objects.create(name="Trekking Adventures", slug="custom-treks")
        destination = Destination.objects.create(name="Manali", slug="manali", country="India")
        for name, featured, event, status in [
            ("draft-trek", False, False, TripStatus.DRAFT),
            ("festival", False, True, TripStatus.PUBLISHED),
            ("regular-trek", False, False, TripStatus.PUBLISHED),
            ("featured-trek", True, False, TripStatus.PUBLISHED),
            ("summit-trek", True, False, TripStatus.PUBLISHED),
        ]:
            Trip.objects.create(name=name, slug=name, category=category, destination=destination,
                                duration_days=3, is_featured=featured, is_event=event, status=status)
        response = self.client.get(reverse("home"))
        self.assertContains(response, "?category=custom-treks")
        self.assertEqual([t.slug for t in response.context["treks"]], ["featured-trek", "regular-trek", "summit-trek"])
        self.assertEqual([t.slug for t in response.context["featured_trips"]], ["summit-trek", "featured-trek"])
        html = response.content.decode()
        self.assertLess(html.index('id="trek-collection"'), html.index('id="featured-trips"'))
        Trip.objects.filter(is_event=False).update(status=TripStatus.DRAFT)
        self.assertNotContains(self.client.get(reverse("home")), 'id="trek-collection"')


class DashboardLeadTests(TestCase):
    def test_counts_visible_enquiries_including_today_and_overdue(self):
        from apps.users.models import CustomUser
        from apps.leads.models import Contact, Lead

        staff = CustomUser.objects.create_user(phone_number="9876543210", is_staff=True)
        self.client.force_login(staff)
        url = reverse("dashboard")
        self.assertEqual(self.client.get(url).context["lead_counts"], {"total": 0, "due": 0, "new_today": 0, "unassigned": 0})
        contact = Contact.objects.create(full_name="Visitor", phone_number="9876501234")
        today = timezone.localdate(timezone=ZoneInfo("Asia/Kolkata"))
        for days in (-1, 0, 1, None):
            Lead.objects.create(
                contact=contact, assigned_to=staff, source="HOMEPAGE_POPUP",
                next_follow_up_date=today + timedelta(days=days) if days is not None else None,
            )
        other = CustomUser.objects.create_user(phone_number="9876543211", is_staff=True)
        Lead.objects.create(contact=contact, assigned_to=other, source="HOMEPAGE_POPUP", next_follow_up_date=today)
        unassigned = Lead.objects.create(contact=contact, source="HOMEPAGE_POPUP")
        Lead.objects.filter(pk=unassigned.pk).update(created=timezone.now() - timedelta(days=1))
        response = self.client.get(url)
        self.assertEqual(response.context["lead_counts"], {"total": 5, "due": 2, "new_today": 4, "unassigned": 1})
        for tab, count in [("new_today", 4), ("unassigned", 1)]:
            link = reverse("leads:lead_list") + "?tab=" + tab
            self.assertContains(response, f'href="{link}"')
            self.assertEqual(len(self.client.get(link).context["leads"]), count)
        self.assertContains(response, 'href="' + reverse("leads:lead_list") + '?tab=due"')
        self.assertContains(response, "<strong>4</strong>")
        self.assertContains(response, "<strong>2</strong>")

    @patch("django.utils.timezone.now", return_value=datetime(2026, 12, 16, 18, 31, tzinfo=dt_timezone.utc))
    def test_ist_midnight(self, now):
        from apps.users.models import CustomUser
        from apps.leads.models import Contact, Lead

        self.client.force_login(CustomUser.objects.create_user(phone_number="9876543210", is_staff=True))
        contact = Contact.objects.create(full_name="Visitor", phone_number="9876501234")
        midnight = now.return_value - timedelta(minutes=1)
        for seconds in (-1, 0):
            lead = Lead.objects.create(contact=contact, source="HOMEPAGE_POPUP",
                                       next_follow_up_date=(midnight + timedelta(days=1)).date())
            Lead.objects.filter(pk=lead.pk).update(created=midnight + timedelta(seconds=seconds))
        counts = self.client.get(reverse("dashboard")).context["lead_counts"]
        self.assertEqual((counts["new_today"], counts["due"]), (1, 2))
        listing = reverse("leads:lead_list")
        self.assertEqual(self.client.get(listing, {"tab": "new_today"}).context["leads"], [lead])
        self.assertEqual(len(self.client.get(listing, {"tab": "due"}).context["leads"]), 2)


class DashboardOverviewTests(TestCase):
    def setUp(self):
        from apps.users.models import CustomUser
        from apps.leads.models import Contact, Lead

        staff = CustomUser.objects.create_user(phone_number="9876543210", is_staff=True)
        self.client.force_login(staff)
        self.today = timezone.localdate(timezone=ZoneInfo("Asia/Kolkata"))
        contact = Contact.objects.create(full_name="Visitor", phone_number="9876501234")
        trek = Trip.objects.create(
            name="Test trek", slug="test-trek", duration_days=4,
            destination=Destination.objects.create(name="Valley", slug="test-valley", country="India"),
            category=TripCategory.objects.create(name="Trekking Adventures", slug="test-treks"),
        )
        self.lead = Lead.objects.create(contact=contact, trip=trek, assigned_to=staff,
                                        source="WEBSITE", next_follow_up_date=self.today)
        self.older = Lead.objects.create(contact=contact, trip=trek, assigned_to=staff,
                                         source="INSTAGRAM", status="CONVERTED")
        Lead.objects.filter(pk=self.older.pk).update(created=timezone.now() - timedelta(days=12))
        # Unassigned non-website leads are outside this staff member's scope.
        Lead.objects.create(contact=contact, trip=trek, source="GOOGLE", next_follow_up_date=self.today)
        self.url = reverse("dashboard")

    def test_summary_and_filters(self):
        page = self.client.get(self.url)
        data = page.context
        self.assertEqual(data["conversion"], 50)
        self.assertEqual(data["converted"], 1)
        self.assertEqual([row["amount"] for row in data["treks"]], [2])
        self.assertEqual({row["label"] for row in data["sources"]}, {"Website", "Instagram"})
        self.assertEqual(list(data["recent"]), [self.lead, self.older])
        self.assertEqual(list(data["followups"]), [self.lead])
        for days, total in [(7, 1), (30, 2)]:
            points = self.client.get(self.url, {"days": days}).context["trend"]["points"]
            self.assertEqual(len(points), days)
            self.assertEqual(points[-1]["day"], self.today)
            self.assertEqual(sum(p["amount"] for p in points), total)
        for query, leads in [
            ("created=" + self.today.isoformat(), [self.lead]),
            ("status=CONVERTED", [self.older]),
            ("source=INSTAGRAM", [self.older]),
            (f"trip={self.lead.trip_id}", [self.lead, self.older]),
        ]:
            url = reverse("leads:lead_list") + "?" + query
            self.assertContains(page, f'href="{url}"')
            self.assertEqual(self.client.get(url).context["leads"], leads)

    def test_followup_actions_and_save(self):
        page = self.client.get(self.url)
        drawer = reverse("leads:lead_interaction_drawer", args=[self.lead.pk])
        for target in (drawer, "tel:+919876501234", "https://wa.me/919876501234",
                       reverse("leads:lead_detail", args=[self.lead.pk])):
            self.assertContains(page, f'href="{target}"')
        self.assertEqual(self.client.get(drawer).status_code, 200)
        result = self.client.post(drawer, {
            "interaction_date": self.today.isoformat() + "T10:00",
            "channel": "PHONE", "interaction_type": "FOLLOW_UP",
            "contact_result": "CONNECTED", "summary": "Discussed departure dates",
            "next_follow_up_date": (self.today + timedelta(days=2)).isoformat(),
        })
        self.assertEqual(result.status_code, 200)
        self.assertIn("X-Up-Accept-Layer", result)
        self.assertEqual(self.client.get(self.url).context["lead_counts"]["due"], 0)
