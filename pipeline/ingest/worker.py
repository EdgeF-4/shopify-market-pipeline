"""Ingest worker: land a source's payloads in staging.

Landing is an upsert on the natural key ``(source, source_key)``, so re-ingesting
the same entity updates its one row rather than appending. The scheduled poll path
and the order webhook path both call :func:`land`, so an entity that arrives by
both routes is stored exactly once.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone


class IngestError(RuntimeError):
    """A source batch failed and was not committed."""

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


def _validate_record(source: str, position: int, record) -> None:
    """Validate the common adapter envelope before it reaches SQL."""
    prefix = f"{source} record {position}"
    if not isinstance(record, dict):
        raise ValueError(f"{prefix} must be an object")

    source_key = record.get("source_key")
    if (
        isinstance(source_key, bool)
        or not isinstance(source_key, (str, int))
        or not str(source_key).strip()
    ):
        raise ValueError(f"{prefix} needs a non-empty scalar source_key")
    if not isinstance(record.get("payload"), dict):
        raise ValueError(f"{prefix} needs an object payload")
    if record.get("market") is not None and not isinstance(record["market"], str):
        raise ValueError(f"{prefix} market must be a string or null")
    if (
        record.get("source_updated_at") is not None
        and not isinstance(record["source_updated_at"], str)
    ):
        raise ValueError(f"{prefix} source_updated_at must be a string or null")


def ingest_source(conn, adapter, batch_id: str | None = None) -> int:
    """Atomically land one source batch and return its record count.

    The transaction is rolled back if iteration, envelope validation, or a SQL
    write fails. Other source batches that already committed are unaffected.
    """
    batch_id = batch_id or f"batch-{_now_iso()}"
    count = 0
    try:
        for position, rec in enumerate(adapter.fetch(), start=1):
            _validate_record(adapter.source, position, rec)
            land(
                conn,
                adapter.source,
                str(rec["source_key"]),
                rec.get("market"),
                rec["payload"],
                rec.get("source_updated_at"),
                batch_id,
            )
            count += 1
        conn.commit()
    except Exception as exc:
        try:
            conn.rollback()
        except Exception as rollback_exc:
            raise IngestError(
                f"{adapter.source} ingest failed and rollback could not be confirmed; "
                "close this process, check the database, then retry the source"
            ) from rollback_exc
        raise IngestError(
            f"{adapter.source} ingest was rolled back: {exc}; "
            "check the source file or adapter connectivity, then retry this source"
        ) from exc
    return count
