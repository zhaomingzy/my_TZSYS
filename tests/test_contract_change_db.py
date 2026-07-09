import os
import sqlite3
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.contract_change_view import (
    APPROVAL_STATUS,
    calculate_contract_change_total,
    get_contract_change_rows,
    parse_change_amount,
)


class ContractChangeDbTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')
        self.db = DatabaseManager(self.db_path)
        self.db.connect()
        self.period_id = self.insert_project_period()
        self.contract_id = self.insert_contract()

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def insert_project_period(self):
        return self.db.execute_write(
            '''
            INSERT INTO project_period
                (project_name, period_name, project_period_code, project_period_status)
            VALUES (?, ?, ?, ?)
            ''',
            ('Project Alpha', 'Phase 1', 'ALPHA-P1', 1),
        )

    def insert_contract(self):
        return self.db.execute_write(
            '''
            INSERT INTO contract_master
                (contract_no, contract_name, project_period_id, contract_amount_origin)
            VALUES (?, ?, ?, ?)
            ''',
            ('HT-CHANGE-001', 'Change Contract', self.period_id, 1000),
        )

    def get_change(self, change_id):
        rows = self.db.execute_query(
            'SELECT * FROM contract_change WHERE change_id = ?',
            (change_id,),
        )
        return rows[0] if rows else None

    def insert_change(self, amount):
        return self.db.execute_write(
            '''
            INSERT INTO contract_change
                (contract_id, project_period_id, change_no, change_name,
                 change_content, change_amount, sign_date, approval_status, remark)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                self.contract_id,
                self.period_id,
                'BG-001',
                'Design Change',
                'Scope adjusted',
                amount,
                '2026-07-09',
                APPROVAL_STATUS['待审批'],
                'initial',
            ),
        )

    def test_contract_change_insert_update_delete(self):
        change_id = self.insert_change(88.5)

        inserted = self.get_change(change_id)
        self.assertIsNotNone(inserted)
        self.assertEqual(inserted['contract_id'], self.contract_id)
        self.assertEqual(inserted['project_period_id'], self.period_id)
        self.assertEqual(float(inserted['change_amount']), 88.5)

        self.db.execute_write(
            '''
            UPDATE contract_change
            SET change_name = ?, change_amount = ?, approval_status = ?,
                remark = ?, updated_at = CURRENT_TIMESTAMP
            WHERE change_id = ?
            ''',
            ('Design Change Updated', -12.25, APPROVAL_STATUS['已通过'], 'updated', change_id),
        )

        updated = self.get_change(change_id)
        self.assertEqual(updated['change_name'], 'Design Change Updated')
        self.assertEqual(float(updated['change_amount']), -12.25)
        self.assertEqual(updated['approval_status'], APPROVAL_STATUS['已通过'])
        self.assertEqual(updated['remark'], 'updated')

        rows = get_contract_change_rows(self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['contract_no'], 'HT-CHANGE-001')

        self.db.execute_write('DELETE FROM contract_change WHERE change_id = ?', (change_id,))
        self.assertIsNone(self.get_change(change_id))

    def test_positive_and_negative_change_amounts_are_saved(self):
        plus_id = self.insert_change(parse_change_amount('120.75'))
        minus_id = self.insert_change(parse_change_amount('-45.25'))

        plus = self.get_change(plus_id)
        minus = self.get_change(minus_id)
        self.assertEqual(float(plus['change_amount']), 120.75)
        self.assertEqual(float(minus['change_amount']), -45.25)

        self.db.execute_write(
            'UPDATE contract_change SET approval_status = ? WHERE change_id IN (?, ?)',
            (APPROVAL_STATUS['已通过'], plus_id, minus_id),
        )
        self.assertEqual(calculate_contract_change_total(self.db, self.contract_id), 75.5)

    def test_change_amount_parser_rejects_non_numeric_text(self):
        self.assertEqual(parse_change_amount(''), 0)
        with self.assertRaises(ValueError):
            parse_change_amount('abc')

    def test_invalid_contract_id_is_blocked_by_foreign_key(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                '''
                INSERT INTO contract_change
                    (contract_id, project_period_id, change_no, change_amount)
                VALUES (?, ?, ?, ?)
                ''',
                (999999, self.period_id, 'BG-BAD-FK', 10),
            )


if __name__ == '__main__':
    unittest.main(verbosity=2)
