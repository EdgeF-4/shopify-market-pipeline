"""Source adapter interface.

A live adapter would call a source HTTP API. These mock adapters read committed
seed files and define the record shape expected by the landing worker. Live
connectors would also need source-specific operational controls.

``fetch`` returns a list of records, each a dict with:
    source_key         the source's natural id for this entity (str)
    market             market code, or None for global entities like products
    source_updated_at  the source's last modified timestamp (str, ISO 8601)
    payload            the raw source object, stored verbatim in staging
"""
from __future__ import annotations

import json
import os


class SourceAdapter:
    source = ""

    def __init__(self, seeds_dir: str = "./seeds"):
        self.seeds_dir = seeds_dir

    def _load_seed(self):
        path = os.path.join(self.seeds_dir, f"{self.source}.json")
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def fetch(self) -> list[dict]:
        raise NotImplementedError(
            "adapter fetch() is not implemented; return validated source envelopes "
            "before registering this adapter"
        )
