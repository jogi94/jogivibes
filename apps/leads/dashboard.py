"""Dashboard summaries scoped to the same enquiries as the CRM list."""
from datetime import timedelta
from math import ceil

from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.utils import timezone

from .enums import LeadStatus
from .models import Lead
from .permissions import get_accessible_leads


def daily_trend(leads, today, days):
    start = today - timedelta(days=days - 1)
    totals = dict(
        leads.filter(created__date__range=(start, today)).order_by()
        .annotate(day=TruncDate("created")).values("day")
        .annotate(amount=Count("pk")).values_list("day", "amount")
    )
    step = max(1, ceil(max(totals.values(), default=0) / 4))
    points = []
    for index in range(days):
        day = start + timedelta(days=index)
        amount = totals.get(day, 0)
        points.append({
            "day": day, "amount": amount, "x": round(index * 100 / (days - 1), 3),
            "y": round(100 - amount * 25 / step, 3),
            "label": days == 7 or index in (0, 6, 12, 18, 24, 29),
        })
    return {"days": days, "points": points, "ticks": [step * i for i in range(4, -1, -1)]}


def source_segments(leads, total):
    if not total:
        return []
    labels = dict(Lead._meta.get_field("source").choices)
    colors = ("#216bfa", "#12b8ab", "#9562ea", "#ffbe38", "#ed6389",
              "#477681", "#dc793e", "#60883a", "#5966ab")
    rows = leads.values("source").annotate(amount=Count("pk")).order_by("-amount", "source")
    offset = 0
    segments = []
    for index, row in enumerate(rows):
        share = row["amount"] * 100 / total
        segments.append({
            **row, "label": labels.get(row["source"], row["source"]),
            "color": colors[index % len(colors)], "offset": round(-offset, 4),
            "share": round(share, 4),
        })
        offset += share
    return segments


def dashboard_data(user, period):
    today = timezone.localdate()
    leads = get_accessible_leads(user)
    due = Q(next_follow_up_date__lte=today)
    counts = leads.aggregate(
        total=Count("pk"), due=Count("pk", filter=due),
        new_today=Count("pk", filter=Q(created__date=today)),
        unassigned=Count("pk", filter=Q(assigned_to__isnull=True)),
        converted=Count("pk", filter=Q(status=LeadStatus.CONVERTED)),
    )
    converted = counts.pop("converted")
    details = leads.select_related("contact", "trip")
    followups = details.filter(due).order_by("next_follow_up_date", "-created", "-pk")[:5]
    for lead in followups:
        lead.days_overdue = (today - lead.next_follow_up_date).days
    treks = list(
        leads.filter(trip__category__name__iexact="Trekking Adventures", trip__is_event=False)
        .values("trip_id", "trip__name").annotate(amount=Count("pk"))
        .order_by("-amount", "trip__name", "trip_id")[:3]
    )
    return {
        "today": today, "lead_counts": counts, "followups": followups,
        "recent": details.order_by("-created", "-pk")[:3],
        "trend": daily_trend(leads, today, 30 if period == "30" else 7),
        "sources": source_segments(leads, counts["total"]), "treks": treks,
        "converted": converted,
        "conversion": round(converted * 100 / counts["total"], 1) if counts["total"] else 0,
    }
