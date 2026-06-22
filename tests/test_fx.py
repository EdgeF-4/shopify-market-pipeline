"""Currency conversion to the base currency."""
import unittest

from pipeline.fx import to_base


class TestFx(unittest.TestCase):
    def test_same_currency_is_identity(self):
        self.assertEqual(to_base(100.0, "USD", "USD"), 100.0)

    def test_eur_to_usd(self):
        self.assertAlmostEqual(to_base(100.0, "EUR", "USD"), 108.0, places=2)

    def test_jpy_to_usd(self):
        self.assertAlmostEqual(to_base(1000.0, "JPY", "USD"), 6.7, places=2)

    def test_unknown_currency_raises(self):
        with self.assertRaises(KeyError):
            to_base(1.0, "XYZ", "USD")


if __name__ == "__main__":
    unittest.main()
