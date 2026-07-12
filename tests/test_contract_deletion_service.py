import os
import sqlite3
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.services.contract_deletion_service import (
    cascade_delete_contracts,
    get_contract_dependency_summary,
)


class ContractDeletionServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.temp_dir.name, 'ledger.db'))
        self.period_id = self.db.execute_write(
            'INSERT INTO project_period (project_name, period_name) VALUES (?, ?)',
            ('Delete Project', 'Phase 1'),
        )
        self.contract_id = self.db.execute_write(
            '''INSERT INTO contract_master
               (project_period_id, contract_no, contract_name, contract_amount_origin, is_cross_period)
               VALUES (?, ?, ?, ?, ?)''',
            (self.period_id, 'DELETE-001', 'Delete Contract', 1000, 1),
        )

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def _attachment(self, related_table, related_id, file_name, content=b'file'):
        path = os.path.join(self.temp_dir.name, file_name)
        with open(path, 'wb') as file:
            file.write(content)
        return self.db.execute_write(
            '''INSERT INTO attachment
               (file_path, file_name, related_table, related_id)
               VALUES (?, ?, ?, ?)''',
            (path, file_name, related_table, related_id),
        ), path

    def test_cascade_deletion_removes_all_dependencies_and_unshared_files(self):
        non_cross_id = self.db.execute_write(
            'INSERT INTO contract_non_cross (contract_id, project_period_id) VALUES (?, ?)',
            (self.contract_id, self.period_id),
        )
        cross_master_id = self.db.execute_write(
            '''INSERT INTO contract_cross_master
               (contract_id, project_period_id, contract_no, contract_name)
               VALUES (?, ?, ?, ?)''',
            (self.contract_id, self.period_id, 'DELETE-001', 'Delete Contract'),
        )
        self.db.execute_write(
            '''INSERT INTO contract_cross_allocation
               (cross_master_id, project_period_id) VALUES (?, ?)''',
            (cross_master_id, self.period_id),
        )
        self.db.execute_write(
            '''INSERT INTO contract_cross_allocation_mode
               (cross_master_id, field_key, allocation_mode) VALUES (?, ?, ?)''',
            (cross_master_id, 'change', 'manual'),
        )
        supplement_id = self.db.execute_write(
            'INSERT INTO contract_supplement (contract_id, project_period_id) VALUES (?, ?)',
            (self.contract_id, self.period_id),
        )
        self.db.execute_write(
            'INSERT INTO contract_change (contract_id, project_period_id) VALUES (?, ?)',
            (self.contract_id, self.period_id),
        )
        self.db.execute_write(
            'INSERT INTO contract_settlement (contract_id, project_period_id) VALUES (?, ?)',
            (self.contract_id, self.period_id),
        )
        self.db.execute_write(
            'INSERT INTO contract_payment (contract_id, project_period_id) VALUES (?, ?)',
            (self.contract_id, self.period_id),
        )
        _master_attachment, shared_path = self._attachment(
            'contract_master', self.contract_id, 'shared.pdf'
        )
        self.db.execute_write(
            '''INSERT INTO attachment (file_path, file_name, related_table, related_id)
               VALUES (?, ?, ?, ?)''',
            (shared_path, 'shared-copy.pdf', 'other_record', 1),
        )
        _supplement_attachment, unique_path = self._attachment(
            'contract_supplement', supplement_id, 'supplement.docx'
        )

        summary = get_contract_dependency_summary(self.db, [self.contract_id])
        self.assertTrue(summary['has_dependencies'])
        self.assertEqual(summary['contract_cross_allocation'], 1)
        self.assertEqual(summary['contract_cross_allocation_mode'], 1)
        self.assertEqual(summary['attachment'], 2)

        result = cascade_delete_contracts(self.db, [self.contract_id])

        self.assertEqual(result['contract_master'], 1)
        self.assertEqual(result['attachment'], 2)
        self.assertTrue(os.path.exists(shared_path))
        self.assertFalse(os.path.exists(unique_path))
        for table_name in (
            'contract_master', 'contract_non_cross', 'contract_cross_master',
            'contract_cross_allocation', 'contract_cross_allocation_mode',
            'contract_supplement', 'contract_change', 'contract_settlement', 'contract_payment',
        ):
            self.assertEqual(
                self.db.execute_query(f'SELECT COUNT(*) AS count FROM {table_name}')[0]['count'],
                0,
            )
        self.assertEqual(
            self.db.execute_query('SELECT COUNT(*) AS count FROM project_period')[0]['count'],
            1,
        )
        self.assertEqual(
            self.db.execute_query('SELECT COUNT(*) AS count FROM attachment')[0]['count'],
            1,
        )

    def test_contract_without_dependencies_can_be_deleted(self):
        result = cascade_delete_contracts(self.db, [self.contract_id])
        self.assertFalse(result['has_dependencies'])
        self.assertEqual(result['contract_master'], 1)
        self.assertEqual(
            self.db.execute_query('SELECT COUNT(*) AS count FROM contract_master')[0]['count'],
            0,
        )

    def test_transaction_failure_rolls_back_contract_and_dependencies(self):
        self.db.execute_write(
            'INSERT INTO contract_supplement (contract_id, project_period_id) VALUES (?, ?)',
            (self.contract_id, self.period_id),
        )
        self.db.execute_write(
            '''CREATE TRIGGER block_contract_delete
               BEFORE DELETE ON contract_master
               BEGIN SELECT RAISE(ABORT, 'forced delete failure'); END'''
        )

        with self.assertRaises(sqlite3.DatabaseError):
            cascade_delete_contracts(self.db, [self.contract_id])

        self.assertEqual(
            self.db.execute_query('SELECT COUNT(*) AS count FROM contract_master')[0]['count'],
            1,
        )
        self.assertEqual(
            self.db.execute_query('SELECT COUNT(*) AS count FROM contract_supplement')[0]['count'],
            1,
        )


if __name__ == '__main__':
    unittest.main(verbosity=2)
