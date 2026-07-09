import os
import sqlite3
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager


EXPECTED_DICT_COUNTS = {
    'approval_status': 4,
    'data_source': 2,
    'payment_status': 4,
    'performance_status': 4,
    'project_period_status': 3,
    'recognition_status': 4,
    'settlement_status': 3,
}


class DatabaseInitializationTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_fresh_database_is_created_and_seeded(self):
        db = DatabaseManager(self.db_path)
        try:
            conn = db.connect()
            self.assertEqual(conn.execute('PRAGMA foreign_keys').fetchone()[0], 1)

            tables = {
                row['name']
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                ).fetchall()
            }
            self.assertIn('project_period', tables)
            self.assertIn('contract_master', tables)
            self.assertIn('dict_config', tables)
            self.assertEqual(self._dict_counts(conn), EXPECTED_DICT_COUNTS)
            self.assertTrue(self._has_unique_columns(conn, ['dict_group', 'dict_value']))
            self.assertFalse(self._has_unique_columns(conn, ['dict_key']))
        finally:
            db.close()

    def test_initialization_is_idempotent(self):
        db = DatabaseManager(self.db_path)
        try:
            db.connect()
            db.close()
            db.connect()
            self.assertEqual(
                db.execute_query('SELECT COUNT(*) AS cnt FROM dict_config')[0]['cnt'],
                sum(EXPECTED_DICT_COUNTS.values()),
            )
        finally:
            db.close()

    def test_legacy_dict_key_unique_table_is_migrated(self):
        conn = sqlite3.connect(self.db_path)
        try:
            conn.executescript('''
                CREATE TABLE dict_config (
                    dict_id       INTEGER PRIMARY KEY AUTOINCREMENT,
                    dict_key      TEXT NOT NULL UNIQUE,
                    dict_value    INTEGER NOT NULL,
                    dict_label    TEXT NOT NULL,
                    dict_group    TEXT,
                    sort_order    INTEGER DEFAULT 0,
                    is_active     INTEGER DEFAULT 1,
                    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
                );
                INSERT INTO dict_config
                    (dict_key, dict_value, dict_label, dict_group, sort_order)
                VALUES
                    ('custom_status', 9, 'Custom', NULL, 1);
            ''')
            conn.commit()
        finally:
            conn.close()

        db = DatabaseManager(self.db_path)
        try:
            conn = db.connect()
            custom_rows = db.execute_query(
                '''
                SELECT dict_group, dict_value, dict_label
                FROM dict_config
                WHERE dict_key = ?
                ''',
                ('custom_status',),
            )
            self.assertEqual(custom_rows[0]['dict_group'], 'custom_status')
            self.assertEqual(custom_rows[0]['dict_value'], 9)
            self.assertEqual(custom_rows[0]['dict_label'], 'Custom')
            self.assertEqual(
                db.execute_query('SELECT COUNT(*) AS cnt FROM dict_config')[0]['cnt'],
                sum(EXPECTED_DICT_COUNTS.values()) + 1,
            )
            self.assertTrue(self._has_unique_columns(conn, ['dict_group', 'dict_value']))
            self.assertFalse(self._has_unique_columns(conn, ['dict_key']))
        finally:
            db.close()

    def _dict_counts(self, conn):
        return {
            row['dict_group']: row['cnt']
            for row in conn.execute(
                '''
                SELECT dict_group, COUNT(*) AS cnt
                FROM dict_config
                GROUP BY dict_group
                '''
            ).fetchall()
        }

    def _has_unique_columns(self, conn, expected_columns):
        for index in conn.execute('PRAGMA index_list(dict_config)').fetchall():
            if not index['unique']:
                continue
            columns = [
                row['name']
                for row in conn.execute(f"PRAGMA index_info('{index['name']}')").fetchall()
            ]
            if columns == expected_columns:
                return True
        return False


if __name__ == '__main__':
    unittest.main(verbosity=2)
