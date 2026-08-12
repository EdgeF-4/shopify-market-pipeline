# Shopify Multi-Market Pipeline

I built this as a compact, runnable example of the data plumbing a
multi-market storefront needs once orders, product catalogues, ad spend, and
reviews stop agreeing on currency, language, identifiers, and timing.

In 30 seconds: it lands replayable raw events, reconciles them into one daily
SKU-and-market fact table, caches localization work, and serves the result to a
small dashboard. The bundled path is synthetic and fully offline.

## Quickstart: 60-second offline demo

Run the complete ingest, reconciliation, localization, metrics, and replay path
with Python 3 and the bundled synthetic dataset:

```sh
./demo.sh
```

No API keys, packages, containers, or network access are needed. The demo uses
a disposable SQLite database and removes it when finished. Expected output is:

```text
[1/4] Capture raw records from four independent source adapters
[2/4] Normalize currency, reconcile sources, and localize titles
[3/4] Produce dashboard-ready commercial metrics
  TOTAL        2      3       116.88         36.20  3.23
[4/4] Replay the same batch to prove idempotency and cache reuse
  row counts unchanged: yes
  new translations:     0
```

Everything in the default walkthrough runs offline. The sources are mock
adapters reading committed seed data, so it needs no account, key, or network
call.

![Dashboard preview](docs/dashboard.png)

## What it does

- Ingests four sources (Shopify orders, Shopify products, an ad platform, and
  reviews), each on its own schedule, landing raw payloads in a Postgres staging
  table. Orders can also arrive by webhook.
- Transforms staging into a clean modeled table, normalizing currency and
  language per market and reconciling the sources onto one row per market, SKU,
  and day.
- Caches translations per SKU so the same field is never translated twice.
- Serves the modeled data through a thin read API to a static dashboard that
  holds no business logic of its own.

## Architecture

```text
orders -----\
products ----+--> raw staging --> normalize + reconcile --> daily facts
ad spend ----+         |                  |                     |
reviews -----/         |                  +--> translation cache|
                       +--> replayable                          v
                                                        read API --> dashboard
```

The full design is in [ARCHITECTURE.md](ARCHITECTURE.md). The short version:
raw capture (staging) is kept separate from the cleaned model, so the model can
be rebuilt from staging at any time with no source calls, and a bad transform
can never corrupt the captured data.

## Why this is reliable at volume

This is the part I cared about most. Pipelines tend to break not on the first
run but on the hundredth, when something is retried, replayed, or runs twice at
once. Four choices keep it stable as volume grows:

- **Idempotency lives in the database, not in application bookkeeping.** Every
  table keys on a natural key and writes with `INSERT ... ON CONFLICT (key) DO
  UPDATE`. Staging keys on `(source, source_key)`, the modeled fact keys on
  `(market, sku, date)`. A duplicate ingest or a re-run of the transform updates
  rows in place, so row counts are stable no matter how many times a job fires.
  The test suite proves this by running the whole pipeline twice and asserting
  every table count is unchanged.
- **Raw staging is replayable.** Because the original payloads are preserved, I
  can fix a transform bug and rebuild the model without going back to any source.
  A source outage never blocks the transform from running on what already landed.
- **The translation cache makes localization cost proportional to change, not to
  volume.** Localizing the same product titles on every run wastes time and, with
  a real translation API, money. The cache keys on `(sku, field, target_lang)`
  and stores a hash of the source text, so an unchanged field is served from
  cache and the translator is never called again. A warm second run does zero
  translations, which the tests verify.
- **The read path does not scale with raw event volume.** The dashboard reads
  fixed queries over the modeled table, never the raw event stream, so adding
  more raw history does not slow the dashboard down.

## Data model

| Table | Natural key | Holds |
| --- | --- | --- |
| `staging_events` | `(source, source_key)` | raw payload per source entity |
| `fact_sku_market_daily` | `(market, sku, event_date)` | reconciled units, revenue (local and base), ad spend, impressions, clicks, reviews |
| `dim_product` | `sku` | base title and category |
| `translation_cache` | `(sku, field, target_lang)` | localized value plus source hash |

## Quickstart with Docker

From a local checkout:

```sh
docker compose up --build
```

This starts Postgres, migrates the schema, runs one ingest and transform pass
over the seed data, and serves the dashboard. Open <http://localhost:8099>.

## Quickstart without Docker (offline, standard library only)

No third party packages are needed for the offline path; it uses sqlite3 and the
standard library `http.server`.

```sh
python3 -m pipeline.cli all      # init, ingest the seeds, transform (writes ./data/pipeline.db)
python3 -m pipeline.cli serve    # serve the dashboard on http://127.0.0.1:8099
```

Secrets, if you later wire in real sources, go in `config.json` (copy it from
`config.example.json` and `chmod 600` it). That file is git ignored and never
committed. In offline mock mode no secrets are read.

## Tests

```sh
sh scripts/run_tests.sh
```

The suite runs on the standard library alone, with no network and no database
container, so it passes from a clean checkout. It covers currency conversion,
normalization, reconciliation, the translation cache, the idempotency guarantee,
and an offline end to end run that serves the API and posts an order webhook.

## Honest limitations

- The committed adapters and payloads are mocks. Real commerce, advertising,
  review, and translation integrations still need authentication, pagination,
  rate-limit handling, and provider-specific failure recovery.
- FX rates are static demonstration data, not a financial source of truth.
- The local scheduler is a registry and worker example, not a distributed job
  system with leases, backpressure, or operational alerting.
- The dashboard is intentionally small. It demonstrates the modeled read path,
  not a complete analytics product or production access-control layer.

## API

| Method | Path | Returns |
| --- | --- | --- |
| GET | `/` | the static dashboard |
| GET | `/api/health` | service status and modeled row count |
| GET | `/api/metrics` | per market roll ups, totals, and enriched product rows |
| POST | `/webhook/orders` | lands a pushed order into staging (same path as the scheduled worker) |

## Project layout

```
pipeline/        config, db abstraction, schema, FX
pipeline/ingest  source adapters, the landing worker, the schedule registry
pipeline/transform  normalize, reconcile, translate, run
pipeline/api     the read API and webhook
dashboard/       static HTML, CSS, and JS
seeds/           committed mock payloads, one file per source
tests/           the offline test suite
scripts/         test runner, container entrypoint, preview renderer, publish
```

## License

MIT. See [LICENSE](LICENSE).
