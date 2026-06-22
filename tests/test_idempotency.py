"""The core guarantee: ingesting and transforming repeatedly never double writes."""
import unittest

from tests._helpers import ingest_all, temp_db_url
from pipeline.db import connect
from pipeline.schema import migrate
from pipeline.transform.run import run_transform

TABLES = ["staging_events", "fact_sku_market_daily", "dim_product", "translation_cache"]


class TestIdempotency(unittest.TestCase):
    def _counts(self, conn):
        return {t: conn.fetchone(f"SELECT COUNT(*) FROM {t}")[0] for t in TABLES}

    def test_repeated_runs_keep_counts_stable(self):
        conn = connect(temp_db_url())
        migrate(conn)

        # Ingest twice up front: re-landing the same entities must not append.
        ingest_all(conn)
        ingest_all(conn)

        run_transform(conn, base_currency="USD")
        baseline = self._counts(conn)

        # A second transform over identical staging changes nothing.
        run_transform(conn, base_currency="USD")
        self.assertEqual(baseline, self._counts(conn))

        # A further ingest plus transform cycle is still stable.
        ingest_all(conn)
        run_transform(conn, base_currency="USD")
        self.assertEqual(baseline, self._counts(conn))

        # Sanity: the pipeline actually produced data.
        self.assertGreater(baseline["fact_sku_market_daily"], 0)
        self.assertGreater(baseline["translation_cache"], 0)
        conn.close()

    def test_warm_transform_performs_no_translations(self):
        conn = connect(temp_db_url())
        migrate(conn)
        ingest_all(conn)

        first = run_transform(conn, base_currency="USD")
        self.assertGreater(first["translations_performed"], 0)

        second = run_transform(conn, base_currency="USD")
        self.assertEqual(second["translations_performed"], 0)
        self.assertEqual(second["translator_calls"], 0)
        conn.close()


if __name__ == "__main__":
    unittest.main()
