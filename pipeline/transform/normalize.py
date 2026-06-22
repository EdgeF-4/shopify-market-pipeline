"""Normalization helpers: market codes, market language, dates, and the per line
facts derived from a raw order payload."""
from __future__ import annotations

# Which language each market's product fields are localized into.
MARKET_LANG = {"US": "en", "DE": "de", "FR": "fr", "JP": "ja"}
BASE_LANG = "en"


def normalize_market(code) -> str:
    return (code or "").strip().upper()


def market_language(market: str) -> str:
    return MARKET_LANG.get(normalize_market(market), BASE_LANG)


def date_of(iso: str) -> str:
    """Return the YYYY-MM-DD date part of an ISO 8601 timestamp."""
    return (iso or "")[:10]


def order_line_facts(order: dict):
    """Yield one fact per order line item, normalized for aggregation."""
    market = normalize_market(order.get("market"))
    currency = order.get("currency")
    date = date_of(order.get("created_at") or order.get("updated_at"))
    order_id = order.get("id")
    for item in order.get("line_items", []):
        qty = int(item.get("quantity", 0))
        price = float(item.get("price", 0.0))
        yield {
            "market": market,
            "sku": item.get("sku"),
            "date": date,
            "currency": currency,
            "units": qty,
            "revenue_local": qty * price,
            "order_id": order_id,
        }
