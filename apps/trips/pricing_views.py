from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from apps.trips.enums import PricingType
from apps.trips.itinerary_views import require_staff
from apps.trips.models import Pricing, SchedulePackage, Trip


class StandardPriceForm(forms.Form):
    amount = forms.DecimalField(label="Price per traveller (INR)", min_value=0.01, max_digits=12, decimal_places=2)


@login_required
@permission_required("trips.change_trip", raise_exception=True)
@require_http_methods(["GET", "POST"])
def edit_prices(request, slug):
    require_staff(request.user)
    if not (request.user.has_perm("trips.add_pricing") or request.user.has_perm("trips.change_pricing")):
        raise PermissionDenied
    trip = get_object_or_404(Trip, slug=slug, is_event=False)
    packages = SchedulePackage.objects.filter(
        trip_schedule__trip=trip, package__trip=trip, is_available=True,
        retired_at__isnull=True, package__is_active=True, package__retired_at__isnull=True,
    ).select_related("trip_schedule", "package").order_by("trip_schedule__start_date", "package__name")
    now = timezone.now()

    def current_price(package):
        return Pricing.objects.filter(
            schedule_package=package, pricing_type=PricingType.STANDARD,
            is_active=True, retired_at__isnull=True, effective_from__lte=now,
        ).filter(Q(effective_until__isnull=True) | Q(effective_until__gt=now)).first()

    selected = None
    submitted_form = None
    if request.method == "POST":
        selected = get_object_or_404(packages, pk=request.POST.get("package_id"))
        submitted_form = StandardPriceForm(request.POST, prefix=f"price-{selected.pk}")
        if submitted_form.is_valid():
            try:
                with transaction.atomic():
                    SchedulePackage.objects.select_for_update().get(pk=selected.pk)
                    old = current_price(selected)
                    if old and old.currency != "INR":
                        raise PermissionDenied
                    permission = "trips.change_pricing" if old else "trips.add_pricing"
                    if not request.user.has_perm(permission):
                        raise PermissionDenied
                    effective = timezone.now()
                    if old:
                        old.is_active = False
                        old.retired_at = effective
                        old.modified_by = request.user
                        old.save(update_fields=["is_active", "retired_at", "modified_by", "modified"])
                    price = Pricing(
                        schedule_package=selected, pricing_type=PricingType.STANDARD,
                        amount=submitted_form.cleaned_data["amount"], currency="INR",
                        effective_from=effective, effective_until=old.effective_until if old else None,
                        created_by=request.user, modified_by=request.user,
                    )
                    price.full_clean()
                    price.save()
            except (ValidationError, IntegrityError):
                submitted_form.add_error(None, "Could not save this price. Check for overlapping price periods.")
            else:
                messages.success(request, "Price saved.")
                return redirect("trips:pricing_edit", slug=slug)

    rows = []
    for package in packages:
        price = current_price(package)
        form = submitted_form if selected and selected.pk == package.pk else StandardPriceForm(
            initial={"amount": price.amount if price and price.currency == "INR" else None},
            prefix=f"price-{package.pk}",
        )
        rows.append({"package": package, "price": price, "form": form,
                     "can_edit": request.user.has_perm("trips.change_pricing" if price else "trips.add_pricing")
                     and (not price or price.currency == "INR")})
    return render(request, "trips/pricing_edit.html", {"trip": trip, "rows": rows})
