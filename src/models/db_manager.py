import sqlite3
import os

PROJECT_ROOT = r'D:\数据治理_by_codex'
DB_PATH = os.path.join(PROJECT_ROOT, 'data', 'ledger.db')

if not os.path.exists(DB_PATH):
    raise RuntimeError(f'Database not found: {DB_PATH}')

class DatabaseManager:
    def __init__(self, db_path=DB_PATH):
        self.db_path = db_path
        self._connection = None

    def connect(self):
        if self._connection is None:
            self._connection = sqlite3.connect(self.db_path, check_same_thread=False)
            self._connection.row_factory = sqlite3.Row
            self._connection.execute('PRAGMA foreign_keys = ON')
        return self._connection

    def close(self):
        if self._connection:
            self._connection.close()
            self._connection = None

    def execute_query(self, sql, params=()):
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute(sql, params)
        return [dict(row) for row in cursor.fetchall()]

    def execute_write(self, sql, params=()):
        conn = self.connect()
        cursor = conn.cursor()
        cursor.execute(sql, params)
        conn.commit()
        return cursor.lastrowid

    def execute_transaction(self, operations):
        conn = self.connect()
        try:
            for sql, params in operations:
                conn.execute(sql, params)
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def get_all_dicts(self):
        return self.execute_query(
            'SELECT dict_key, dict_value, dict_label, dict_group FROM dict_config ORDER BY dict_group, sort_order')

    def get_dict_by_group(self, group):
        return self.execute_query(
            'SELECT dict_value, dict_label FROM dict_config WHERE dict_group = ? ORDER BY sort_order', (group,))


db = DatabaseManager()
