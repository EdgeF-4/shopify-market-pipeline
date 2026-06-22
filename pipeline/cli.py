"""Command line entrypoint: init, ingest, transform, serve, all.

Run as ``python -m pipeline.cli <command>``. Transform and serve are imported
lazily so that init and ingest work even while those modules are being built.
"""
from __future__ import annotations

import argparse
import sys

from . import config as config_mod
from .db import connect


def cmd_init(args) -> None:
    cfg = config_mod.load()
    from .schema import migrate

    conn = connect(cfg["database_url"])
    migrate(conn)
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
    if args.all:
        total = _ingest_all(conn, cfg)
    elif args.source:
        adapter = scheduler.adapter_for(args.source, cfg["seeds_dir"])
        total = worker.ingest_source(conn, adapter)
        print(f"ingested {total:>3} from {args.source}")
    else:
        conn.close()
        sys.exit("ingest needs --all or --source <name>")
    conn.close()
    print(f"total ingested: {total}")


def cmd_transform(args) -> None:
    cfg = config_mod.load()
    from .transform.run import run_transform

    conn = connect(cfg["database_url"])
    stats = run_transform(conn)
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
    migrate(conn)
    total = _ingest_all(conn, cfg)
    stats = run_transform(conn)
    conn.close()
    print(f"total ingested: {total}")
    print("transform:", stats)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="pipeline")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create the schema").set_defaults(func=cmd_init)

    p_ingest = sub.add_parser("ingest", help="land raw payloads in staging")
    p_ingest.add_argument("--source", help="a single source name")
    p_ingest.add_argument("--all", action="store_true", help="every source")
    p_ingest.set_defaults(func=cmd_ingest)

    sub.add_parser("transform", help="staging to modeled, idempotent").set_defaults(func=cmd_transform)
    sub.add_parser("serve", help="read API and dashboard").set_defaults(func=cmd_serve)
    sub.add_parser("all", help="init, ingest all, transform").set_defaults(func=cmd_all)
    return parser


def main(argv=None) -> None:
    args = build_parser().parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
