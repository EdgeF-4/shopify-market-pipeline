"""Executable contract for the committed offline reference dataset.

The verification run uses an in-memory SQLite database. It proves the README's
row counts, sequential retry behavior, translation cache, metrics shape, and
signed webhook landing primitive without changing the configured database.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json

from .api.server import _valid_webhook_hmac, query_metrics
from .db import connect
from .ingest import scheduler, worker
from .schema import migrate
from .transform.run import run_transform


EXPECTED_COUNTS = {
    "staging_events": 33,
    "fact_sku_market_daily": 18,
    "dim_product": 4,
    "translation_cache": 12,
}


class VerificationError(RuntimeError):
    """The committed demo no longer satisfies its public contract."""


def _table_counts(conn) -> dict[str, int]:
    return {
        table: int(conn.fetchone(f"SELECT COUNT(*) FROM {table}")[0])
        for table in EXPECTED_COUNTS
    }


def run_verification(seeds_dir: str, base_currency: str, markets: list[str]) -> dict:
    """Run the public contract in isolation and return its measured evidence."""
    conn = connect(":memory:")
    try:
        migrate(conn)

        source_names = scheduler.all_sources()
        first_ingested = sum(
            worker.ingest_source(conn, scheduler.adapter_for(name, seeds_dir))
            for name in source_names
        )
        first_transform = run_transform(
            conn,
            base_currency=base_currency,
            markets=markets,
        )
        cold_counts = _table_counts(conn)
        metrics = query_metrics(conn, base_currency)

        second_ingested = sum(
            worker.ingest_source(conn, scheduler.adapter_for(name, seeds_dir))
            for name in source_names
        )
        warm_transform = run_transform(
            conn,
            base_currency=base_currency,
            markets=markets,
        )
        warm_counts = _table_counts(conn)

        webhook_secret = "offline-verification-secret"
        order = {
            "id": "verify-order",
            "market": "US",
            "currency": "USD",
            "updated_at": "2026-08-10T00:00:00Z",
            "line_items": [],
        }
        raw = json.dumps(order, separators=(",", ":")).encode("utf-8")
        signature = base64.b64encode(
            hmac.new(webhook_secret.encode("utf-8"), raw, hashlib.sha256).digest()
        ).decode("ascii")
        signature_valid = _valid_webhook_hmac(raw, webhook_secret, signature)
        if signature_valid:
            worker.land(
                conn,
                "shopify_orders",
                order["id"],
                order["market"],
                order,
                order["updated_at"],
                "verification-webhook",
            )
            conn.commit()
        webhook_landed = conn.fetchone(
            "SELECT COUNT(*) FROM staging_events "
            "WHERE source = ? AND source_key = ? AND batch_id = ?",
            ("shopify_orders", order["id"], "verification-webhook"),
        )[0] == 1
    finally:
        conn.close()

    checks = {
        "four_source_registry": len(source_names) == 4,
        "cold_ingest_count": first_ingested == EXPECTED_COUNTS["staging_events"],
        "cold_table_counts": cold_counts == EXPECTED_COUNTS,
        "modeled_market_count": len(metrics["markets"]) == 4,
        "modeled_row_count": len(metrics["rows"]) == EXPECTED_COUNTS["fact_sku_market_daily"],
        "retry_ingest_count": second_ingested == first_ingested,
        "retry_table_counts": warm_counts == cold_counts,
        "cold_translation_count": first_transform["translations_performed"] == 12,
        "warm_translation_count": warm_transform["translations_performed"] == 0,
        "signed_webhook_landing": signature_valid and webhook_landed,
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise VerificationError(
            f"offline contract failed: {', '.join(failed)}; restore the committed seeds "
            "or update the implementation and README contract together, then rerun "
            "'python3 -m pipeline.cli verify'"
        )

    return {
        "sources": len(source_names),
        "staging_rows": cold_counts["staging_events"],
        "fact_rows": cold_counts["fact_sku_market_daily"],
        "products": cold_counts["dim_product"],
        "translations": cold_counts["translation_cache"],
        "market_rollups": len(metrics["markets"]),
        "warm_translations_performed": warm_transform["translations_performed"],
        "row_counts_stable": warm_counts == cold_counts,
        "signed_webhook_landed": webhook_landed,
        "checks": checks,
    }
