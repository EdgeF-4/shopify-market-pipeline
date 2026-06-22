"""Mock Shopify products adapter. Products are global, so market is None and the
SKU is the natural key."""
from __future__ import annotations

from .base import SourceAdapter


class ShopifyProductsAdapter(SourceAdapter):
    source = "shopify_products"

    def fetch(self) -> list[dict]:
        records = []
        for product in self._load_seed():
            records.append(
                {
                    "source_key": product["sku"],
                    "market": None,
                    "source_updated_at": product["updated_at"],
                    "payload": product,
                }
            )
        return records
