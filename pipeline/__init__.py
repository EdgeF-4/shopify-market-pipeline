"""Multi-market Shopify data pipeline.

Sources land raw payloads in a staging table, a transform stage normalizes and
reconciles them per market into a clean modeled table using idempotent upserts,
and a thin read API serves the modeled data to a static dashboard.

The package runs against Postgres (production, via docker compose) or the Python
standard library sqlite3 backend (local and test runs), with no code changes.
"""

__version__ = "1.0.0"
