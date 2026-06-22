"""Mock Shopify orders adapter. One record per order, keyed by order id."""
from __future__ import annotations

from .base import SourceAdapter


class ShopifyOrdersAdapter(SourceAdapter):
    source = "shopify_orders"

    def fetch(self) -> list[dict]:
        records = []
        for order in self._load_seed():
            records.append(
                {
                    "source_key": order["id"],
                    "market": order["market"],
                    "source_updated_at": order["updated_at"],
                    "payload": order,
                }
            )
        return records
