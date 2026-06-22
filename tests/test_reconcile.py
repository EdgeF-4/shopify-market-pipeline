"""Reconciliation joins the three sources per market, SKU, and day."""
import unittest

from pipeline.transform import reconcile


class TestReconcile(unittest.TestCase):
    def test_full_join_row(self):
        orders = [
            {
                "id": "o1",
                "market": "DE",
                "currency": "EUR",
                "created_at": "2026-06-18T10:00:00Z",
                "line_items": [{"sku": "S1", "quantity": 2, "price": 10.0}],
            }
        ]
        ads = [{"market": "DE", "sku": "S1", "date": "2026-06-18", "currency": "EUR", "spend": 5.0, "impressions": 100, "clicks": 4}]
        reviews = [{"id": "r1", "sku": "S1", "market": "DE", "rating": 4, "created_at": "2026-06-18T11:00:00Z"}]

        rows = reconcile.build_fact_rows(
            reconcile.aggregate_orders(orders),
            reconcile.aggregate_ads(ads),
            reconcile.aggregate_reviews(reviews),
            base_currency="USD",
        )
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row["units_sold"], 2)
        self.assertEqual(row["order_count"], 1)
        self.assertEqual(row["gross_revenue_local"], 20.0)
        self.assertEqual(row["local_currency"], "EUR")
        self.assertAlmostEqual(row["gross_revenue_base"], 21.6, places=2)  # 20 * 1.08
        self.assertAlmostEqual(row["ad_spend_base"], 5.4, places=2)  # 5 * 1.08
        self.assertEqual(row["review_count"], 1)
        self.assertEqual(row["avg_rating"], 4.0)

    def test_review_only_key_still_produces_a_row(self):
        reviews = [{"id": "r1", "sku": "S2", "market": "US", "rating": 5, "created_at": "2026-06-19T11:00:00Z"}]
        rows = reconcile.build_fact_rows({}, {}, reconcile.aggregate_reviews(reviews), base_currency="USD")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["units_sold"], 0)
        self.assertEqual(rows[0]["gross_revenue_base"], 0.0)
        self.assertEqual(rows[0]["avg_rating"], 5.0)

    def test_two_orders_same_key_sum_units_and_count_orders(self):
        orders = [
            {"id": "o1", "market": "US", "currency": "USD", "created_at": "2026-06-18T01:00:00Z",
             "line_items": [{"sku": "S1", "quantity": 1, "price": 10.0}]},
            {"id": "o2", "market": "US", "currency": "USD", "created_at": "2026-06-18T02:00:00Z",
             "line_items": [{"sku": "S1", "quantity": 3, "price": 10.0}]},
        ]
        rows = reconcile.build_fact_rows(reconcile.aggregate_orders(orders), {}, {}, base_currency="USD")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["units_sold"], 4)
        self.assertEqual(rows[0]["order_count"], 2)


if __name__ == "__main__":
    unittest.main()
