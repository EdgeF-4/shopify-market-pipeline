"""Mock product reviews adapter. One record per review, keyed by review id."""
from __future__ import annotations

from .base import SourceAdapter


class ReviewsAdapter(SourceAdapter):
    source = "reviews"

    def fetch(self) -> list[dict]:
        records = []
        for review in self._load_seed():
            records.append(
                {
                    "source_key": review["id"],
                    "market": review["market"],
                    "source_updated_at": review.get("updated_at", review["created_at"]),
                    "payload": review,
                }
            )
        return records
