"""Shared test helpers. Tests use temporary sqlite files and loopback HTTP, so
the suite needs no external network, container, or third party packages."""
from __future__ import annotations

import os
import sys
import tempfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

SEEDS_DIR = os.path.join(REPO_ROOT, "seeds")

from pipeline.db import connect  # noqa: E402
from pipeline.ingest import scheduler, worker  # noqa: E402
from pipeline.schema import migrate  # noqa: E402
from pipeline.transform.run import run_transform  # noqa: E402


def temp_db_url() -> str:
    directory = tempfile.mkdtemp(prefix="smp_test_")
    return "sqlite:///" + os.path.join(directory, "test.db")


def fresh_config(db_url: str) -> dict:
    return {
        "database_url": db_url,
        "base_currency": "USD",
        "markets": ["US", "DE", "FR", "JP"],
        "seeds_dir": SEEDS_DIR,
        "api_host": "127.0.0.1",
        "api_port": 0,
        "webhook_secret": "test",
        "max_webhook_bytes": 1024,
        "schedules": {},
    }


def ingest_all(conn) -> int:
    total = 0
    for name in scheduler.all_sources():
        total += worker.ingest_source(conn, scheduler.adapter_for(name, SEEDS_DIR))
    return total


def build_populated(db_url: str) -> None:
    """Run the full offline pipeline once into a fresh database."""
    conn = connect(db_url)
    migrate(conn)
    ingest_all(conn)
    run_transform(conn, base_currency="USD")
    conn.close()
