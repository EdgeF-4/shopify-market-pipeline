"""Offline end to end: build from seeds, serve, and exercise the API and webhook."""
import json
import unittest
import urllib.request
from http.server import ThreadingHTTPServer
from threading import Thread

from tests._helpers import build_populated, fresh_config, temp_db_url
from pipeline.api.server import _make_handler
from pipeline.db import connect


class TestEndToEnd(unittest.TestCase):
    def setUp(self):
        self.db_url = temp_db_url()
        build_populated(self.db_url)
        self.cfg = fresh_config(self.db_url)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(self.cfg))
        self.port = self.httpd.server_address[1]
        self.thread = Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.httpd.shutdown()
        self.thread.join(timeout=5)
        self.httpd.server_close()

    def _url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def _get(self, path):
        with urllib.request.urlopen(self._url(path), timeout=5) as resp:
            return resp.status, resp.read()

    def test_health(self):
        status, body = self._get("/api/health")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["status"], "ok")
        self.assertGreater(payload["modeled_rows"], 0)

    def test_metrics_shape_and_localization(self):
        status, body = self._get("/api/metrics")
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["base_currency"], "USD")
        self.assertTrue(data["markets"])
        self.assertGreater(data["totals"]["revenue_base"], 0)
        # German market rows carry the localized title from the translation cache.
        de_titles = [r["title"] for r in data["rows"] if r["market"] == "DE" and r["sku"] == "SKU-AURA-01"]
        self.assertIn("Aura Seiden-Kissenbezug", de_titles)
        # US rows keep the English base title (no translation).
        us_titles = [r["title"] for r in data["rows"] if r["market"] == "US" and r["sku"] == "SKU-AURA-01"]
        self.assertIn("Aura Silk Pillowcase", us_titles)

    def test_dashboard_is_served(self):
        status, body = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Multi-Market", body)

    def test_order_webhook_lands_via_shared_path(self):
        order = {
            "id": "ord_e2e_1",
            "market": "US",
            "currency": "USD",
            "updated_at": "2026-06-21T00:00:00Z",
            "line_items": [{"sku": "SKU-AURA-01", "quantity": 1, "price": 39.0}],
        }
        req = urllib.request.Request(
            self._url("/webhook/orders"),
            data=json.dumps(order).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            self.assertEqual(resp.status, 202)
            self.assertEqual(json.loads(resp.read())["landed"], "ord_e2e_1")

        conn = connect(self.db_url)
        row = conn.fetchone(
            "SELECT batch_id FROM staging_events WHERE source = 'shopify_orders' AND source_key = ?",
            ("ord_e2e_1",),
        )
        conn.close()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "webhook")


if __name__ == "__main__":
    unittest.main()
