# Shopify Multi-Market Pipeline

A runnable reference pipeline for commerce data teams that need one daily view
of orders, catalog data, ad spend, and reviews across markets. It demonstrates
source landing, idempotent modeled facts, localization caching, a signed order
webhook, a read API, and a static dashboard.

This is an offline reference implementation. The four adapters read committed
seed data. It is not a live Shopify connector or a production deployment.

![Dashboard preview](docs/dashboard.png)

## What a five-minute run proves

| Capability | Evidence you can run | Boundary |
| --- | --- | --- |
| Four-source ingest | `python3 -m pipeline.cli all` lands 33 seed records | Adapters are mocks |
| Per-market reconciliation | The run produces 18 daily fact rows across four markets | FX rates are illustrative and static |
| Retry safety | A second `all` run keeps every table count stable | Concurrent workers are not load tested |
| Translation cache | The first run performs 12 translations and the second performs 0 | Translator is an offline glossary |
| Dashboard and API | `/api/health` and `/api/metrics` read the modeled tables | No user authentication or tenancy |
| Order webhook | A valid HMAC-signed body lands through the shared ingest path | Disabled until a secret is configured |

## Quickstart with Docker

The first build downloads container images and the Postgres driver.

```sh
SMP_API_PORT=18098 docker compose up --build
```

In a second terminal:

```sh
curl http://127.0.0.1:18098/api/health
```

Open <http://127.0.0.1:18098>. The stack starts Postgres, creates the schema,
lands the seed snapshots, runs one transform, and starts the dashboard.

If 18098 is already in use, choose another value for `SMP_API_PORT` in both
commands. The host port is bound to loopback only.

## Quickstart without Docker

This path is verified with Python 3.12 and uses only the standard library. It
makes no external network request and writes `./data/pipeline.db`.

```sh
python3 -m pipeline.cli all
SMP_API_PORT=18097 python3 -m pipeline.cli serve
```

Open <http://127.0.0.1:18097>.

## What the pipeline does

1. Each mock adapter lands the latest JSON snapshot for a source entity.
2. The transform normalizes market, date, and static FX values.
3. Orders, ads, and reviews reconcile onto `(market, sku, event_date)`.
4. Product titles are cached per SKU, field, and target language.
5. The API calculates rollups from modeled tables and returns JSON.
6. The static dashboard renders the API response without aggregating it again.

`staging_events` is a latest-state landing table, not an append-only event log.
The configured source cadences are metadata only. This repository does not run a
background scheduler.

## Data model

| Table | Natural key | Holds |
| --- | --- | --- |
| `staging_events` | `(source, source_key)` | Latest JSON snapshot per source entity |
| `fact_sku_market_daily` | `(market, sku, event_date)` | Reconciled sales, ads, and reviews |
| `dim_product` | `sku` | Base title and category |
| `translation_cache` | `(sku, field, target_lang)` | Localized text plus source hash |

Upserts make sequential retries idempotent for the included dataset. Re-running
the transform recomputes and updates rows from the current staging snapshot.

## API

| Method | Path | Result |
| --- | --- | --- |
| GET | `/` | Static dashboard |
| GET | `/api/health` | Service status and modeled row count |
| GET | `/api/metrics` | Market rollups, totals, and localized product rows |
| POST | `/webhook/orders` | Validates and lands one signed order snapshot |

Webhook ingestion is disabled by default. Set `SMP_WEBHOOK_SECRET` in the server
environment to enable it. Send the base64 encoded HMAC-SHA256 of the exact request
body in `X-Webhook-Hmac-Sha256`.

Requests must use `application/json` and are limited to 1 MiB by default. Change
the limit with `SMP_MAX_WEBHOOK_BYTES`.

## Tests

```sh
sh scripts/run_tests.sh
```

The suite uses the standard library and temporary SQLite databases. It covers FX,
normalization, reconciliation, caching, repeated runs, API responses, security
headers, webhook authentication, input validation, and body-size limits.

## Security defaults

| Control | Default |
| --- | --- |
| Container host binding | Loopback only |
| Application container user | Unprivileged UID 10001 |
| Application filesystem | Read only, with a temporary `/tmp` mount |
| Linux capabilities | Dropped |
| Webhook | Disabled without an owner-managed secret |
| Browser response headers | CSP, frame denial, no sniffing, no referrer |

The Docker images and declared Python packages are pinned for reproducible
builds. `config.json` remains ignored if local configuration is needed.

## Deliberate limits

This repository does not include live OAuth or source API adapters, retained raw
history, a scheduler daemon, current FX feeds, multi-tenant access control,
rate limiting, observability, or production load evidence. Money uses floating
point values because this is a reference dataset, not a settlement system.

These are deployment requirements, not hidden capabilities.

## Project layout

```text
pipeline/             config, data access, schema, ingest, transform, and API
dashboard/            static HTML, CSS, and JavaScript
seeds/                committed mock payloads
tests/                offline unit and end-to-end suite
scripts/              test runner, container entrypoint, and local preflight
docs/                 architecture and dashboard previews
```

The component-level design is in [ARCHITECTURE.md](ARCHITECTURE.md).

## License

MIT. See [LICENSE](LICENSE).
