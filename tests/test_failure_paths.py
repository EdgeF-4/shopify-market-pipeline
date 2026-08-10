"""Missing, invalid, unreachable, and partial failure contracts."""
import io
import os
import sqlite3
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest import mock

from tests._helpers import temp_db_url
from pipeline import config
from pipeline.cli import main
from pipeline.db import DatabaseConnectionError, connect
from pipeline.ingest.adapters.base import SourceAdapter
from pipeline.ingest.worker import IngestError, ingest_source
from pipeline.schema import migrate


def _record(source_key="one"):
    return {
        "source_key": source_key,
        "market": "US",
        "source_updated_at": "2026-08-10T00:00:00Z",
        "payload": {"id": source_key},
    }


class PartialAdapter:
    source = "partial_source"

    def fetch(self):
        yield _record()
        raise RuntimeError("upstream connection stopped")


class InvalidAdapter:
    source = "invalid_source"

    def fetch(self):
        yield {"source_key": "one", "payload": []}


class MissingSeedAdapter(SourceAdapter):
    source = "missing_source"

    def fetch(self):
        return self._load_seed()


class TestFailurePaths(unittest.TestCase):
    def test_partial_source_failure_rolls_back_every_record(self):
        conn = connect(temp_db_url())
        migrate(conn)

        with self.assertRaises(IngestError) as raised:
            ingest_source(conn, PartialAdapter())

        self.assertIn("rolled back", str(raised.exception))
        self.assertIn("retry", str(raised.exception))
        self.assertEqual(conn.fetchone("SELECT COUNT(*) FROM staging_events")[0], 0)
        conn.close()

    def test_invalid_record_rolls_back_and_names_the_fix(self):
        conn = connect(temp_db_url())
        migrate(conn)

        with self.assertRaises(IngestError) as raised:
            ingest_source(conn, InvalidAdapter())

        self.assertIn("object payload", str(raised.exception))
        self.assertIn("check the source file", str(raised.exception))
        self.assertEqual(conn.fetchone("SELECT COUNT(*) FROM staging_events")[0], 0)
        conn.close()

    def test_missing_seed_is_actionable_and_commits_nothing(self):
        conn = connect(temp_db_url())
        migrate(conn)
        missing_dir = tempfile.mkdtemp(prefix="smp_missing_seed_")

        with self.assertRaises(IngestError) as raised:
            ingest_source(conn, MissingSeedAdapter(missing_dir))

        self.assertIn("No such file", str(raised.exception))
        self.assertIn("retry", str(raised.exception))
        self.assertEqual(conn.fetchone("SELECT COUNT(*) FROM staging_events")[0], 0)
        conn.close()

    def test_unreachable_database_names_a_recovery_step(self):
        with mock.patch(
            "pipeline.db.sqlite3.connect",
            side_effect=sqlite3.OperationalError("unreachable"),
        ):
            with self.assertRaises(DatabaseConnectionError) as raised:
                connect("sqlite:///ignored.db")

        self.assertIn("writable path", str(raised.exception))
        self.assertIn("rerun", str(raised.exception))

    def test_invalid_config_names_the_setting_and_fix(self):
        with mock.patch.dict(
            os.environ,
            {"SMP_API_PORT": "not-a-number"},
            clear=True,
        ):
            with self.assertRaises(config.ConfigurationError) as raised:
                config.load(path="/tmp/smp_config_file_that_does_not_exist.json")

        self.assertIn("SMP_API_PORT", str(raised.exception))
        self.assertIn("rerun", str(raised.exception))

    def test_cli_unknown_source_has_no_traceback_and_lists_choices(self):
        stderr = io.StringIO()
        env = {
            "DATABASE_URL": ":memory:",
            "SMP_CONFIG": "/tmp/smp_config_file_that_does_not_exist.json",
        }
        with mock.patch.dict(os.environ, env, clear=True), redirect_stderr(stderr):
            exit_code = main(["ingest", "--source", "unknown"])

        output = stderr.getvalue()
        self.assertEqual(exit_code, 2)
        self.assertIn("choose one of", output)
        self.assertIn("next:", output)
        self.assertNotIn("Traceback", output)


if __name__ == "__main__":
    unittest.main()
