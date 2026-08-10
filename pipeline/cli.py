"""Command line entrypoint: init, ingest, transform, serve, all.

Run as ``python -m pipeline.cli <command>``. Transform and serve are imported
lazily so that init and ingest work even while those modules are being built.
"""
from __future__ import annotations

import argparse
import sys

from . import config as config_mod
from .db import DatabaseConnectionError, connect
from .ingest.worker import IngestError


def cmd_init(args) -> None:
    cfg = config_mod.load()
    from .schema import migrate

    conn = connect(cfg["database_url"])
    try:
        migrate(conn)
    finally:
        conn.close()
    print("schema ready")


def _ingest_all(conn, cfg) -> int:
    from .ingest import scheduler, worker

    total = 0
    for name in scheduler.all_sources():
        adapter = scheduler.adapter_for(name, cfg["seeds_dir"])
        n = worker.ingest_source(conn, adapter)
        print(f"ingested {n:>3} from {name}")
        total += n
    return total


def cmd_ingest(args) -> None:
    cfg = config_mod.load()
    from .ingest import scheduler, worker

    conn = connect(cfg["database_url"])
    try:
        if args.all:
            total = _ingest_all(conn, cfg)
        else:
            adapter = scheduler.adapter_for(args.source, cfg["seeds_dir"])
            total = worker.ingest_source(conn, adapter)
            print(f"ingested {total:>3} from {args.source}")
    finally:
        conn.close()
    print(f"total ingested: {total}")


def cmd_transform(args) -> None:
    cfg = config_mod.load()
    from .transform.run import run_transform

    conn = connect(cfg["database_url"])
    try:
        stats = run_transform(
            conn,
            base_currency=cfg["base_currency"],
            markets=cfg["markets"],
        )
    finally:
        conn.close()
    print("transform:", stats)


def cmd_serve(args) -> None:
    cfg = config_mod.load()
    from .api.server import serve

    serve(cfg)


def cmd_all(args) -> None:
    cfg = config_mod.load()
    from .schema import migrate
    from .transform.run import run_transform

    conn = connect(cfg["database_url"])
    try:
        migrate(conn)
        total = _ingest_all(conn, cfg)
        stats = run_transform(
            conn,
            base_currency=cfg["base_currency"],
            markets=cfg["markets"],
        )
    finally:
        conn.close()
    print(f"total ingested: {total}")
    print("transform:", stats)


def cmd_verify(args) -> None:
    cfg = config_mod.load()
    from .verify import run_verification

    result = run_verification(
        cfg["seeds_dir"],
        cfg["base_currency"],
        cfg["markets"],
    )
    print("offline contract: PASS")
    print(f"sources: {result['sources']}")
    print(f"staging rows: {result['staging_rows']}")
    print(f"modeled fact rows: {result['fact_rows']}")
    print(f"products: {result['products']}")
    print(f"translation cache rows: {result['translations']}")
    print(f"market rollups: {result['market_rollups']}")
    print(f"warm translations performed: {result['warm_translations_performed']}")
    print(f"retry row counts stable: {str(result['row_counts_stable']).lower()}")
    print(f"signed webhook landing: {str(result['signed_webhook_landed']).lower()}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create the schema").set_defaults(func=cmd_init)

    p_ingest = sub.add_parser("ingest", help="land raw payloads in staging")
    source_choice = p_ingest.add_mutually_exclusive_group(required=True)
    source_choice.add_argument("--source", help="a single source name")
    source_choice.add_argument("--all", action="store_true", help="every source")
    p_ingest.set_defaults(func=cmd_ingest)

    sub.add_parser("transform", help="staging to modeled, idempotent").set_defaults(func=cmd_transform)
    sub.add_parser("serve", help="read API and dashboard").set_defaults(func=cmd_serve)
    sub.add_parser("all", help="init, ingest all, transform").set_defaults(func=cmd_all)
    sub.add_parser(
        "verify",
        help="run the isolated offline data contract",
    ).set_defaults(func=cmd_verify)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        args.func(args)
    except (config_mod.ConfigurationError, DatabaseConnectionError, IngestError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except (ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        print(
            "next: check the command inputs and README failure guide, then rerun "
            "'python3 -m pipeline.cli verify'",
            file=sys.stderr,
        )
        return 2
    except Exception as exc:
        print(f"error: pipeline command failed ({type(exc).__name__}): {exc}", file=sys.stderr)
        print(
            "next: run 'python3 -m pipeline.cli verify'; if it passes, check the configured "
            "database and source inputs before retrying the original command",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
