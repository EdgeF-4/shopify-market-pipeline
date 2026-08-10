"""Per source schedule registry.

Each source has its own cadence (seconds) in config.json. In production a worker
loop would consult :func:`is_due` to decide when to pull each source; the offline
demo and tests just run every source once. Orders additionally accept a webhook
push handled by the read API, which lands through the same worker path.
"""
from __future__ import annotations

from .adapters.ad_platform import AdPlatformAdapter
from .adapters.reviews import ReviewsAdapter
from .adapters.shopify_orders import ShopifyOrdersAdapter
from .adapters.shopify_products import ShopifyProductsAdapter

SOURCES = {
    "shopify_orders": ShopifyOrdersAdapter,
    "shopify_products": ShopifyProductsAdapter,
    "ad_platform": AdPlatformAdapter,
    "reviews": ReviewsAdapter,
}


def all_sources() -> list[str]:
    return list(SOURCES)


def adapter_for(name: str, seeds_dir: str):
    if name not in SOURCES:
        choices = ", ".join(sorted(SOURCES))
        raise ValueError(
            f"unknown source {name!r}; choose one of {choices}, then rerun ingest"
        )
    return SOURCES[name](seeds_dir)


def cadence_seconds(config: dict, name: str):
    return config.get("schedules", {}).get(name)


def is_due(config: dict, name: str, seconds_since_last_run: float) -> bool:
    cadence = cadence_seconds(config, name)
    if cadence is None:
        return True
    return seconds_since_last_run >= cadence
