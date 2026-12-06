"""Запуск на пустой PostgreSQL-базе: PGDATABASE=gtfs_test .venv/bin/python tests/test_fix_bug.py."""
import unittest
from pathlib import Path

import psycopg

SQL_DIR = Path(__file__).resolve().parents[1] / "gtfs" / "sql"


class FeedCleanupTest(unittest.TestCase):
    def test_six_fixes(self):
        with psycopg.connect() as database, database.transaction(force_rollback=True):
            database.execute("CREATE SCHEMA lab")
            database.execute("SET LOCAL search_path TO lab")
            database.execute((SQL_DIR / "01_schema.sql").read_text())
            database.execute((SQL_DIR.parent / "boundary_values" / "sample_cleanup.sql").read_text())
            fix = (SQL_DIR / "fix_bug.sql").read_text()
            database.execute(fix)
            database.execute((SQL_DIR / "02_load.sql").read_text())
            database.execute(fix)
            self.assertEqual(database.execute("SELECT service_id, end_date::text FROM calendar ORDER BY service_id").fetchall(),
                             [('summer', '2026-08-31'), ('weekday', None)])
            self.assertEqual(database.execute("SELECT trip_id, shape_id FROM trips ORDER BY trip_id").fetchall(),
                             [('1', 'known'), ('3', None)])
            self.assertEqual(database.execute("SELECT trip_id FROM frequencies").fetchall(), [('1',)])
            self.assertEqual(database.execute("SELECT trip_id FROM stop_times ORDER BY trip_id").fetchall(), [('1',), ('3',)])
            self.assertEqual(database.execute("SELECT stop_name FROM stops").fetchall(), [('ПЯТЬ УГЛОВ',)] * 2)
            self.assertEqual(database.execute("SELECT route_id, route_type FROM routes ORDER BY route_id").fetchall(),
                             [('bus', 3), ('trolley', 11)])


if __name__ == "__main__": unittest.main()
