"""Configuration loading.

Resolution order (last wins): built in defaults, then config.json if present,
then a small set of environment variables. Secrets (real API tokens) live only
in config.json, which is chmod 600 and git ignored. In offline mock mode no
secrets are read or required.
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
    return cfg
