import os
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.services.project_period_migration import (
    analyze_project_period_deletion,
    migrate_and_delete_project_period,
)


class ProjectPeriodMigrationTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.temp_dir.name, 'ledger.db'))
        self.source_id = self.db.execute_write(
            '''INSERT INTO project_period (project_name, period_name, project_period_code, project_code, period_code)
               VALUES ('Legacy', 'A', 'QD-KC-A', 'QD-KC', 'A')'''
        )
        self.target_id = self.db.execute_write(
            '''INSERT INTO project_period (project_name, period_name, project_period_code, project_code, period_code)
               VALUES ('Correct', 'A', 'QD-A', 'QD', 'A')'''
        )
        self.contract_id = self.db.execute_write(
            '''INSERT INTO contract_master (project_period_id, contract_no, contract_name)
               VALUES (?, 'QD-A-JA-001', 'Test contract')''', (self.target_id,)
        )

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def test_migrates_all_downstream_rows_renumbers_and_deletes_source(self):
        self.db.execute_write(
            '''INSERT INTO contract_non_cross (contract_id, project_period_id)
               VALUES (?, ?)''', (self.contract_id, self.source_id)
        )
        cases = (
            ('contract_supplement', 'supplement_id', 'supplement_no', 'QD-KC-A-BC-001'),
            ('contract_change', 'change_id', 'change_no', 'QD-KC-A-BG-001'),
            ('contract_settlement', 'settlement_id', 'settlement_no', 'QD-KC-A-JS-001'),
            ('contract_payment', 'payment_application_id', 'payment_batch_no', 'QD-KC-A-FK-001'),
        )
        for table, _id, number_column, number in cases:
            self.db.execute_write(
                f'INSERT INTO {table} (contract_id, project_period_id, {number_column}) VALUES (?, ?, ?)',
                (self.contract_id, self.source_id, number),
            )
        analysis = analyze_project_period_deletion(self.db, self.source_id)
        self.assertEqual(len(analysis['migrations']), 5)
        self.assertEqual(analysis['blockers'], [])
        migrate_and_delete_project_period(self.db, self.source_id)
        self.assertIsNone(self.db.get_project_period(self.source_id))
        non_cross = self.db.execute_query('SELECT project_period_id FROM contract_non_cross')[0]
        self.assertEqual(non_cross['project_period_id'], self.target_id)
        for table, _id, number_column, number in cases:
            row = self.db.execute_query(f'SELECT project_period_id, {number_column} FROM {table}')[0]
            self.assertEqual(row['project_period_id'], self.target_id)
            self.assertEqual(row[number_column], number.replace('QD-KC-A', 'QD-A'))

    def test_direct_contract_and_cross_allocation_are_blockers(self):
        self.db.execute_write(
            '''INSERT INTO contract_master (project_period_id, contract_no, contract_name)
               VALUES (?, 'SOURCE-001', 'Source contract')''', (self.source_id,)
        )
        analysis = analyze_project_period_deletion(self.db, self.source_id)
        self.assertTrue(any(item['label'] == '主合同' for item in analysis['blockers']))

        cross_contract_id = self.db.execute_write(
            '''INSERT INTO contract_master (project_period_id, contract_no, contract_name, is_cross_period)
               VALUES (?, 'CROSS-001', 'Cross contract', 1)''', (self.target_id,)
        )
        cross_master_id = self.db.execute_write(
            '''INSERT INTO contract_cross_master
               (contract_id, project_period_id, contract_no, contract_name)
               VALUES (?, ?, 'CROSS-001', 'Cross contract')''',
            (cross_contract_id, self.target_id),
        )
        self.db.execute_write(
            '''INSERT INTO contract_cross_allocation (cross_master_id, project_period_id)
               VALUES (?, ?)''', (cross_master_id, self.source_id)
        )
        analysis = analyze_project_period_deletion(self.db, self.source_id)
        self.assertTrue(any(item['label'] == '跨期合同分摊' for item in analysis['blockers']))

    def test_number_conflict_blocks_migration_without_changes(self):
        self.db.execute_write(
            '''INSERT INTO contract_supplement (contract_id, project_period_id, supplement_no)
               VALUES (?, ?, 'QD-KC-A-BC-001')''', (self.contract_id, self.source_id)
        )
        self.db.execute_write(
            '''INSERT INTO contract_supplement (contract_id, project_period_id, supplement_no)
               VALUES (?, ?, 'QD-A-BC-001')''', (self.contract_id, self.target_id)
        )
        analysis = analyze_project_period_deletion(self.db, self.source_id)
        self.assertTrue(analysis['blockers'])
        with self.assertRaises(ValueError):
            migrate_and_delete_project_period(self.db, self.source_id)
        self.assertIsNotNone(self.db.get_project_period(self.source_id))


if __name__ == '__main__':
    unittest.main()
