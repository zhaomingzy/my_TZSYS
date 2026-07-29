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
    'settlement_status': 4,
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

    def test_initialization_removes_retired_non_cross_projection(self):
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                '''CREATE TABLE contract_non_cross (
                       non_cross_id INTEGER PRIMARY KEY,
                       contract_id INTEGER NOT NULL,
                       project_period_id INTEGER NOT NULL
                   )'''
            )
            conn.commit()
        finally:
            conn.close()

        db = DatabaseManager(self.db_path)
        try:
            conn = db.connect()
            tables = {
                row['name'] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table'"
                )
            }
            self.assertNotIn('contract_non_cross', tables)
        finally:
            db.close()

    def test_existing_contract_master_is_migrated_with_nullable_settlement_required(self):
        conn = sqlite3.connect(self.db_path)
        try:
            conn.executescript('''
                CREATE TABLE project_period (
                    project_period_id INTEGER PRIMARY KEY,
                    project_name TEXT NOT NULL,
                    project_period_code TEXT NOT NULL
                );
                CREATE TABLE contract_master (
                    contract_id INTEGER PRIMARY KEY,
                    project_period_id INTEGER NOT NULL,
                    contract_no TEXT NOT NULL,
                    contract_name TEXT NOT NULL,
                    is_cross_period INTEGER DEFAULT 0
                );
                INSERT INTO project_period VALUES (1, '测试项目', 'TEST-01');
                INSERT INTO contract_master VALUES (1, 1, 'HT-001', '历史合同', 0);
            ''')
            conn.commit()
        finally:
            conn.close()

        db = DatabaseManager(self.db_path)
        try:
            conn = db.connect()
            columns = {row['name'] for row in conn.execute('PRAGMA table_info(contract_master)')}
            self.assertIn('settlement_required', columns)
            self.assertIn('ocr_review_status', columns)
            self.assertIn('recognition_risk_summary', columns)
            self.assertIsNone(conn.execute(
                'SELECT settlement_required FROM contract_master WHERE contract_id = 1'
            ).fetchone()[0])
            self.assertIsNone(conn.execute(
                'SELECT ocr_review_status FROM contract_master WHERE contract_id = 1'
            ).fetchone()[0])
            self.assertIsNone(conn.execute(
                'SELECT recognition_risk_summary FROM contract_master WHERE contract_id = 1'
            ).fetchone()[0])
        finally:
            db.close()

    def test_legacy_settlements_keep_latest_final_and_remove_duplicate_attachment(self):
        attachment_path = os.path.join(self.temp_dir.name, 'duplicate.pdf')
        with open(attachment_path, 'wb') as file:
            file.write(b'duplicate attachment')
        conn = sqlite3.connect(self.db_path)
        try:
            conn.executescript('''
                CREATE TABLE project_period (
                    project_period_id INTEGER PRIMARY KEY,
                    project_name TEXT NOT NULL,
                    period_name TEXT,
                    project_period_code TEXT NOT NULL
                );
                CREATE TABLE contract_master (
                    contract_id INTEGER PRIMARY KEY,
                    project_period_id INTEGER NOT NULL,
                    contract_no TEXT NOT NULL,
                    contract_name TEXT NOT NULL,
                    is_cross_period INTEGER DEFAULT 0,
                    settlement_required INTEGER,
                    settlement_amount DECIMAL(18,2) DEFAULT 0,
                    settlement_status INTEGER DEFAULT 0,
                    updated_at DATETIME
                );
                CREATE TABLE contract_settlement (
                    settlement_id INTEGER PRIMARY KEY,
                    contract_id INTEGER NOT NULL,
                    project_period_id INTEGER NOT NULL,
                    settlement_amount DECIMAL(18,2),
                    updated_at DATETIME,
                    created_at DATETIME
                );
                CREATE TABLE attachment (
                    attachment_id INTEGER PRIMARY KEY,
                    file_path TEXT,
                    file_name TEXT,
                    related_table TEXT,
                    related_id TEXT
                );
                INSERT INTO project_period VALUES (1, '测试项目', '一期', 'TEST-01');
                INSERT INTO contract_master VALUES (1, 1, 'HT-001', '历史合同', 0, 1, 0, 0, NULL);
                INSERT INTO contract_settlement VALUES (1, 1, 1, 100, '2026-01-01', '2026-01-01');
                INSERT INTO contract_settlement VALUES (2, 1, 1, 200, '2026-02-01', '2026-02-01');
            ''')
            conn.execute(
                '''INSERT INTO attachment
                   (attachment_id, file_path, file_name, related_table, related_id)
                   VALUES (?, ?, ?, ?, ?)''',
                (1, attachment_path, 'duplicate.pdf', 'contract_settlement', '1'),
            )
            conn.commit()
        finally:
            conn.close()

        db = DatabaseManager(self.db_path)
        try:
            conn = db.connect()
            rows = conn.execute(
                'SELECT settlement_id, settlement_type FROM contract_settlement ORDER BY settlement_id'
            ).fetchall()
            self.assertEqual([(row[0], row[1]) for row in rows], [(2, 2)])
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM attachment').fetchone()[0], 0)
            self.assertFalse(os.path.exists(attachment_path))
            master = conn.execute(
                'SELECT settlement_amount, settlement_status FROM contract_master WHERE contract_id = 1'
            ).fetchone()
            self.assertEqual(float(master[0]), 200)
            self.assertEqual(master[1], 2)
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
