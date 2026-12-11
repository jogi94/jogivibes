from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from apps.trips.forms import PackageItemForm
from apps.trips.itinerary_views import require_staff
from apps.trips.models import Package


@login_required
@permission_required("trips.change_trip", raise_exception=True)
@require_http_methods(["GET", "POST"])
@transaction.atomic
def edit_package_items(request, slug, package_pk):
    require_staff(request.user)
    packages = Package.objects.select_related("trip").filter(
        trip__slug=slug, trip__is_event=False, retired_at__isnull=True,
    )
    if request.method == "POST":
        packages = packages.select_for_update(of=("self",))
    package = get_object_or_404(packages, pk=package_pk)
    items = package.items.all()

    edit_id = None
    form = None
    if request.method == "POST":
        action = request.POST.get("action")
        if action not in {"save", "remove"}:
            return HttpResponseBadRequest("Invalid package item action.")
        try:
            edit_id = forms.IntegerField(
                required=False, min_value=1, max_value=2**63 - 1,
            ).clean(request.POST.get("item_id"))
        except ValidationError:
            return HttpResponseBadRequest("Invalid package item.")
        item = get_object_or_404(items, pk=edit_id) if edit_id is not None else None
        if action == "remove":
            if item is None:
                return HttpResponseBadRequest("Choose an item to remove.")
            item.delete()
            messages.success(request, "Package item removed.")
            return redirect("trips:package_items", slug=slug, package_pk=package.pk)

        prefix = f"item-{item.pk}" if item else "new"
        form = PackageItemForm(request.POST, instance=item, prefix=prefix)
        if form.is_valid():
            saved_item = form.save(commit=False)
            if item is None:
                last_order = items.order_by("-sort_order").values_list(
                    "sort_order", flat=True
                ).first()
                saved_item.package = package
                saved_item.sort_order = 0 if last_order is None else last_order + 1
                saved_item.created_by = request.user
            saved_item.modified_by = request.user
            saved_item.save()
            messages.success(request, "Package item saved.")
            return redirect("trips:package_items", slug=slug, package_pk=package.pk)

    included, excluded = [], []
    for item in items:
        item_form = form if form is not None and item.pk == edit_id else (
            PackageItemForm(instance=item, prefix=f"item-{item.pk}")
        )
        group = included if item.is_included else excluded
        group.append((item, item_form))

    return render(request, "trips/package_items.html", {
        "package": package,
        "groups": (("What's included", included), ("Not included", excluded)),
        "add_form": form if form is not None and not edit_id else PackageItemForm(prefix="new"),
    })
