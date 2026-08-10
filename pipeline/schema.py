"""Portable DDL for the staging, modeled, and cache tables.

Every table keys on a natural key so the same statements run on sqlite and
Postgres; only the raw payload column type differs (TEXT vs JSONB).
"""
from __future__ import annotations

from .db import json_column_type


def ddl_statements(dialect: str) -> list[str]:
    j = json_column_type(dialect)
    return [
        # Raw landing zone. One row per source entity, keyed by its natural key.
        f"""CREATE TABLE IF NOT EXISTS staging_events (
            source            TEXT NOT NULL,
            source_key        TEXT NOT NULL,
            market            TEXT,
            payload           {j} NOT NULL,
            source_updated_at TEXT,
            ingested_at       TEXT NOT NULL,
            batch_id          TEXT,
            PRIMARY KEY (source, source_key)
        )""",
        # Modeled fact: one reconciled row per market, SKU, and day.
        """CREATE TABLE IF NOT EXISTS fact_sku_market_daily (
            market               TEXT NOT NULL,
            sku                  TEXT NOT NULL,
            event_date           TEXT NOT NULL,
            units_sold           INTEGER NOT NULL DEFAULT 0,
            order_count          INTEGER NOT NULL DEFAULT 0,
            gross_revenue_local  REAL    NOT NULL DEFAULT 0,
            local_currency       TEXT,
            gross_revenue_base   REAL    NOT NULL DEFAULT 0,
            base_currency        TEXT,
            ad_spend_base        REAL    NOT NULL DEFAULT 0,
            impressions          INTEGER NOT NULL DEFAULT 0,
            clicks               INTEGER NOT NULL DEFAULT 0,
            review_count         INTEGER NOT NULL DEFAULT 0,
            avg_rating           REAL,
            updated_at           TEXT NOT NULL,
            PRIMARY KEY (market, sku, event_date)
        )""",
        # Modeled product dimension.
        """CREATE TABLE IF NOT EXISTS dim_product (
            sku        TEXT PRIMARY KEY,
            base_title TEXT NOT NULL,
            category   TEXT,
            updated_at TEXT NOT NULL
        )""",
        # Per SKU translation cache: unchanged source text is not re-translated.
        """CREATE TABLE IF NOT EXISTS translation_cache (
            sku             TEXT NOT NULL,
            field           TEXT NOT NULL,
            target_lang     TEXT NOT NULL,
            source_hash     TEXT NOT NULL,
            translated_text TEXT NOT NULL,
            updated_at      TEXT NOT NULL,
            PRIMARY KEY (sku, field, target_lang)
        )""",
        "CREATE INDEX IF NOT EXISTS idx_staging_source ON staging_events (source)",
        "CREATE INDEX IF NOT EXISTS idx_fact_market ON fact_sku_market_daily (market)",
        "CREATE INDEX IF NOT EXISTS idx_fact_date ON fact_sku_market_daily (event_date)",
    ]


def migrate(conn) -> None:
    """Create every table and index if it does not already exist."""
    for stmt in ddl_statements(conn.dialect):
        conn.execute(stmt)
    conn.commit()
