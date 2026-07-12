import os
import sqlite3
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.contract_settlement_view import (
    calculate_contract_settlement_total,
    delete_settlement,
    get_settlement_detail,
    get_settlement_rows,
    parse_contract_id,
    parse_settlement_amount,
    save_settlement,
    sort_settlement_rows,
)


class ContractSettlementDbTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')
        self.db = DatabaseManager(self.db_path)
        self.db.connect()
        self.period_id = self.insert_project_period('Project Alpha', 'Phase 1', 'ALPHA-P1')
        self.other_period_id = self.insert_project_period('Project Beta', 'Phase 2', 'BETA-P2')
        self.contract_id = self.insert_contract()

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

    def insert_contract(self, contract_no='HT-SET-001', project_period_id=None):
        return self.db.execute_write(
            '''
            INSERT INTO contract_master
                (contract_no, contract_name, project_period_id, contract_amount_origin)
            VALUES (?, ?, ?, ?)
            ''',
            (contract_no, 'Settlement Contract', project_period_id or self.period_id, 1000),
        )

    def get_settlement(self, settlement_id):
        rows = self.db.execute_query(
            'SELECT * FROM contract_settlement WHERE settlement_id = ?',
            (settlement_id,),
        )
        return rows[0] if rows else None

    def test_settlement_insert_update_delete(self):
        settlement_id = save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-001',
                'settlement_name': 'First Settlement',
                'settlement_amount': 800,
                'settlement_date': '2026-07-09',
                'settlement_status': 1,
                'settlement_basis': 'Contract clause',
                'file_id': '1',
                'remark': 'Initial record',
            },
        )

        inserted = self.get_settlement(settlement_id)
        self.assertIsNotNone(inserted)
        self.assertEqual(inserted['contract_id'], self.contract_id)
        self.assertEqual(inserted['project_period_id'], self.period_id)
        self.assertEqual(float(inserted['settlement_amount']), 800)
        self.assertEqual(inserted['settlement_status'], 2)
        master = self.db.execute_query(
            'SELECT settlement_status FROM contract_master WHERE contract_id = ?',
            (self.contract_id,),
        )[0]
        self.assertEqual(master['settlement_status'], 2)

        save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-001-UPDATED',
                'settlement_name': 'Updated Settlement',
                'settlement_amount': 900.5,
                'settlement_date': '2026-07-10',
                'settlement_status': 2,
                'settlement_basis': 'Final statement',
                'file_id': '2',
                'remark': 'Updated record',
            },
            settlement_id=settlement_id,
        )

        updated = self.get_settlement(settlement_id)
        self.assertEqual(updated['settlement_no'], 'JS-001-UPDATED')
        self.assertEqual(updated['settlement_status'], 2)
        self.assertEqual(float(updated['settlement_amount']), 900.5)
        self.assertEqual(calculate_contract_settlement_total(self.db, self.contract_id), 900.5)

        rows = get_settlement_rows(self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['contract_no'], 'HT-SET-001')
        self.assertEqual(rows[0]['project_name'], 'Project Alpha')

        delete_settlement(self.db, settlement_id)
        self.assertIsNone(self.get_settlement(settlement_id))
        master = self.db.execute_query(
            'SELECT settlement_status FROM contract_master WHERE contract_id = ?',
            (self.contract_id,),
        )[0]
        self.assertEqual(master['settlement_status'], 0)

    def test_no_settlement_contract_keeps_no_settlement_status_when_synced(self):
        self.db.execute_write(
            'UPDATE contract_master SET settlement_required = 0 WHERE contract_id = ?',
            (self.contract_id,),
        )

        save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-NOT-REQUIRED',
                'settlement_amount': 100,
                'settlement_date': '2026-07-12',
            },
        )

        master = self.db.execute_query(
            'SELECT settlement_status FROM contract_master WHERE contract_id = ?',
            (self.contract_id,),
        )[0]
        self.assertEqual(master['settlement_status'], 3)

    def test_settlement_detail_supports_read_only_selection_fill(self):
        settlement_id = save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-DETAIL',
                'settlement_name': 'Detail Settlement',
                'settlement_amount': 456.78,
                'settlement_date': '2026-07-11',
                'settlement_status': 2,
                'settlement_basis': 'Final audit statement',
                'file_id': '123',
                'remark': 'Readonly detail source',
            },
        )

        detail = get_settlement_detail(self.db, settlement_id)

        self.assertEqual(detail['settlement_id'], settlement_id)
        self.assertEqual(detail['settlement_no'], 'JS-DETAIL')
        self.assertEqual(detail['contract_no'], 'HT-SET-001')
        self.assertEqual(detail['project_name'], 'Project Alpha')
        self.assertEqual(detail['settlement_status_label'], '已结算')
        self.assertEqual(float(detail['contract_settlement_total']), 456.78)
        self.assertEqual(detail['settlement_basis'], 'Final audit statement')

    def test_update_can_preserve_existing_attachment_id(self):
        settlement_id = save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-FILE',
                'settlement_name': 'File Settlement',
                'settlement_amount': 10,
                'file_id': 'old-attachment',
            },
        )

        save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-FILE',
                'settlement_name': 'File Settlement Updated',
                'settlement_amount': 20,
                'file_id': self.get_settlement(settlement_id)['file_id'],
            },
            settlement_id=settlement_id,
        )

        self.assertEqual(self.get_settlement(settlement_id)['file_id'], 'old-attachment')

    def test_save_settlement_uses_current_contract_project_period(self):
        other_contract_id = self.insert_contract(
            contract_no='HT-SET-002',
            project_period_id=self.other_period_id,
        )

        settlement_id = save_settlement(
            self.db,
            {
                'contract_id': other_contract_id,
                'settlement_no': 'JS-002',
                'settlement_name': 'Second Settlement',
                'settlement_amount': 100,
            },
        )

        row = self.get_settlement(settlement_id)
        self.assertEqual(row['project_period_id'], self.other_period_id)

    def test_settlement_foreign_keys_and_delete_protection(self):
        with self.assertRaises(sqlite3.IntegrityError):
            save_settlement(
                self.db,
                {
                    'contract_id': 999999,
                    'settlement_no': 'JS-BAD',
                    'settlement_name': 'Bad FK',
                    'settlement_amount': 10,
                },
            )

        settlement_id = save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-FK',
                'settlement_name': 'FK Guard',
                'settlement_amount': 10,
            },
        )

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                'DELETE FROM contract_master WHERE contract_id = ?',
                (self.contract_id,),
            )

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                'DELETE FROM project_period WHERE project_period_id = ?',
                (self.period_id,),
            )

        delete_settlement(self.db, settlement_id)
        self.db.execute_write(
            'DELETE FROM contract_master WHERE contract_id = ?',
            (self.contract_id,),
        )


class ContractSettlementViewLogicTest(unittest.TestCase):
    def test_contract_id_parser(self):
        self.assertEqual(parse_contract_id('HT-001 - Contract | Project (ID:8)'), 8)
        self.assertIsNone(parse_contract_id(''))
        self.assertIsNone(parse_contract_id('HT-001 - Contract'))

    def test_amount_parser_accepts_blank_and_positive_amounts(self):
        self.assertEqual(parse_settlement_amount(''), 0)
        self.assertEqual(parse_settlement_amount(' 88.60 '), 88.6)

    def test_amount_parser_rejects_invalid_and_negative_amounts(self):
        with self.assertRaises(ValueError):
            parse_settlement_amount('abc')
        with self.assertRaises(ValueError):
            parse_settlement_amount('-1')

    def test_settlement_list_sort_uses_numeric_date_or_text_order(self):
        rows = [
            {
                'settlement_id': 3,
                'settlement_name': 'Beta',
                'settlement_amount': 20,
                'settlement_date': '2026-07-10',
            },
            {
                'settlement_id': 1,
                'settlement_name': 'Alpha',
                'settlement_amount': 100,
                'settlement_date': '2026-07-09',
            },
            {
                'settlement_id': 2,
                'settlement_name': 'Gamma',
                'settlement_amount': 5,
                'settlement_date': '2026-07-11',
            },
        ]

        self.assertEqual(
            [row['settlement_amount'] for row in sort_settlement_rows(rows, 'settlement_amount')],
            [5, 20, 100],
        )
        self.assertEqual(
            [row['settlement_date'] for row in sort_settlement_rows(rows, 'settlement_date', descending=True)],
            ['2026-07-11', '2026-07-10', '2026-07-09'],
        )
        self.assertEqual(
            [row['settlement_name'] for row in sort_settlement_rows(rows, 'settlement_name')],
            ['Alpha', 'Beta', 'Gamma'],
        )


if __name__ == '__main__':
    unittest.main(verbosity=2)
