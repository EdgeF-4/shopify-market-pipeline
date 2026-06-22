"""Mock translator and the per SKU translation cache.

The cache keys on ``(sku, field, target_lang)`` and stores a hash of the source
text alongside the translation. Before translating, the transform asks the cache:
if the source text is unchanged (hash matches) the cached value is returned and
the translator is not called, so the same field is never re-translated. The mock
translator counts its calls so a test can assert a warm second run does zero work.
"""
from __future__ import annotations

import hashlib

# A small offline glossary for the seed catalog. Unknown text falls back to a
# deterministic tagged string, which still demonstrates caching behaviour.
GLOSSARY = {
    "de": {
        "Aura Silk Pillowcase": "Aura Seiden-Kissenbezug",
        "Nova Linen Duvet": "Nova Leinen-Bettdecke",
        "Vert Bath Towel Set": "Vert Handtuch-Set",
        "Lume Scented Candle": "Lume Duftkerze",
    },
    "fr": {
        "Aura Silk Pillowcase": "Taie d'oreiller en soie Aura",
        "Nova Linen Duvet": "Couette en lin Nova",
        "Vert Bath Towel Set": "Ensemble de serviettes Vert",
        "Lume Scented Candle": "Bougie parfumee Lume",
    },
    "ja": {
        "Aura Silk Pillowcase": "オーラ シルク枕カバー",
        "Nova Linen Duvet": "ノヴァ リネン掛け布団",
        "Vert Bath Towel Set": "ヴェール バスタオルセット",
        "Lume Scented Candle": "ルーメ 香りキャンドル",
    },
}


class MockTranslator:
    """Offline stand in for a translation API. Deterministic and call counted."""

    def __init__(self):
        self.call_count = 0

    def translate(self, text: str, target_lang: str) -> str:
        self.call_count += 1
        return GLOSSARY.get(target_lang, {}).get(text, f"[{target_lang}] {text}")


def source_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


_UPSERT = """
INSERT INTO translation_cache (sku, field, target_lang, source_hash, translated_text, updated_at)
VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT (sku, field, target_lang) DO UPDATE SET
    source_hash     = excluded.source_hash,
    translated_text = excluded.translated_text,
    updated_at      = excluded.updated_at
"""


def get_or_translate(conn, translator, sku, field, target_lang, source_text, now):
    """Return ``(translated_text, did_translate)``.

    A cache hit on an unchanged source returns the stored value with
    ``did_translate=False`` and does not call the translator.
    """
    digest = source_hash(source_text)
    row = conn.fetchone(
        "SELECT source_hash, translated_text FROM translation_cache "
        "WHERE sku = ? AND field = ? AND target_lang = ?",
        (sku, field, target_lang),
    )
    if row is not None and row[0] == digest:
        return row[1], False
    translated = translator.translate(source_text, target_lang)
    conn.execute(_UPSERT, (sku, field, target_lang, digest, translated, now))
    return translated, True
