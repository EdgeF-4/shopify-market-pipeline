# Architecture

This reference pipeline turns four committed source snapshots into one daily,
per-market model. SQLite supports the dependency-free local path. Postgres
supports the container path.

## Data flow

```text
mock source snapshots
        |
        v
staging_events                   latest JSON per source key
        |
        v
transform                        normalize, reconcile, cache translations
        |
        +--> dim_product
        +--> translation_cache
        +--> fact_sku_market_daily
                         |
                         v
read API                         SQL rollups plus presentation calculations
                         |
                         v
static dashboard                 renders JSON, no aggregation
```

## Stage boundaries

| Stage | Responsibility | Important limit |
| --- | --- | --- |
| Ingest | Atomically upsert one source batch by natural key | Replaces older state for the same key |
| Transform | Recompute dimensions, facts, and translation cache | Does not prune facts whose natural key disappears |
| Read API | Query modeled tables and calculate totals, ROAS, and localized titles | Reads the full modeled result set |
| Dashboard | Render the API payload with safe text nodes | Provides no authentication or tenancy |

Separating staging and modeled tables protects landed snapshots from transform
writes. A transform can be run again without contacting a source.

This is not retained raw history. `staging_events` stores the latest snapshot for
each `(source, source_key)`.

## Idempotent writes

Every table has a natural primary key and uses `INSERT ... ON CONFLICT ... DO
UPDATE`.

| Table | Natural key |
| --- | --- |
| `staging_events` | `(source, source_key)` |
| `fact_sku_market_daily` | `(market, sku, event_date)` |
| `dim_product` | `sku` |
| `translation_cache` | `(sku, field, target_lang)` |

Repeated sequential runs keep row counts stable for unchanged inputs. The suite
executes that guarantee. Concurrent ingest and transform workers are not load or
race tested.

Each source is its own transaction boundary. Iteration, envelope validation, or
SQL failure rolls back that source before an actionable error is returned.
Sources that committed earlier remain committed. This favors isolated retries
over a cross-source point-in-time snapshot.

## Reconciliation

The transform aggregates orders, ads, and reviews independently. It then joins
the union of their `(market, sku, date)` keys.

Each fact row contains:

| Group | Fields |
| --- | --- |
| Sales | units, order count, local revenue, base revenue |
| Ads | base spend, impressions, clicks |
| Reviews | count, weighted average rating |
| Identity | market, SKU, event date |

FX rates are a committed demonstration table. They are not current market rates.
Financial values use floating point numbers and are not suitable for settlement.

## Translation cache

The cache key is `(sku, field, target_lang)`. It also stores a hash of the source
text.

| State | Action |
| --- | --- |
| Hash unchanged | Return cached text without a translator call |
| Hash changed or missing | Translate once and update the cache |

The included translator is a deterministic glossary. It demonstrates cache
behavior without an external service.

## Database backends

| Backend | Use | JSON storage |
| --- | --- | --- |
| SQLite | Local demo and tests | `TEXT` containing canonical JSON |
| Postgres | Docker Compose demo | `JSONB` |

The database wrapper translates `?` placeholders to the driver format for
Postgres. The full default suite runs against SQLite. The container quickstart
exercises the Postgres path end to end.

## Source cadence

`pipeline/ingest/scheduler.py` maps source names to adapters and exposes cadence
checks. It does not start a worker loop. The CLI runs one source or every source
on demand.

Deployment code would need to call those functions from an external scheduler or
add a supervised worker.

## Executable contract

`python3 -m pipeline.cli verify` runs the complete seed contract in an isolated
in-memory SQLite database. It measures row counts, market rollups, retry
stability, the warm translation cache, and the signed webhook landing primitive.
It never mutates the configured database.

The command is deliberately stricter than a screenshot or prose example. A seed
or implementation change must update the public contract and its expected
evidence together.

## Webhook boundary

`POST /webhook/orders` is disabled unless `SMP_WEBHOOK_SECRET` is configured.
When enabled, it enforces:

| Check | Failure |
| --- | --- |
| `application/json` content type | 415 |
| Valid non-negative body length | 400 or 411 |
| Configured maximum body size | 413 |
| Base64 HMAC-SHA256 signature | 401 |
| Object body with a scalar order ID | 400 |

Accepted bodies land through the same `worker.land` upsert used by adapter ingest.
They are modeled on the next transform run.

## Container boundary

The Compose app port binds to host loopback. The app runs as UID 10001 with a
read-only filesystem, no Linux capabilities, and no-new-privileges.

The database is not published to the host. Its demo credentials are confined to
the private Compose network and are not production credentials. Its derived
image starts as the built-in Postgres UID 70 and omits the unused privilege-drop
helper, so that helper's Go runtime is not shipped.

## Components

| Path | Responsibility |
| --- | --- |
| `pipeline/config.py` | Defaults, local config, and environment overrides |
| `pipeline/db.py` | SQLite and Postgres wrapper |
| `pipeline/schema.py` | Tables, constraints, and indexes |
| `pipeline/ingest/` | Mock adapters, cadence metadata, and landing worker |
| `pipeline/transform/` | Normalization, reconciliation, and translations |
| `pipeline/api/server.py` | Static assets, read endpoints, and signed webhook |
| `pipeline/verify.py` | Isolated executable README contract |
| `dashboard/` | Static renderer |
| `tests/` | Offline unit and end-to-end checks |
