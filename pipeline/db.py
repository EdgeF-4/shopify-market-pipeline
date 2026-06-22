"""Database access layer.

A single thin wrapper presents a uniform API over two backends:

* sqlite3 (standard library) for local runs and the offline test suite
* psycopg / Postgres for the docker compose production path

All SQL in this project is authored with '?' placeholders and with
``ON CONFLICT (...) DO UPDATE SET col = excluded.col`` upserts, both of which are
supported by sqlite and Postgres. On Postgres the '?' markers are translated to
the '%s' style that psycopg expects. Because every table keys on a natural key
(no surrogate auto increment), the DDL is portable across both backends with
only the JSON column type differing.
"""
from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager


def is_postgres(url: str) -> bool:
    return url.startswith("postgres://") or url.startswith("postgresql://")


def _qmark_to_pyformat(sql: str) -> str:
    """Translate '?' placeholders to '%s', leaving any '?' inside single quoted
    string literals untouched. Literal '%' is escaped to '%%' for psycopg."""
    out = []
    in_str = False
    for ch in sql:
        if ch == "'":
            in_str = not in_str
            out.append(ch)
        elif ch == "%" and not in_str:
            out.append("%%")
        elif ch == "?" and not in_str:
            out.append("%s")
        else:
            out.append(ch)
    return "".join(out)


def _sqlite_path(url: str) -> str:
    if url in (":memory:", "sqlite://:memory:", "sqlite:///:memory:"):
        return ":memory:"
    if url.startswith("sqlite:///"):
        return url[len("sqlite:///"):]
    if url.startswith("sqlite://"):
        return url[len("sqlite://"):]
    return url  # treat as a bare path


class Connection:
    """Uniform connection wrapper. Use as a context manager for a transaction."""

    def __init__(self, raw, dialect: str):
        self._raw = raw
        self.dialect = dialect

    def execute(self, sql: str, params=()):
        cur = self._raw.cursor()
        if self.dialect == "postgres":
            sql = _qmark_to_pyformat(sql)
        cur.execute(sql, params)
        return cur

    def executemany(self, sql: str, seq):
        cur = self._raw.cursor()
        if self.dialect == "postgres":
            sql = _qmark_to_pyformat(sql)
        cur.executemany(sql, list(seq))
        return cur

    def fetchall(self, sql: str, params=()):
        return self.execute(sql, params).fetchall()

    def fetchone(self, sql: str, params=()):
        return self.execute(sql, params).fetchone()

    def commit(self):
        self._raw.commit()

    def rollback(self):
        self._raw.rollback()

    def close(self):
        self._raw.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.commit()
        else:
            self.rollback()
        self.close()
        return False


def connect(database_url: str) -> Connection:
    """Open a connection to the configured backend."""
    if is_postgres(database_url):
        import psycopg  # imported lazily so the offline path needs no extra deps

        raw = psycopg.connect(database_url)
        return Connection(raw, "postgres")

    path = _sqlite_path(database_url)
    if path != ":memory:":
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)
    raw = sqlite3.connect(path)
    raw.row_factory = sqlite3.Row
    raw.execute("PRAGMA foreign_keys = ON")
    return Connection(raw, "sqlite")


def json_column_type(dialect: str) -> str:
    """Raw payloads are stored as native JSON on Postgres and as TEXT on sqlite.
    Application code always reads and writes a JSON encoded string, so the values
    round trip identically across both backends."""
    return "JSONB" if dialect == "postgres" else "TEXT"
