"""Full transform: read staging, build modeled rows, upsert idempotently.

Every write is an upsert on a natural key, so running this twice over the same
staging data leaves every table's row count unchanged. The translation cache
means the second run performs zero translations.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import normalize, reconcile
from .translate import MockTranslator, get_or_translate

_DIM_UPSERT = """
INSERT INTO dim_product (sku, base_title, category, updated_at)
VALUES (?, ?, ?, ?)
ON CONFLICT (sku) DO UPDATE SET
    base_title = excluded.base_title,
    category   = excluded.category,
    updated_at = excluded.updated_at
"""

_FACT_UPSERT = """
INSERT INTO fact_sku_market_daily
    (market, sku, event_date, units_sold, order_count, gross_revenue_local,
     local_currency, gross_revenue_base, base_currency, ad_spend_base,
     impressions, clicks, review_count, avg_rating, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (market, sku, event_date) DO UPDATE SET
    units_sold          = excluded.units_sold,
    order_count         = excluded.order_count,
    gross_revenue_local = excluded.gross_revenue_local,
    local_currency      = excluded.local_currency,
    gross_revenue_base  = excluded.gross_revenue_base,
    base_currency       = excluded.base_currency,
    ad_spend_base       = excluded.ad_spend_base,
    impressions         = excluded.impressions,
    clicks              = excluded.clicks,
    review_count        = excluded.review_count,
    avg_rating          = excluded.avg_rating,
    updated_at          = excluded.updated_at
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _payload_obj(raw):
    # sqlite returns the stored JSON text; Postgres JSONB returns a parsed object.
    if isinstance(raw, (dict, list)):
        return raw
    return json.loads(raw)


def _load_payloads(conn, source):
    rows = conn.fetchall("SELECT payload FROM staging_events WHERE source = ?", (source,))
    return [_payload_obj(r[0]) for r in rows]


def run_transform(conn, base_currency="USD", markets=None, translator=None):
    markets = markets or list(normalize.MARKET_LANG)
    translator = translator or MockTranslator()
    now = _now_iso()

    # Product dimension.
    products = _load_payloads(conn, "shopify_products")
    for product in products:
        conn.execute(
            _DIM_UPSERT,
            (product["sku"], product["title"], product.get("category"), now),
        )

    # Reconciled fact rows.
    fact_rows = reconcile.build_fact_rows(
        reconcile.aggregate_orders(_load_payloads(conn, "shopify_orders")),
        reconcile.aggregate_ads(_load_payloads(conn, "ad_platform")),
        reconcile.aggregate_reviews(_load_payloads(conn, "reviews")),
        base_currency,
    )
    for row in fact_rows:
        conn.execute(
            _FACT_UPSERT,
            (
                row["market"], row["sku"], row["event_date"], row["units_sold"],
                row["order_count"], row["gross_revenue_local"], row["local_currency"],
                row["gross_revenue_base"], base_currency, row["ad_spend_base"],
                row["impressions"], row["clicks"], row["review_count"],
                row["avg_rating"], now,
            ),
        )

    # Localize each product title into every non base market language, via cache.
    target_langs = sorted({normalize.market_language(m) for m in markets} - {normalize.BASE_LANG})
    translations_performed = 0
    for product in products:
        for lang in target_langs:
            _, did_translate = get_or_translate(
                conn, translator, product["sku"], "title", lang, product["title"], now
            )
            if did_translate:
                translations_performed += 1

    conn.commit()
    return {
        "products": len(products),
        "facts": len(fact_rows),
        "target_langs": target_langs,
        "translations_performed": translations_performed,
        "translator_calls": translator.call_count,
    }
