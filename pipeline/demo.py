"""Short offline portfolio walkthrough over a bundled synthetic dataset."""
from __future__ import annotations

from . import config as config_mod
from .api.server import query_metrics
from .db import connect
from .ingest import scheduler, worker
from .schema import migrate
from .transform.run import run_transform

TABLES = (
    "staging_events",
    "fact_sku_market_daily",
    "dim_product",
    "translation_cache",
)


def _counts(conn) -> dict[str, int]:
    return {table: int(conn.fetchone(f"SELECT COUNT(*) FROM {table}")[0]) for table in TABLES}


def _ingest(conn, seeds_dir: str) -> dict[str, int]:
    return {
        source: worker.ingest_source(conn, scheduler.adapter_for(source, seeds_dir), "portfolio-demo")
        for source in scheduler.all_sources()
    }


def run_demo(cfg: dict) -> dict:
    """Run the real ingest, transform, read, and replay paths and print a tour."""
    print("Shopify multi-market pipeline: offline portfolio demo")
    print("Synthetic data only. No credentials, containers, or network calls.")
    print("=" * 68)

    conn = connect(cfg["database_url"])
    try:
        migrate(conn)

        print("\n[1/4] Capture raw records from four independent source adapters")
        ingested = _ingest(conn, cfg["seeds_dir"])
        for source, count in ingested.items():
            print(f"  {source:<20} {count} record{'s' if count != 1 else ''}")

        market_rows = conn.fetchall(
            "SELECT DISTINCT market FROM staging_events WHERE market IS NOT NULL ORDER BY market"
        )
        markets = [row[0] for row in market_rows]

        print("\n[2/4] Normalize currency, reconcile sources, and localize titles")
        first = run_transform(
            conn,
            base_currency=cfg["base_currency"],
            markets=markets,
        )
        first_counts = _counts(conn)
        print(f"  staged records:       {first_counts['staging_events']}")
        print(f"  daily modeled rows:   {first_counts['fact_sku_market_daily']}")
        print(f"  title translations:   {first['translations_performed']}")

        print("\n[3/4] Produce dashboard-ready commercial metrics")
        metrics = query_metrics(conn, cfg["base_currency"])
        print("  market  orders  units  revenue USD  ad spend USD  ROAS  rating")
        for row in metrics["markets"]:
            rating = f"{row['avg_rating']:.1f}" if row["avg_rating"] is not None else "n/a"
            roas = f"{row['roas']:.2f}" if row["roas"] is not None else "n/a"
            print(
                f"  {row['market']:<6}  {row['orders']:>6}  {row['units']:>5}"
                f"  {row['revenue_base']:>11.2f}  {row['ad_spend_base']:>12.2f}"
                f"  {roas:>4}  {rating:>6}"
            )
        totals = metrics["totals"]
        print(
            f"  TOTAL   {totals['orders']:>6}  {totals['units']:>5}"
            f"  {totals['revenue_base']:>11.2f}  {totals['ad_spend_base']:>12.2f}"
            f"  {totals['roas']:>4.2f}"
        )

        print("\n[4/4] Replay the same batch to prove idempotency and cache reuse")
        _ingest(conn, cfg["seeds_dir"])
        second = run_transform(
            conn,
            base_currency=cfg["base_currency"],
            markets=markets,
        )
        second_counts = _counts(conn)
        stable = first_counts == second_counts
        print(f"  row counts unchanged: {'yes' if stable else 'no'}")
        print(f"  new translations:     {second['translations_performed']}")
        if not stable or second["translations_performed"] != 0:
            raise RuntimeError("demo replay changed row counts or missed the translation cache")

        print("\nDemo complete. The modeled rows are ready for the included API and dashboard.")
        return {
            "ingested": ingested,
            "counts": second_counts,
            "metrics": metrics,
            "replay_stable": stable,
            "replay_translations": second["translations_performed"],
        }
    finally:
        conn.close()


def main() -> None:
    run_demo(config_mod.load())


if __name__ == "__main__":
    main()
