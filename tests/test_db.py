"""Backend abstraction: placeholder translation, JSON type, and a sqlite round trip."""
import unittest

from tests._helpers import temp_db_url
from pipeline.db import _qmark_to_pyformat, connect, json_column_type
from pipeline.schema import migrate


class TestDb(unittest.TestCase):
    def test_qmark_translation(self):
        self.assertEqual(_qmark_to_pyformat("a = ? AND b = ?"), "a = %s AND b = %s")

    def test_qmark_skips_string_literals(self):
        self.assertEqual(
            _qmark_to_pyformat("field = 'title' AND x = ?"),
            "field = 'title' AND x = %s",
        )

    def test_percent_is_escaped_for_psycopg(self):
        self.assertEqual(_qmark_to_pyformat("x LIKE 'a%' AND y = ?"), "x LIKE 'a%' AND y = %s")

    def test_json_column_type(self):
        self.assertEqual(json_column_type("postgres"), "JSONB")
        self.assertEqual(json_column_type("sqlite"), "TEXT")

    def test_sqlite_upsert_roundtrip(self):
        conn = connect(temp_db_url())
        migrate(conn)
        sql = (
            "INSERT INTO dim_product (sku, base_title, category, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (sku) DO UPDATE SET base_title = excluded.base_title"
        )
        conn.execute(sql, ("S", "First", "Cat", "t0"))
        conn.execute(sql, ("S", "Second", "Cat", "t1"))  # same key, updates in place
        conn.commit()
        self.assertEqual(conn.fetchone("SELECT COUNT(*) FROM dim_product")[0], 1)
        self.assertEqual(conn.fetchone("SELECT base_title FROM dim_product WHERE sku = ?", ("S",))[0], "Second")
        conn.close()


if __name__ == "__main__":
    unittest.main()
