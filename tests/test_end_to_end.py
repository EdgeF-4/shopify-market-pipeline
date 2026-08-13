"""Offline end to end: build from seeds, serve, and exercise the API and webhook."""
import base64
import hashlib
import hmac
import json
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from threading import Thread
from unittest import mock

from tests._helpers import build_populated, fresh_config, temp_db_url
from pipeline.api.server import _make_handler
from pipeline.db import DatabaseConnectionError, connect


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
            return resp.status, resp.read(), resp.headers

    def _signature(self, body):
        return base64.b64encode(
            hmac.new(
                self.cfg["webhook_secret"].encode("utf-8"),
                body,
                hashlib.sha256,
            ).digest()
        ).decode("ascii")

    def _post(self, body, *, content_type="application/json", signature=None):
        headers = {"Content-Type": content_type}
        if signature is not None:
            headers["X-Webhook-Hmac-Sha256"] = signature
        request = urllib.request.Request(
            self._url("/webhook/orders"),
            data=body,
            method="POST",
            headers=headers,
        )
        return urllib.request.urlopen(request, timeout=5)

    def test_health(self):
        status, body, headers = self._get("/api/health")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertEqual(payload["status"], "ok")
        self.assertGreater(payload["modeled_rows"], 0)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertNotIn("Python", headers["Server"])

    def test_metrics_shape_and_localization(self):
        status, body, _ = self._get("/api/metrics")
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
        status, body, _ = self._get("/")
        self.assertEqual(status, 200)
        self.assertIn(b"Multi-Market", body)

    def test_unreadable_dashboard_asset_returns_recovery_step(self):
        with mock.patch(
            "pipeline.api.server.open",
            side_effect=PermissionError("private file detail"),
            create=True,
        ):
            with self.assertRaises(urllib.error.HTTPError) as raised:
                self._get("/")

        self.assertEqual(raised.exception.code, 503)
        payload = json.loads(raised.exception.read())
        self.assertEqual(payload["error"], "dashboard asset could not be read")
        self.assertIn("permissions", payload["next"])
        self.assertNotIn("private file detail", json.dumps(payload))

    def test_order_webhook_lands_via_shared_path(self):
        order = {
            "id": "ord_e2e_1",
            "market": "US",
            "currency": "USD",
            "updated_at": "2026-06-21T00:00:00Z",
            "line_items": [{"sku": "SKU-AURA-01", "quantity": 1, "price": 39.0}],
        }
        body = json.dumps(order).encode("utf-8")
        with self._post(body, signature=self._signature(body)) as resp:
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

    def test_order_webhook_rejects_missing_signature(self):
        body = json.dumps({"id": "unsigned"}).encode("utf-8")
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self._post(body)
        self.assertEqual(raised.exception.code, 401)
        self.assertIn("next", json.loads(raised.exception.read()))

    def test_order_webhook_rejects_wrong_content_type(self):
        body = json.dumps({"id": "wrong-content-type"}).encode("utf-8")
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self._post(body, content_type="text/plain", signature=self._signature(body))
        self.assertEqual(raised.exception.code, 415)
        self.assertIn("next", json.loads(raised.exception.read()))

    def test_order_webhook_rejects_non_object_json(self):
        body = b"[]"
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self._post(body, signature=self._signature(body))
        self.assertEqual(raised.exception.code, 400)
        self.assertIn("next", json.loads(raised.exception.read()))

    def test_order_webhook_rejects_oversized_body(self):
        body = b"x" * (self.cfg["max_webhook_bytes"] + 1)
        with self.assertRaises(urllib.error.HTTPError) as raised:
            self._post(body, signature=self._signature(body))
        self.assertEqual(raised.exception.code, 413)
        self.assertIn("next", json.loads(raised.exception.read()))

    def test_health_reports_unreachable_database_with_next_step(self):
        with mock.patch(
            "pipeline.api.server.connect",
            side_effect=DatabaseConnectionError("unreachable"),
        ):
            with self.assertRaises(urllib.error.HTTPError) as raised:
                self._get("/api/health")

        self.assertEqual(raised.exception.code, 503)
        payload = json.loads(raised.exception.read())
        self.assertEqual(payload["error"], "database unavailable")
        self.assertIn("DATABASE_URL", payload["next"])

    def test_order_webhook_is_disabled_without_secret(self):
        cfg = dict(self.cfg)
        cfg["webhook_secret"] = None
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(cfg))
        thread = Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        port = httpd.server_address[1]
        body = json.dumps({"id": "disabled"}).encode("utf-8")
        request = urllib.request.Request(
            f"http://127.0.0.1:{port}/webhook/orders",
            data=body,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with self.assertRaises(urllib.error.HTTPError) as raised:
                urllib.request.urlopen(request, timeout=5)
            self.assertEqual(raised.exception.code, 503)
        finally:
            httpd.shutdown()
            thread.join(timeout=5)
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
