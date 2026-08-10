"""Configuration loading.

Resolution order (last wins): built in defaults, then config.json if present,
then a small set of environment variables. The optional webhook secret can be
supplied through the environment or a chmod 600, git-ignored config.json. In
offline mock mode no secret is read or required.
"""
from __future__ import annotations

import json
import os

DEFAULTS = {
    # Default backend is the standard library sqlite3 file. docker compose
    # overrides this with a postgresql:// URL via the DATABASE_URL env var.
    "database_url": "sqlite:///./data/pipeline.db",
    "base_currency": "USD",
    "markets": ["US", "DE", "FR", "JP"],
    "seeds_dir": "./seeds",
    "api_host": "127.0.0.1",
    "api_port": 8099,
    # Webhook ingestion is disabled unless a shared secret is configured.
    "webhook_secret": None,
    "max_webhook_bytes": 1_048_576,
    # Per source ingest cadence in seconds. Documented and read by the
    # scheduler. Orders also accept a webhook push, see the API server.
    "schedules": {
        "shopify_orders": 300,
        "shopify_products": 3600,
        "ad_platform": 1800,
        "reviews": 3600,
    },
}

_ENV_KEYS = {
    "DATABASE_URL": "database_url",
    "SMP_BASE_CURRENCY": "base_currency",
    "SMP_SEEDS_DIR": "seeds_dir",
    "SMP_API_HOST": "api_host",
    "SMP_API_PORT": "api_port",
    "SMP_WEBHOOK_SECRET": "webhook_secret",
    "SMP_MAX_WEBHOOK_BYTES": "max_webhook_bytes",
}


def load(path: str | None = None) -> dict:
    """Return the merged configuration dict."""
    cfg = json.loads(json.dumps(DEFAULTS))  # deep copy
    path = path or os.environ.get("SMP_CONFIG", "config.json")
    if path and os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            file_cfg = json.load(fh)
        cfg.update(file_cfg)
    for env_key, cfg_key in _ENV_KEYS.items():
        val = os.environ.get(env_key)
        if val:
            cfg[cfg_key] = val
    cfg["api_port"] = int(cfg["api_port"])
    cfg["max_webhook_bytes"] = int(cfg["max_webhook_bytes"])
    if cfg["max_webhook_bytes"] <= 0:
        raise ValueError("max_webhook_bytes must be greater than zero")
    return cfg
