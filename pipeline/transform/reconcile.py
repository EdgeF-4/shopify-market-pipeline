"""Reconcile the three event sources into modeled fact rows.

Orders, ad rows, and reviews are each aggregated onto the natural key
``(market, sku, date)``, then joined across the union of those keys so revenue,
spend, and review signal for the same product and day land on one row. Currency
amounts are converted to the base currency here.
"""
from __future__ import annotations

from . import normalize
from ..fx import to_base


def aggregate_orders(order_payloads):
    agg = {}
    for order in order_payloads:
        for fact in normalize.order_line_facts(order):
            key = (fact["market"], fact["sku"], fact["date"])
            slot = agg.setdefault(
                key,
                {"units": 0, "revenue_local": 0.0, "currency": fact["currency"], "orders": set()},
            )
            slot["units"] += fact["units"]
            slot["revenue_local"] += fact["revenue_local"]
            slot["orders"].add(fact["order_id"])
    return agg


def aggregate_ads(ad_payloads):
    agg = {}
    for row in ad_payloads:
        key = (normalize.normalize_market(row["market"]), row["sku"], row["date"])
        slot = agg.setdefault(
            key,
            {"spend_local": 0.0, "currency": row.get("currency"), "impressions": 0, "clicks": 0},
        )
        slot["spend_local"] += float(row.get("spend", 0.0))
        slot["impressions"] += int(row.get("impressions", 0))
        slot["clicks"] += int(row.get("clicks", 0))
    return agg


def aggregate_reviews(review_payloads):
    agg = {}
    for review in review_payloads:
        key = (
            normalize.normalize_market(review["market"]),
            review["sku"],
            normalize.date_of(review.get("created_at")),
        )
        slot = agg.setdefault(key, {"rating_sum": 0, "count": 0})
        slot["rating_sum"] += int(review.get("rating", 0))
        slot["count"] += 1
    return agg


def build_fact_rows(orders_agg, ads_agg, reviews_agg, base_currency="USD"):
    """Join the aggregates into one modeled row per (market, sku, date)."""
    keys = set(orders_agg) | set(ads_agg) | set(reviews_agg)
    rows = []
    for market, sku, date in sorted(keys):
        orders = orders_agg.get((market, sku, date))
        ads = ads_agg.get((market, sku, date))
        reviews = reviews_agg.get((market, sku, date))

        units = orders["units"] if orders else 0
        order_count = len(orders["orders"]) if orders else 0
        revenue_local = round(orders["revenue_local"], 2) if orders else 0.0
        local_currency = orders["currency"] if orders else (ads["currency"] if ads else None)
        if orders and local_currency:
            revenue_base = round(to_base(revenue_local, local_currency, base_currency), 2)
        else:
            revenue_base = 0.0

        if ads:
            ad_spend_base = round(to_base(ads["spend_local"], ads["currency"], base_currency), 2)
            impressions = ads["impressions"]
            clicks = ads["clicks"]
        else:
            ad_spend_base, impressions, clicks = 0.0, 0, 0

        if reviews and reviews["count"]:
            review_count = reviews["count"]
            avg_rating = round(reviews["rating_sum"] / reviews["count"], 2)
        else:
            review_count, avg_rating = 0, None

        rows.append(
            {
                "market": market,
                "sku": sku,
                "event_date": date,
                "units_sold": units,
                "order_count": order_count,
                "gross_revenue_local": revenue_local,
                "local_currency": local_currency,
                "gross_revenue_base": revenue_base,
                "ad_spend_base": ad_spend_base,
                "impressions": impressions,
                "clicks": clicks,
                "review_count": review_count,
                "avg_rating": avg_rating,
            }
        )
    return rows
