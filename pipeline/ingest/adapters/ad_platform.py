"""Mock ad platform adapter. One record per market, SKU, and day of spend. The
natural key combines those three so a re-pull of the same day overwrites in place."""
from __future__ import annotations

from .base import SourceAdapter


class AdPlatformAdapter(SourceAdapter):
    source = "ad_platform"

    def fetch(self) -> list[dict]:
        records = []
        for row in self._load_seed():
            key = f"{row['market']}:{row['sku']}:{row['date']}"
            records.append(
                {
                    "source_key": key,
                    "market": row["market"],
                    "source_updated_at": row.get("updated_at", row["date"]),
                    "payload": row,
                }
            )
        return records
