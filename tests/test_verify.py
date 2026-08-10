"""The executable README contract is measured rather than hand asserted."""
import tempfile
import unittest

from tests._helpers import SEEDS_DIR
from pipeline.ingest.worker import IngestError
from pipeline.verify import EXPECTED_COUNTS, run_verification


class TestVerify(unittest.TestCase):
    def test_committed_dataset_satisfies_public_contract(self):
        result = run_verification(SEEDS_DIR, "USD", ["US", "DE", "FR", "JP"])

        self.assertEqual(result["staging_rows"], EXPECTED_COUNTS["staging_events"])
        self.assertEqual(result["fact_rows"], EXPECTED_COUNTS["fact_sku_market_daily"])
        self.assertTrue(result["row_counts_stable"])
        self.assertEqual(result["warm_translations_performed"], 0)
        self.assertTrue(result["signed_webhook_landed"])
        self.assertTrue(all(result["checks"].values()))

    def test_missing_contract_input_fails_with_recovery_step(self):
        missing_dir = tempfile.mkdtemp(prefix="smp_verify_missing_")

        with self.assertRaises(IngestError) as raised:
            run_verification(missing_dir, "USD", ["US"])

        self.assertIn("rolled back", str(raised.exception))
        self.assertIn("retry", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
