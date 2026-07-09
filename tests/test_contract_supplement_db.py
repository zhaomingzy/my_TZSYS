import os
import sqlite3
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.contract_supplement_view import (
    delete_contract_supplement,
    get_contract_supplements,
    parse_contract_id,
    parse_supplement_amount,
    save_contract_supplement,
    validate_date_text,
)


class ContractSupplementDbTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')
        self.db = DatabaseManager(self.db_path)
        self.db.connect()
        self.period_id = self.insert_project_period('Project Alpha', 'Phase 1', 'ALPHA-P1')
        self.other_period_id = self.insert_project_period('Project Beta', 'Phase 1', 'BETA-P1')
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

    def insert_contract(self, contract_no='HT-SUP-001', project_period_id=None):
        return self.db.execute_write(
            '''
            INSERT INTO contract_master
                (contract_no, contract_name, project_period_id, is_cross_period,
                 contract_amount_origin)
            VALUES (?, ?, ?, ?, ?)
            ''',
            (
                contract_no,
                'Supplement Source Contract',
                project_period_id or self.period_id,
                0,
                1000,
            ),
        )

    def get_supplement(self, supplement_id):
        rows = self.db.execute_query(
            'SELECT * FROM contract_supplement WHERE supplement_id = ?',
            (supplement_id,),
        )
        return rows[0] if rows else None

    def test_contract_supplement_insert_update_delete(self):
        supplement_id = save_contract_supplement(
            self.db,
            {
                'contract_id': self.contract_id,
                'supplement_no': 'BC-001',
                'supplement_name': 'First Supplement',
                'supplement_type': 2,
                'supplement_amount': '88.50',
                'sign_date': '2026-07-08',
                'effective_date': '2026-07-09',
                'affects_origin_amount': 1,
                'file_id': '12',
                'status': 1,
                'remark': 'created',
            },
        )

        inserted = self.get_supplement(supplement_id)
        self.assertIsNotNone(inserted)
        self.assertEqual(inserted['contract_id'], self.contract_id)
        self.assertEqual(inserted['project_period_id'], self.period_id)
        self.assertEqual(float(inserted['supplement_amount']), 88.5)

        save_contract_supplement(
            self.db,
            {
                'contract_id': self.contract_id,
                'supplement_no': 'BC-001-UPDATED',
                'supplement_name': 'Updated Supplement',
                'supplement_type': 9,
                'supplement_amount': 99,
                'sign_date': '',
                'effective_date': '',
                'affects_origin_amount': 0,
                'file_id': '13',
                'status': 0,
                'remark': 'updated',
            },
            supplement_id=supplement_id,
        )

        updated = self.get_supplement(supplement_id)
        self.assertEqual(updated['supplement_no'], 'BC-001-UPDATED')
        self.assertEqual(updated['supplement_type'], 9)
        self.assertEqual(float(updated['supplement_amount']), 99)
        self.assertEqual(updated['affects_origin_amount'], 0)
        self.assertEqual(updated['status'], 0)

        rows = get_contract_supplements(self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['contract_no'], 'HT-SUP-001')

        delete_contract_supplement(self.db, supplement_id)
        self.assertIsNone(self.get_supplement(supplement_id))

    def test_project_period_is_taken_from_selected_contract(self):
        other_contract_id = self.insert_contract(
            contract_no='HT-SUP-002',
            project_period_id=self.other_period_id,
        )

        supplement_id = save_contract_supplement(
            self.db,
            {
                'contract_id': other_contract_id,
                'supplement_amount': 1,
            },
        )

        inserted = self.get_supplement(supplement_id)
        self.assertEqual(inserted['project_period_id'], self.other_period_id)

    def test_invalid_contract_id_is_blocked_by_foreign_key(self):
        with self.assertRaises(ValueError):
            save_contract_supplement(
                self.db,
                {
                    'contract_id': 999999,
                    'supplement_amount': 1,
                },
            )

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                '''
                INSERT INTO contract_supplement
                    (contract_id, project_period_id, supplement_amount)
                VALUES (?, ?, ?)
                ''',
                (999999, self.period_id, 1),
            )

    def test_contract_delete_is_blocked_when_referenced_by_supplement(self):
        save_contract_supplement(
            self.db,
            {
                'contract_id': self.contract_id,
                'supplement_amount': 1,
            },
        )

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                'DELETE FROM contract_master WHERE contract_id = ?',
                (self.contract_id,),
            )


class ContractSupplementLogicTest(unittest.TestCase):
    def test_contract_id_parser(self):
        self.assertEqual(parse_contract_id('HT-001 - Contract / Project (ID:12)'), 12)
        self.assertIsNone(parse_contract_id(''))
        self.assertIsNone(parse_contract_id('HT-001 - Contract'))

    def test_amount_parser_accepts_blank_and_positive_amounts(self):
        self.assertEqual(parse_supplement_amount(''), 0)
        self.assertEqual(parse_supplement_amount(' 88.60 '), 88.6)

    def test_amount_parser_rejects_invalid_and_negative_amounts(self):
        with self.assertRaises(ValueError):
            parse_supplement_amount('abc')
        with self.assertRaises(ValueError):
            parse_supplement_amount('-1')

    def test_date_text_gives_basic_format_guard(self):
        self.assertEqual(validate_date_text('', '签订日期'), '')
        self.assertEqual(validate_date_text('2026-07-09', '签订日期'), '2026-07-09')
        with self.assertRaisesRegex(ValueError, 'YYYY-MM-DD'):
            validate_date_text('2026/07/09', '签订日期')


if __name__ == '__main__':
    unittest.main(verbosity=2)
