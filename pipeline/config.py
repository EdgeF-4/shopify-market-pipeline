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


class ConfigurationError(ValueError):
    """Configuration is invalid and includes a recovery action."""


def _positive_int(value, setting: str, *, allow_zero: bool = False) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError) as exc:
        raise ConfigurationError(
            f"{setting} must be an integer, got {value!r}; "
            f"set {setting} to a valid number and rerun the command"
        ) from exc
    minimum = 0 if allow_zero else 1
    if parsed < minimum:
        relation = "zero or greater" if allow_zero else "greater than zero"
        raise ConfigurationError(
            f"{setting} must be {relation}, got {parsed}; "
            f"set {setting} to a valid number and rerun the command"
        )
    return parsed


def load(path: str | None = None) -> dict:
    """Return the merged configuration dict."""
    cfg = json.loads(json.dumps(DEFAULTS))  # deep copy
    path = path or os.environ.get("SMP_CONFIG", "config.json")
    if path and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                file_cfg = json.load(fh)
        except json.JSONDecodeError as exc:
            raise ConfigurationError(
                f"cannot parse {path} at line {exc.lineno}, column {exc.colno}; "
                "fix the JSON or point SMP_CONFIG at a valid file, then rerun"
            ) from exc
        except OSError as exc:
            raise ConfigurationError(
                f"cannot read {path}: {exc.strerror or exc}; "
                "fix its path or permissions, then rerun"
            ) from exc
        if not isinstance(file_cfg, dict):
            raise ConfigurationError(
                f"{path} must contain one JSON object; replace its top-level value, then rerun"
            )
        cfg.update(file_cfg)
    for env_key, cfg_key in _ENV_KEYS.items():
        val = os.environ.get(env_key)
        if val:
            cfg[cfg_key] = val
    cfg["api_port"] = _positive_int(cfg["api_port"], "SMP_API_PORT")
    if cfg["api_port"] > 65535:
        raise ConfigurationError(
            f"SMP_API_PORT must be at most 65535, got {cfg['api_port']}; "
            "choose an unused port from 1 to 65535 and rerun"
        )
    cfg["max_webhook_bytes"] = _positive_int(
        cfg["max_webhook_bytes"], "SMP_MAX_WEBHOOK_BYTES"
    )
    if not isinstance(cfg.get("markets"), list) or not all(
        isinstance(market, str) and market.strip() for market in cfg["markets"]
    ):
        raise ConfigurationError(
            "markets must be a list of non-empty strings; fix config.json and rerun"
        )
    return cfg
