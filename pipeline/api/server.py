"""Thin read API and static dashboard server (standard library only).

The API runs a fixed set of read only queries against the modeled tables and
returns JSON. All aggregation (per market roll ups, ROAS, weighted rating,
title localization) happens here, server side, so the dashboard holds no
business logic. The order webhook lands a pushed payload through the same
staging upsert the scheduled worker uses.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ..db import connect
from ..ingest.worker import land
from ..transform.normalize import BASE_LANG, market_language

_DASHBOARD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "dashboard")
_STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def query_metrics(conn, base_currency: str) -> dict:
    """Per market roll ups plus enriched product rows, all from the modeled tables."""
    market_rows = conn.fetchall(
        """SELECT market,
                  SUM(gross_revenue_base) AS revenue_base,
                  SUM(ad_spend_base)      AS ad_spend_base,
                  SUM(units_sold)         AS units,
                  SUM(order_count)        AS orders,
                  SUM(impressions)        AS impressions,
                  SUM(clicks)             AS clicks,
                  SUM(avg_rating * review_count) AS rating_weighted,
                  SUM(review_count)       AS review_count
             FROM fact_sku_market_daily
            GROUP BY market
            ORDER BY market"""
    )

    def roas(rev, spend):
        return round(rev / spend, 2) if spend else None

    markets = []
    totals = {"revenue_base": 0.0, "ad_spend_base": 0.0, "units": 0, "orders": 0}
    for r in market_rows:
        revenue = round(float(r[1] or 0), 2)
        spend = round(float(r[2] or 0), 2)
        review_count = int(r[8] or 0)
        avg_rating = round(float(r[7] or 0) / review_count, 2) if review_count else None
        markets.append(
            {
                "market": r[0],
                "revenue_base": revenue,
                "ad_spend_base": spend,
                "units": int(r[3] or 0),
                "orders": int(r[4] or 0),
                "impressions": int(r[5] or 0),
                "clicks": int(r[6] or 0),
                "roas": roas(revenue, spend),
                "avg_rating": avg_rating,
            }
        )
        totals["revenue_base"] += revenue
        totals["ad_spend_base"] += spend
        totals["units"] += int(r[3] or 0)
        totals["orders"] += int(r[4] or 0)
    totals["revenue_base"] = round(totals["revenue_base"], 2)
    totals["ad_spend_base"] = round(totals["ad_spend_base"], 2)
    totals["roas"] = roas(totals["revenue_base"], totals["ad_spend_base"])

    # Title localization lookup: (sku, lang) -> translated text.
    cache = {
        (row[0], row[1]): row[2]
        for row in conn.fetchall(
            "SELECT sku, target_lang, translated_text FROM translation_cache WHERE field = 'title'"
        )
    }

    fact_rows = conn.fetchall(
        """SELECT f.market, f.sku, d.base_title, f.event_date, f.units_sold,
                  f.order_count, f.gross_revenue_local, f.local_currency,
                  f.gross_revenue_base, f.ad_spend_base, f.review_count, f.avg_rating
             FROM fact_sku_market_daily f
             LEFT JOIN dim_product d ON f.sku = d.sku
            ORDER BY f.market, f.sku, f.event_date"""
    )
    rows = []
    for r in fact_rows:
        market, sku, base_title = r[0], r[1], r[2]
        lang = market_language(market)
        title = base_title if (lang == BASE_LANG or base_title is None) else cache.get((sku, lang), base_title)
        rows.append(
            {
                "market": market,
                "sku": sku,
                "title": title,
                "event_date": r[3],
                "units_sold": int(r[4] or 0),
                "order_count": int(r[5] or 0),
                "gross_revenue_local": round(float(r[6] or 0), 2),
                "local_currency": r[7],
                "gross_revenue_base": round(float(r[8] or 0), 2),
                "ad_spend_base": round(float(r[9] or 0), 2),
                "review_count": int(r[10] or 0),
                "avg_rating": r[11],
            }
        )

    return {
        "base_currency": base_currency,
        "generated_at": _now_iso(),
        "markets": markets,
        "totals": totals,
        "rows": rows,
    }


def _make_handler(cfg):
    database_url = cfg["database_url"]
    base_currency = cfg["base_currency"]

    class Handler(BaseHTTPRequestHandler):
        server_version = "ShopifyMarketPipeline/1.0"

        def log_message(self, *args):
            pass  # quiet by default

        def _send_json(self, obj, status=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_static(self, path):
            name, content_type = _STATIC_FILES[path]
            full = os.path.join(_DASHBOARD_DIR, name)
            try:
                with open(full, "rb") as fh:
                    body = fh.read()
            except FileNotFoundError:
                self._send_json({"error": "not found"}, 404)
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in _STATIC_FILES:
                self._send_static(path)
                return
            if path == "/api/health":
                conn = connect(database_url)
                try:
                    n = conn.fetchone("SELECT COUNT(*) FROM fact_sku_market_daily")[0]
                finally:
                    conn.close()
                self._send_json({"status": "ok", "modeled_rows": n})
                return
            if path == "/api/metrics":
                conn = connect(database_url)
                try:
                    self._send_json(query_metrics(conn, base_currency))
                finally:
                    conn.close()
                return
            self._send_json({"error": "not found", "path": path}, 404)

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path != "/webhook/orders":
                self._send_json({"error": "not found", "path": path}, 404)
                return
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b"{}"
            try:
                order = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send_json({"error": "invalid JSON"}, 400)
                return
            if "id" not in order:
                self._send_json({"error": "order needs an id"}, 400)
                return
            conn = connect(database_url)
            try:
                land(
                    conn,
                    "shopify_orders",
                    order["id"],
                    order.get("market"),
                    order,
                    order.get("updated_at") or order.get("created_at"),
                    "webhook",
                )
                conn.commit()
            finally:
                conn.close()
            self._send_json(
                {"landed": order["id"], "source": "shopify_orders", "note": "run transform to model it"},
                202,
            )

    return Handler


def serve(cfg) -> None:
    host = cfg.get("api_host", "127.0.0.1")
    port = int(cfg.get("api_port", 8099))
    httpd = ThreadingHTTPServer((host, port), _make_handler(cfg))
    print(f"serving on http://{host}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        httpd.shutdown()
