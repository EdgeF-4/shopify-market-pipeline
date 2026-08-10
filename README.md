# Shopify Multi-Market Pipeline

Shopify Multi-Market Pipeline is a deterministic offline contract harness for
commerce data engineers evaluating how to reconcile orders, catalog data, ad
spend, and reviews before wiring live APIs. It exists so that team can prove the
data model, retry boundary, localization cache, signed webhook, and read model in
minutes without credentials or a connector platform. Choose a production
connector instead when you need live extraction.

The four adapters read committed seed data. This repository is not a live
Shopify connector and is not a production deployment.

![Dashboard preview](docs/dashboard.png)

## Five-minute proof

You need Python 3.10 or newer. The proof path has no package install and makes no
external network request.

```sh
python3 --version
python3 -m pipeline.cli verify
```

The second command uses an isolated in-memory database. It exits nonzero if any
public contract fails. A passing run prints:

```text
offline contract: PASS
sources: 4
staging rows: 33
modeled fact rows: 18
products: 4
translation cache rows: 12
market rollups: 4
warm translations performed: 0
retry row counts stable: true
signed webhook landing: true
```

To start the visible demo:

```sh
python3 -m pipeline.cli all
SMP_API_PORT=18097 python3 -m pipeline.cli serve
```

In a second terminal:

```sh
curl http://127.0.0.1:18097/api/health
curl http://127.0.0.1:18097/api/metrics
curl http://127.0.0.1:18097/
```

Open <http://127.0.0.1:18097>. The local run writes
`./data/pipeline.db`.

## Capability proof index

- Four-source landing, the 33-row count, 18 reconciled facts, and four market
  rollups are checked by `python3 -m pipeline.cli verify`.
- Sequential retry safety and the warm translation count are checked by
  `python3 -m pipeline.cli verify`.
- The dashboard and both read endpoints are exercised by the three `curl`
  commands in the five-minute proof.
- The HMAC check and shared landing primitive are checked by
  `python3 -m pipeline.cli verify`.
- The actual signed HTTP webhook route is checked by this focused command:

```sh
python3 -m unittest \
  tests.test_end_to_end.TestEndToEnd.test_order_webhook_lands_via_shared_path -v
```

- Every documented failure class is covered by the full test command:

```sh
sh scripts/run_tests.sh
```

## Docker and Postgres path

The first build downloads the pinned images and Postgres driver.

```sh
SMP_API_PORT=18098 docker compose up --build
```

In a second terminal:

```sh
curl http://127.0.0.1:18098/api/health
```

The stack starts Postgres, creates the schema, lands one snapshot from each seed
source, runs one transform, and serves the dashboard. The database is not
published to the host.

Inspect the applied container controls with:

```sh
docker compose config
```

The app binds to host loopback, runs as UID 10001, uses a read-only root
filesystem plus temporary `/tmp`, drops Linux capabilities, and enables
`no-new-privileges`. The database image starts directly as its built-in UID 70,
uses the same capability and privilege restrictions, keeps writes on its data
volume and temporary filesystems, and omits the unused privilege-drop helper.

## What the pipeline does

1. Each adapter atomically upserts one source snapshot by natural key.
2. A failed source batch rolls back. Previously completed sources stay committed.
3. The transform normalizes market, date, and committed static FX values.
4. Orders, ads, and reviews reconcile onto `(market, sku, event_date)`.
5. Product titles cache by SKU, field, target language, and source hash.
6. The API calculates rollups from modeled tables.
7. The static dashboard renders the API payload without aggregating it again.

`staging_events` is a latest-state landing table. It is not an append-only event
log. The configured cadences are metadata. This repository does not run a
background scheduler.

## Data model

- `staging_events` keys on `(source, source_key)` and keeps the latest payload.
- `fact_sku_market_daily` keys on `(market, sku, event_date)`.
- `dim_product` keys on `sku`.
- `translation_cache` keys on `(sku, field, target_lang)`.

The verification command proves that sequential reruns keep all four table
counts stable for the committed dataset.

## API and webhook contract

- `GET /` serves the static dashboard.
- `GET /api/health` returns service status and the modeled row count.
- `GET /api/metrics` returns market rollups and localized product rows.
- `POST /webhook/orders` validates and lands one order snapshot.

Webhook ingestion is disabled by default. Set `SMP_WEBHOOK_SECRET` in the server
environment to enable it. Put the base64 encoded HMAC-SHA256 of the exact raw
body in `X-Webhook-Hmac-Sha256`.

Requests must use `application/json`. The default body limit is 1 MiB. Change it
with `SMP_MAX_WEBHOOK_BYTES`.

## Failure guide

### A seed directory is missing

Run the failure deliberately:

```sh
SMP_SEEDS_DIR=./missing-seeds python3 -m pipeline.cli verify
```

Expected error: the source ingest was rolled back and the missing file is named.

Cause: `SMP_SEEDS_DIR` does not contain all four JSON seed files.

Fix: unset `SMP_SEEDS_DIR`, or point it at a complete seed directory, then rerun
`python3 -m pipeline.cli verify`.

### A source name is invalid

Run the failure deliberately:

```sh
DATABASE_URL=:memory: python3 -m pipeline.cli ingest --source inventory
```

Expected error: `unknown source 'inventory'` followed by the valid source names.

Cause: `inventory` is not registered in `pipeline/ingest/scheduler.py`.

Fix: choose one of the names in the error and rerun the command.

### The database cannot be opened

Run the failure deliberately on Linux or in the project container:

```sh
DATABASE_URL=sqlite:////dev/null/pipeline.db python3 -m pipeline.cli init
```

Expected error: `the SQLite database cannot be opened` with a writable-path
recovery step.

Cause: `/dev/null` cannot contain a database file.

Fix: unset `DATABASE_URL`, or set it to a writable SQLite path, then rerun
`python3 -m pipeline.cli init`.

### The API port is already in use

Run `serve` twice with the same port:

```sh
SMP_API_PORT=18097 python3 -m pipeline.cli serve
```

Expected error on the second process: `cannot listen` followed by the exact
recovery action.

Cause: only one process can listen on a host port.

Fix: set `SMP_API_PORT` to an unused port and rerun both the server and `curl`
commands with that value.

### A webhook request is rejected

Every webhook error response contains `error` and `next`. Prove the missing
signature, wrong content type, invalid body, body limit, disabled secret, and
unreachable database paths with:

```sh
python3 -m unittest tests.test_end_to_end.TestEndToEnd -v
```

## Design decision and tradeoff

Decision: this project keeps an executable offline contract and commits each
source batch atomically.

Rejected alternative: present the mocks as a thin live connector, or wrap all
sources in one cross-source transaction.

Tradeoff: the repository stays credential-free, deterministic, and easy to
inspect. A failed source can be retried without losing completed source work.
The cost is that completed sources can represent different snapshot times, and
the project does not demonstrate pagination, incremental state, rate limits, or
live API recovery.

## What this does not do and who should not use it

This repository does not include live OAuth, source API adapters, retained raw
history, a scheduler daemon, current FX feeds, decimal settlement arithmetic,
multi-tenant access control, rate limiting, observability, concurrent-worker
evidence, or production load evidence.

Do not use it to move production data, calculate settlement amounts, or meet a
service-level objective. Use it when you need a small executable reference for
data contracts, source-level rollback, idempotent upserts, and read-model
boundaries.

## Dependencies and security checks

The local pipeline, dashboard, API, verification command, and full test suite
use the Python standard library. The Postgres container path adds only the exact
runtime pins in `requirements.txt`. The Dockerfile uses an exact current `pip`
version to build those packages, then removes the installer from the runtime
image because the service never installs packages after build.

Review the exact declarations and build them with:

```sh
sed -n '1,120p' requirements.txt
sed -n '1,160p' Dockerfile
sed -n '1,120p' Dockerfile.postgres
docker compose build
```

No dependency is intentionally held below its current compatible release.
`config.json` stays ignored. The webhook stays disabled without an
owner-managed secret. Browser responses include CSP, frame denial, no sniffing,
and no-referrer headers. The end-to-end tests assert those headers.

## Project layout

```text
pipeline/             config, data access, ingest, transform, API, verification
dashboard/            static HTML, CSS, and JavaScript
seeds/                committed mock payloads
tests/                offline unit, failure, and end-to-end suite
scripts/              test runner, container entrypoint, and local preflight
docs/                 architecture and dashboard previews
Dockerfile*           pinned app and non-root Postgres images
```

See [ARCHITECTURE.md](ARCHITECTURE.md) for component boundaries.

## License

MIT. See [LICENSE](LICENSE).
