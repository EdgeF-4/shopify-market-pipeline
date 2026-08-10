"""Multi-market Shopify data pipeline.

Sources land their latest JSON snapshots in a staging table. A transform stage
normalizes and reconciles them per market into a modeled table using idempotent
upserts. A read API calculates rollups for a static dashboard.

The package runs against Postgres in the container demo or the Python standard
library sqlite3 backend for local and test runs, with no code changes.
"""

__version__ = "1.0.0"
