"""Ingest worker: land a source's payloads in staging.

Landing is an upsert on the natural key ``(source, source_key)``, so re-ingesting
the same entity updates its one row rather than appending. The scheduled poll path
and the order webhook path both call :func:`land`, so an entity that arrives by
both routes is stored exactly once.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

_LANDING_SQL = """
INSERT INTO staging_events
    (source, source_key, market, payload, source_updated_at, ingested_at, batch_id)
VALUES (?, ?, ?, ?, ?, ?, ?)
ON CONFLICT (source, source_key) DO UPDATE SET
    market            = excluded.market,
    payload           = excluded.payload,
    source_updated_at = excluded.source_updated_at,
    ingested_at       = excluded.ingested_at,
    batch_id          = excluded.batch_id
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def land(conn, source, source_key, market, payload_obj, source_updated_at, batch_id):
    """Upsert one raw payload into staging. Payload is stored as canonical JSON."""
    conn.execute(
        _LANDING_SQL,
        (
            source,
            source_key,
            market,
            json.dumps(payload_obj, sort_keys=True, ensure_ascii=False),
            source_updated_at,
            _now_iso(),
            batch_id,
        ),
    )


def ingest_source(conn, adapter, batch_id: str | None = None) -> int:
    """Land every record an adapter returns. Returns the number of records."""
    batch_id = batch_id or f"batch-{_now_iso()}"
    count = 0
    for rec in adapter.fetch():
        land(
            conn,
            adapter.source,
            rec["source_key"],
            rec.get("market"),
            rec["payload"],
            rec.get("source_updated_at"),
            batch_id,
        )
        count += 1
    conn.commit()
    return count
