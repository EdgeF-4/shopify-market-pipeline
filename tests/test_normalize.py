"""Market, language, date, and order line normalization."""
import unittest

from pipeline.transform import normalize


class TestNormalize(unittest.TestCase):
    def test_market_code_is_trimmed_and_uppercased(self):
        self.assertEqual(normalize.normalize_market(" de "), "DE")
        self.assertEqual(normalize.normalize_market(None), "")

    def test_market_language(self):
        self.assertEqual(normalize.market_language("DE"), "de")
        self.assertEqual(normalize.market_language("US"), "en")
        self.assertEqual(normalize.market_language("ZZ"), "en")  # falls back to base lang

    def test_date_of(self):
        self.assertEqual(normalize.date_of("2026-06-18T10:00:00Z"), "2026-06-18")

    def test_order_line_facts(self):
        order = {
            "id": "o1",
            "market": "us",
            "currency": "USD",
            "created_at": "2026-06-18T10:00:00Z",
            "line_items": [{"sku": "S", "quantity": 3, "price": 2.0}],
        }
        facts = list(normalize.order_line_facts(order))
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0]["market"], "US")
        self.assertEqual(facts[0]["units"], 3)
        self.assertEqual(facts[0]["revenue_local"], 6.0)
        self.assertEqual(facts[0]["date"], "2026-06-18")


if __name__ == "__main__":
    unittest.main()
