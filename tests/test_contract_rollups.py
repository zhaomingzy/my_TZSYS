import os
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager


class ContractRollupTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.temp_dir.name, 'ledger_test.db'))
        schema_path = os.path.join(PROJECT_ROOT, 'db_schema.sql')
        with open(schema_path, 'r', encoding='utf-8') as schema_file:
            self.db.connect().executescript(schema_file.read())
        self.db.connect().commit()

        self.period_id = self.db.execute_write(
            '''
            INSERT INTO project_period (project_name, period_name, project_period_code)
            VALUES (?, ?, ?)
            ''',
            ('Rollup Project', 'Phase A', 'RP-A'),
        )
        self.contract_id = self.db.execute_write(
            '''
            INSERT INTO contract_master (
                project_period_id, contract_no, contract_name, contract_amount_origin
            )
            VALUES (?, ?, ?, ?)
            ''',
            (self.period_id, 'HT-ROLL-001', 'Rollup Contract', 1000),
        )

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def get_contract(self):
        rows = self.db.execute_query(
            'SELECT * FROM contract_master WHERE contract_id = ?',
            (self.contract_id,),
        )
        return rows[0]

    def test_refresh_contract_rollups_uses_conservative_status_rules(self):
        self.db.execute_write(
            '''
            INSERT INTO contract_supplement (
                contract_id, project_period_id, supplement_amount,
                affects_origin_amount, status
            )
            VALUES (?, ?, ?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 100, 1, 1),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_supplement (
                contract_id, project_period_id, supplement_amount,
                affects_origin_amount, status
            )
            VALUES (?, ?, ?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 50, 0, 1),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_supplement (
                contract_id, project_period_id, supplement_amount,
                affects_origin_amount, status
            )
            VALUES (?, ?, ?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 30, 1, 0),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_change (
                contract_id, project_period_id, change_amount, approval_status
            )
            VALUES (?, ?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 25, 2),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_change (
                contract_id, project_period_id, change_amount, approval_status
            )
            VALUES (?, ?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 999, 0),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_settlement (
                contract_id, project_period_id, settlement_amount
            )
            VALUES (?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 400),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_settlement (
                contract_id, project_period_id, settlement_amount
            )
            VALUES (?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 50),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_payment (
                contract_id, project_period_id, current_application_amount,
                current_confirmed_output_amount, payment_status
            )
            VALUES (?, ?, ?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 80, 120, 2),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_payment (
                contract_id, project_period_id, current_application_amount,
                current_confirmed_output_amount, payment_status
            )
            VALUES (?, ?, ?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 70, 30, 0),
        )

        refreshed = self.db.refresh_contract_rollups(self.contract_id)

        self.assertEqual(refreshed, 1)
        row = self.get_contract()
        self.assertEqual(float(row['contract_amount_dynamic']), 1125)
        self.assertEqual(float(row['settlement_amount']), 450)
        self.assertEqual(float(row['output_amount_confirmed']), 150)
        self.assertEqual(float(row['paid_amount']), 80)

    def test_search_contracts_matches_contract_and_period_fields(self):
        self.db.refresh_contract_rollups(self.contract_id)

        self.assertEqual(len(self.db.search_contracts('HT-ROLL')), 1)
        self.assertEqual(len(self.db.search_contracts('Rollup Project')), 1)
        self.assertEqual(len(self.db.search_contracts('Phase A')), 1)
        self.assertEqual(self.db.search_contracts('not-found'), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
