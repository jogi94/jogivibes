"""The currently agreed per-traveller Annapurna offer (in Indian rupees)."""

from decimal import Decimal


ANNAPURNA_PRICES = {
    "Pokhara": Decimal("22000.00"),
    "Gorakhpur": Decimal("26000.00"),
    "Delhi": Decimal("30000.00"),
}
ADVANCE_RATE = Decimal("0.30")


def published_offer_price(joining_point):
    city = (joining_point or "").strip().casefold()
    return next((price for name, price in ANNAPURNA_PRICES.items() if name.casefold() == city), None)


def annapurna_quote(joining_point, travellers=1, *, unit_price=None):
    """Calculate an indicative quote; this does not reserve a seat."""
    if not isinstance(travellers, int) or isinstance(travellers, bool) or travellers < 1:
        raise ValueError("The number of travellers must be a positive integer.")
    if unit_price is None:
        unit_price = ANNAPURNA_PRICES[joining_point]
    total = unit_price * travellers
    advance = (total * ADVANCE_RATE).quantize(Decimal("0.01"))
    return {"joining_point": joining_point, "unit_price": unit_price,
            "travellers": travellers, "total": total, "advance": advance,
            "balance": total - advance}
