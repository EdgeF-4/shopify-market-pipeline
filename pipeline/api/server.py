"""Thin read API and static dashboard server (standard library only).

The API runs a fixed set of read only queries against the modeled tables and
returns JSON. All aggregation (per market roll ups, ROAS, weighted rating,
title localization) happens here, server side, so the dashboard holds no
business logic. The order webhook lands a pushed payload through the same
staging upsert the scheduled worker uses.
"""
from __future__ import annotations

import base64
import errno
import hashlib
import hmac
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


def _valid_webhook_hmac(raw: bytes, secret: str, supplied: str | None) -> bool:
    """Verify a base64 encoded HMAC-SHA256 signature over the exact body."""
    if not supplied:
        return False
    expected = base64.b64encode(
        hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).digest()
    ).decode("ascii")
    return hmac.compare_digest(expected, supplied.strip())


def _listen_failure(exc: OSError, host: str, port: int) -> str:
    if exc.errno == errno.EADDRINUSE:
        return (
            f"cannot listen on {host}:{port}: address already in use; "
            "Next: set SMP_API_PORT to an unused port and retry"
        )
    if exc.errno == errno.EACCES:
        return (
            f"cannot listen on {host}:{port}: permission denied; "
            "Next: choose an allowed unprivileged port or fix bind permissions, then retry"
        )
    return (
        f"cannot listen on {host}:{port}: {type(exc).__name__}; "
        "Next: check SMP_API_HOST and SMP_API_PORT, then retry"
    )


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
    webhook_secret = cfg.get("webhook_secret")
    max_webhook_bytes = int(cfg.get("max_webhook_bytes", 1_048_576))

    class Handler(BaseHTTPRequestHandler):
        server_version = "ShopifyMarketPipeline/1.0"

        def version_string(self):
            return self.server_version

        def log_message(self, *args):
            pass  # quiet by default

        def _send_json(self, obj, status=200):
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(body)

        def _send_problem(self, message, status, next_step, **details):
            payload = {"error": message, "next": next_step}
            payload.update(details)
            self._send_json(payload, status)

        def _send_security_headers(self):
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
                "connect-src 'self'; form-action 'none'; img-src 'self'; object-src 'none'; "
                "script-src 'self'; style-src 'self'",
            )

        def _send_static(self, path):
            name, content_type = _STATIC_FILES[path]
            full = os.path.join(_DASHBOARD_DIR, name)
            try:
                with open(full, "rb") as fh:
                    body = fh.read()
            except OSError as exc:
                if isinstance(exc, FileNotFoundError):
                    self._send_problem(
                        "dashboard asset not found",
                        404,
                        "restore the dashboard directory from the checkout and restart the server",
                    )
                else:
                    self._send_problem(
                        "dashboard asset could not be read",
                        503,
                        "check the dashboard directory permissions, then restart the server and retry",
                    )
                return
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self._send_security_headers()
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path in _STATIC_FILES:
                self._send_static(path)
                return
            if path == "/api/health":
                try:
                    conn = connect(database_url)
                    try:
                        n = conn.fetchone("SELECT COUNT(*) FROM fact_sku_market_daily")[0]
                    finally:
                        conn.close()
                except Exception:
                    self._send_problem(
                        "database unavailable",
                        503,
                        "check DATABASE_URL, run 'python3 -m pipeline.cli init', and retry",
                    )
                    return
                self._send_json({"status": "ok", "modeled_rows": n})
                return
            if path == "/api/metrics":
                try:
                    conn = connect(database_url)
                    try:
                        metrics = query_metrics(conn, base_currency)
                    finally:
                        conn.close()
                except Exception:
                    self._send_problem(
                        "metrics database unavailable",
                        503,
                        "check DATABASE_URL, run 'python3 -m pipeline.cli all', and retry",
                    )
                    return
                self._send_json(metrics)
                return
            self._send_problem(
                "route not found",
                404,
                "use /, /api/health, /api/metrics, or POST /webhook/orders",
                path=path,
            )

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path != "/webhook/orders":
                self._send_problem(
                    "route not found",
                    404,
                    "send order webhooks to /webhook/orders",
                    path=path,
                )
                return
            if not webhook_secret:
                self._send_problem(
                    "webhook disabled",
                    503,
                    "set SMP_WEBHOOK_SECRET in the server environment and restart",
                )
                return
            content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            if content_type != "application/json":
                self._send_problem(
                    "content type must be application/json",
                    415,
                    "set the Content-Type header to application/json and resend the request",
                )
                return
            try:
                length = int(self.headers.get("Content-Length", ""))
            except (TypeError, ValueError):
                self._send_problem(
                    "valid Content-Length required",
                    411,
                    "send the exact request body length in Content-Length and retry",
                )
                return
            if length < 0:
                self._send_problem(
                    "invalid Content-Length",
                    400,
                    "send a non-negative request body length and retry",
                )
                return
            if length > max_webhook_bytes:
                self._send_problem(
                    "request body too large",
                    413,
                    "reduce the payload or raise SMP_MAX_WEBHOOK_BYTES deliberately, then retry",
                )
                return
            raw = self.rfile.read(length)
            if len(raw) != length:
                self._send_problem(
                    "incomplete request body",
                    400,
                    "resend the complete body using its exact Content-Length",
                )
                return
            supplied_hmac = self.headers.get("X-Webhook-Hmac-Sha256")
            if not _valid_webhook_hmac(raw, str(webhook_secret), supplied_hmac):
                self._send_problem(
                    "invalid webhook signature",
                    401,
                    "sign the exact raw body with SMP_WEBHOOK_SECRET using HMAC-SHA256, "
                    "base64 encode it, and resend",
                )
                return
            try:
                order = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                self._send_problem(
                    "invalid JSON",
                    400,
                    "send one valid UTF-8 JSON object and recompute the signature",
                )
                return
            if not isinstance(order, dict):
                self._send_problem(
                    "order must be a JSON object",
                    400,
                    "wrap the order fields in one JSON object and recompute the signature",
                )
                return
            order_id = order.get("id")
            if (
                isinstance(order_id, bool)
                or not isinstance(order_id, (str, int))
                or not str(order_id).strip()
            ):
                self._send_problem(
                    "order needs a non-empty scalar id",
                    400,
                    "add a string or integer id and recompute the signature",
                )
                return
            market = order.get("market")
            if market is not None and not isinstance(market, str):
                self._send_problem(
                    "market must be a string",
                    400,
                    "send market as a string or omit it, then recompute the signature",
                )
                return
            try:
                conn = connect(database_url)
                try:
                    land(
                        conn,
                        "shopify_orders",
                        str(order_id),
                        market,
                        order,
                        order.get("updated_at") or order.get("created_at"),
                        "webhook",
                    )
                    conn.commit()
                finally:
                    conn.close()
            except Exception:
                self._send_problem(
                    "order could not be landed",
                    503,
                    "check DATABASE_URL and schema readiness, then resend the same signed body",
                )
                return
            self._send_json(
                {"landed": str(order_id), "source": "shopify_orders", "note": "run transform to model it"},
                202,
            )

    return Handler


def serve(cfg) -> None:
    host = cfg.get("api_host", "127.0.0.1")
    port = int(cfg.get("api_port", 8099))
    try:
        httpd = ThreadingHTTPServer((host, port), _make_handler(cfg))
    except OSError as exc:
        raise SystemExit(_listen_failure(exc, host, port)) from exc
    httpd.daemon_threads = True
    print(f"serving on http://{host}:{port}")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
