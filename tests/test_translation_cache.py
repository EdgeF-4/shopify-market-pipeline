"""The translation cache never re-translates an unchanged field."""
import unittest

from tests._helpers import temp_db_url
from pipeline.db import connect
from pipeline.schema import migrate
from pipeline.transform.translate import MockTranslator, get_or_translate


class TestTranslationCache(unittest.TestCase):
    def setUp(self):
        self.conn = connect(temp_db_url())
        migrate(self.conn)

    def tearDown(self):
        self.conn.close()

    def test_cold_miss_then_warm_hit(self):
        tr = MockTranslator()
        text, did = get_or_translate(self.conn, tr, "SKU-X", "title", "de", "Aura Silk Pillowcase", "t0")
        self.assertTrue(did)
        self.assertEqual(tr.call_count, 1)
        self.assertEqual(text, "Aura Seiden-Kissenbezug")

        again, did_again = get_or_translate(self.conn, tr, "SKU-X", "title", "de", "Aura Silk Pillowcase", "t1")
        self.assertFalse(did_again)
        self.assertEqual(tr.call_count, 1)  # translator was not called a second time
        self.assertEqual(again, text)

    def test_changed_source_text_retranslates(self):
        tr = MockTranslator()
        get_or_translate(self.conn, tr, "SKU-Y", "title", "fr", "Old Title", "t0")
        _, did = get_or_translate(self.conn, tr, "SKU-Y", "title", "fr", "New Title", "t1")
        self.assertTrue(did)
        self.assertEqual(tr.call_count, 2)

    def test_unknown_text_uses_deterministic_fallback(self):
        tr = MockTranslator()
        text, _ = get_or_translate(self.conn, tr, "SKU-Z", "title", "de", "Unmapped Product", "t0")
        self.assertEqual(text, "[de] Unmapped Product")


if __name__ == "__main__":
    unittest.main()
