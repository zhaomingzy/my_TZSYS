import os
import sqlite3
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.contract_non_cross_view import (
    ensure_all_non_cross_records,
    ensure_non_cross_record,
    get_non_cross_rows,
)


class NonCrossContractDbTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')
        self.db = DatabaseManager(self.db_path)
        self.db.connect()
        self.period_id = self.insert_project_period('Project Alpha', 'Phase 1', 'ALPHA-P1')

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def insert_project_period(self, project_name, period_name, code):
        return self.db.execute_write(
            '''
            INSERT INTO project_period
                (project_name, period_name, project_period_code, project_period_status)
            VALUES (?, ?, ?, ?)
            ''',
            (project_name, period_name, code, 1),
        )

    def insert_contract(self, contract_no='HT-NC-001', is_cross_period=0):
        return self.db.execute_write(
            '''
            INSERT INTO contract_master
                (contract_no, contract_name, project_period_id, is_cross_period,
                 contract_amount_origin)
            VALUES (?, ?, ?, ?, ?)
            ''',
            (contract_no, 'Non Cross Contract', self.period_id, is_cross_period, 1000),
        )

    def non_cross_count(self):
        return self.db.execute_query(
            'SELECT COUNT(*) AS cnt FROM contract_non_cross'
        )[0]['cnt']

    def test_non_cross_contract_can_generate_business_ledger_row(self):
        contract_id = self.insert_contract()

        non_cross_id = ensure_non_cross_record(self.db, contract_id)

        self.assertIsNotNone(non_cross_id)
        rows = get_non_cross_rows(self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['contract_id'], contract_id)
        self.assertEqual(rows[0]['project_period_id'], self.period_id)
        self.assertEqual(float(rows[0]['calculated_settlement_amount']), 0)
        self.assertEqual(float(rows[0]['calculated_paid_amount']), 0)

    def test_same_contract_cannot_generate_duplicate_non_cross_row(self):
        contract_id = self.insert_contract()

        first_id = ensure_non_cross_record(self.db, contract_id)
        second_id = ensure_non_cross_record(self.db, contract_id)

        self.assertEqual(first_id, second_id)
        self.assertEqual(self.non_cross_count(), 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                '''
                INSERT INTO contract_non_cross (contract_id, project_period_id)
                VALUES (?, ?)
                ''',
                (contract_id, self.period_id),
            )

    def test_backfill_only_creates_rows_for_non_cross_contracts(self):
        non_cross_id = self.insert_contract('HT-NC-001', is_cross_period=0)
        cross_id = self.insert_contract('HT-CROSS-001', is_cross_period=1)

        created = ensure_all_non_cross_records(self.db)

        self.assertEqual(created, 1)
        rows = get_non_cross_rows(self.db)
        self.assertEqual([row['contract_id'] for row in rows], [non_cross_id])
        self.assertNotIn(cross_id, [row['contract_id'] for row in rows])

    def test_foreign_keys_block_deleting_referenced_master_rows(self):
        contract_id = self.insert_contract()
        ensure_non_cross_record(self.db, contract_id)

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                'DELETE FROM contract_master WHERE contract_id = ?',
                (contract_id,),
            )

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                'DELETE FROM project_period WHERE project_period_id = ?',
                (self.period_id,),
            )


if __name__ == '__main__':
    unittest.main(verbosity=2)
