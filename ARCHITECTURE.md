# Architecture

A multi-market Shopify brand pulls data from several systems that do not agree
on currency, language, identifiers, or timing. This pipeline lands every source
as raw payloads, then reconciles them into one clean per market table that the
rest of the business can read without knowing any of that mess.

## Data flow

```
sources (mock adapters)        staging (raw)            modeled (clean)        read API        dashboard
-----------------------        -------------            ---------------        --------        ---------
shopify orders     \                                                          /-- /api/metrics
shopify products    \-- ingest --> staging_events --> transform --> fact_sku_market_daily      static
ad platform         /   (upsert     (one row per       (normalize,    dim_product   --> JSON --> HTML + JS
reviews            /     by natural  source entity,     reconcile,     translation                (no business
                         key)        latest raw JSON)   idempotent      cache                       logic)
                                                        upsert)
```

Each stage has one job and a clear boundary:

1. **Ingest** writes exactly what a source returned into `staging_events`, one
   row per source entity, keyed by `(source, source_key)`. Re-ingesting the same
   entity updates that one row instead of appending, so a replay never grows the
   table. The raw JSON is preserved so any transform bug can be fixed and replayed
   without re-fetching from the source.
2. **Transform** reads staging, normalizes each market onto common units, joins
   the sources per `(market, sku, date)`, and upserts the result into the modeled
   table on that natural key. Running it twice produces the same rows.
3. **Read API** runs a small number of fixed read only queries against the modeled
   table and returns JSON. It contains no aggregation logic of its own.
4. **Dashboard** fetches that JSON and renders it. It does no math and holds no
   business rules.

## Why staging is separate from modeled

Mixing raw capture with cleaning is the usual reason a pipeline cannot be safely
re-run. Keeping them apart gives three properties that matter at volume:

* **Replayability.** The modeled table can be rebuilt from staging at any time
  with no source calls, because the raw payloads are still there.
* **Isolation of failure.** A bad transform never corrupts the captured data, and
  a source outage never blocks the transform from running on what already landed.
* **Independent cadence.** Orders, products, ad spend, and reviews each move at
  their own schedule (or arrive by webhook) and land independently.

## Idempotency

Idempotency is enforced at the database, not in application bookkeeping. Both
tables key on a natural key and use an upsert:

```
INSERT INTO <table> (...natural key..., ...payload...)
VALUES (?, ?, ...)
ON CONFLICT (<natural key>) DO UPDATE SET <payload columns> = excluded.<...>
```

* `staging_events` key: `(source, source_key)`.
* `fact_sku_market_daily` key: `(market, sku, event_date)`.
* `dim_product` key: `sku`.
* `translation_cache` key: `(sku, field, target_lang)`.

Because the conflict target is a real unique constraint, a duplicate ingest or a
re-run of the transform updates rows in place. Row counts are stable across runs.
The test suite proves this by running the full pipeline twice and asserting every
table count is unchanged.

## Per market normalization and reconciliation

Markets differ on three axes, all resolved in the transform stage:

* **Currency.** Each market reports revenue in its local currency. A static FX
  table (committed, offline) converts every amount to the base currency (USD) so
  markets are comparable. The local amount and currency are also kept.
* **Identity.** Orders, ad rows, and reviews reference products by SKU. The
  transform reconciles them onto `(market, sku, event_date)` so revenue, ad spend,
  and review signal for the same product and day land on one row.
* **Language.** Product fields (title) are localized per market through the
  translation cache described below.

The modeled `fact_sku_market_daily` row carries, per market and SKU and day:
units sold, order count, gross revenue in local currency, gross revenue in the
base currency, ad spend, impressions, clicks, review count, and average rating.

## Translation cache

Localizing the same product title every run wastes time and, against a real
translation API, money. `translation_cache` keys on `(sku, field, target_lang)`
and stores the translated value plus a hash of the source text. The transform
asks the cache before calling the translator:

* **Hit** (source hash unchanged): the cached value is used and the translator is
  not called.
* **Miss** (new SKU, field, or changed source text): the translator runs once and
  the result is written back.

This means the same field is never re-translated. The mock translator counts its
calls so the test suite can assert that a second run performs zero translations.

## Backends

The data layer (`pipeline/db.py`) presents one API over two backends:

* **Postgres** via psycopg, used by the docker compose stack. Raw payloads use
  `JSONB`.
* **sqlite3** from the standard library, used for local runs and the full test
  suite, so tests need no network, no container, and no extra packages.

All SQL is written once with `?` placeholders and `ON CONFLICT ... DO UPDATE SET
col = excluded.col`, both supported by each backend. Every table keys on a
natural key, so the DDL is portable with only the JSON column type differing.

## Scheduling and webhooks

`pipeline/ingest/scheduler.py` holds each source cadence (see `config.json`).
Orders also accept a webhook: the read API exposes `POST /webhook/orders`, which
lands a pushed order payload straight into staging, the same upsert the scheduled
worker uses. Scheduled poll and webhook push share one landing path, so an order
that arrives both ways is stored once.

## Components

| Path | Responsibility |
| --- | --- |
| `pipeline/config.py` | Load config.json plus env overrides |
| `pipeline/db.py` | Backend abstraction, placeholder translation, upsert helpers |
| `pipeline/schema.py` | Portable DDL for staging, modeled, and cache tables |
| `pipeline/fx.py` | Static FX table and currency conversion |
| `pipeline/ingest/adapters/` | One mock adapter per source, reading seed payloads |
| `pipeline/ingest/worker.py` | Land a source's payloads in staging (upsert) |
| `pipeline/ingest/scheduler.py` | Per source cadence registry |
| `pipeline/transform/normalize.py` | Currency, market code, and time normalization |
| `pipeline/transform/translate.py` | Mock translator and the translation cache |
| `pipeline/transform/reconcile.py` | Join sources into modeled rows |
| `pipeline/transform/run.py` | Full transform: staging to modeled, idempotent |
| `pipeline/api/server.py` | Thin read API plus static dashboard and order webhook |
| `pipeline/cli.py` | init, ingest, transform, serve, all |
| `dashboard/` | Static HTML and JS that reads the API |
| `seeds/` | Committed mock payloads, one file per source |

## Reliability at volume

* Database enforced idempotency means retries, replays, and overlapping schedules
  cannot double count.
* Raw staging is replayable, so transform logic can change without re-fetching.
* The translation cache makes localization cost proportional to new or changed
  content, not to total volume or run count.
* The read path is fixed queries over a modeled table, so dashboard load does not
  scale with raw event volume.
