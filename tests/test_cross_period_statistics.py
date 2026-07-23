import os
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.contract_cross_view import (
    ensure_cross_master_record,
    get_allocation_completion,
    save_cross_allocation,
)


class CrossPeriodStatisticsTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.temp_dir.name, 'statistics.db'))
        self.period_a = self.db.execute_write(
            'INSERT INTO project_period (project_name, period_name, project_period_code) VALUES (?, ?, ?)',
            ('Project A', 'Phase 1', 'A-1'),
        )
        self.period_b = self.db.execute_write(
            'INSERT INTO project_period (project_name, period_name, project_period_code) VALUES (?, ?, ?)',
            ('Project A', 'Phase 2', 'A-2'),
        )
        self.virtual_period = self.db.ensure_virtual_cross_period('Project A')
        self.non_cross = self.insert_contract(self.period_a, 'NC-1', 200, 0)
        self.cross = self.insert_contract(self.virtual_period, 'CR-1', 1000, 1)
        self.cross_master_id = ensure_cross_master_record(self.db, self.cross)
        save_cross_allocation(self.db, self.cross_master_id, self.period_a, 40, 400)
        save_cross_allocation(self.db, self.cross_master_id, self.period_b, 60, 600)
        self.db.execute_write(
            'INSERT INTO contract_supplement (contract_id, project_period_id, supplement_amount) VALUES (?, ?, ?)',
            (self.cross, self.virtual_period, 100),
        )
        self.db.execute_write(
            'INSERT INTO contract_change (contract_id, project_period_id, change_amount) VALUES (?, ?, ?)',
            (self.cross, self.virtual_period, -20),
        )
        self.db.execute_write(
            '''INSERT INTO contract_settlement
               (contract_id, project_period_id, settlement_amount, settlement_type)
               VALUES (?, ?, ?, ?)''',
            (self.cross, self.virtual_period, 500, 1),
        )
        self.db.execute_write(
            '''INSERT INTO contract_payment
               (contract_id, project_period_id, current_application_amount, current_confirmed_output_amount)
               VALUES (?, ?, ?, ?)''',
            (self.cross, self.virtual_period, 100, 120),
        )
        self.db.refresh_contract_rollups()

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def insert_contract(self, period_id, contract_no, amount, is_cross):
        return self.db.execute_write(
            '''INSERT INTO contract_master
               (project_period_id, contract_no, contract_name, contract_amount_origin, is_cross_period)
               VALUES (?, ?, ?, ?, ?)''',
            (period_id, contract_no, contract_no, amount, is_cross),
        )

    def test_virtual_period_is_hidden_from_normal_period_options(self):
        virtual = self.db.get_project_period(self.virtual_period)
        self.assertEqual(virtual['period_name'], '跨期')
        self.assertNotIn(
            self.virtual_period,
            [option['id'] for option in self.db.get_project_period_options()],
        )

    def test_virtual_period_without_source_project_uses_valid_generated_code(self):
        virtual_period_id = self.db.ensure_virtual_cross_period('Imported External Project')
        virtual = self.db.get_project_period(virtual_period_id)
        self.assertRegex(virtual['project_code'], r'^[A-Z0-9]{1,4}$')
        self.assertEqual(virtual['period_code'], 'KQ')
        self.assertRegex(virtual['project_period_code'], r'^[A-Z0-9]{1,4}-KQ$')

    def test_existing_cross_contract_is_migrated_to_virtual_period_without_changing_allocations(self):
        legacy_cross = self.insert_contract(self.period_a, 'CR-LEGACY', 300, 1)
        legacy_master = ensure_cross_master_record(self.db, legacy_cross)
        allocation_id, _ = save_cross_allocation(
            self.db, legacy_master, self.period_b, 100, 300
        )

        conn = self.db.connect()
        self.db._migrate_existing_cross_contract_periods(conn)
        conn.commit()

        contract = self.db.execute_query(
            'SELECT project_period_id FROM contract_master WHERE contract_id = ?',
            (legacy_cross,),
        )[0]
        master = self.db.execute_query(
            'SELECT project_period_id FROM contract_cross_master WHERE cross_master_id = ?',
            (legacy_master,),
        )[0]
        allocation = self.db.execute_query(
            'SELECT project_period_id FROM contract_cross_allocation WHERE allocation_id = ?',
            (allocation_id,),
        )[0]
        self.assertEqual(contract['project_period_id'], self.virtual_period)
        self.assertEqual(master['project_period_id'], self.virtual_period)
        self.assertEqual(allocation['project_period_id'], self.period_b)

    def test_project_period_scope_uses_non_cross_and_cross_allocations_only(self):
        rows = self.db.get_contract_statistics_rows(
            statistics_scope='project_period',
            project_period_id=self.period_a,
        )
        self.assertEqual({row['contract_no'] for row in rows}, {'NC-1', 'CR-1'})
        cross_row = next(row for row in rows if row['contract_no'] == 'CR-1')
        self.assertEqual(float(cross_row['contract_amount_origin']), 400)
        self.assertEqual(float(cross_row['contract_amount_dynamic']), 432)
        self.assertEqual(float(cross_row['settlement_amount']), 200)
        self.assertEqual(float(cross_row['application_amount']), 40)
        self.assertEqual(float(cross_row['output_amount_confirmed']), 48)
        self.assertEqual(float(cross_row['paid_amount']), 40)

    def test_final_settlement_drives_cross_period_dynamic_amount(self):
        self.db.execute_write(
            '''INSERT INTO contract_settlement
               (contract_id, project_period_id, settlement_amount, settlement_type)
               VALUES (?, ?, ?, ?)''',
            (self.cross, self.virtual_period, 900, 2),
        )
        self.db.refresh_contract_rollups(self.cross)
        rows = self.db.get_contract_statistics_rows(
            statistics_scope='project_period', project_period_id=self.period_a,
        )
        cross_row = next(row for row in rows if row['contract_no'] == 'CR-1')
        self.assertEqual(float(cross_row['contract_amount_dynamic']), 360)

    def test_cross_project_allocations_are_counted_in_each_target_project_only(self):
        target_project_period = self.db.execute_write(
            'INSERT INTO project_period (project_name, period_name, project_period_code) VALUES (?, ?, ?)',
            ('Project B', 'Phase 1', 'B-1'),
        )
        cross_project_contract = self.insert_contract(
            self.virtual_period, 'CR-PROJECT', 1000, 1
        )
        cross_master_id = ensure_cross_master_record(self.db, cross_project_contract)
        save_cross_allocation(self.db, cross_master_id, self.period_a, 40, 400)
        save_cross_allocation(self.db, cross_master_id, target_project_period, 60, 600)

        source_rows = self.db.get_contract_statistics_rows(
            statistics_scope='project_period', project_period_id=self.period_a
        )
        target_rows = self.db.get_contract_statistics_rows(
            statistics_scope='project_period', project_period_id=target_project_period
        )
        source_cross = next(row for row in source_rows if row['contract_no'] == 'CR-PROJECT')
        target_cross = next(row for row in target_rows if row['contract_no'] == 'CR-PROJECT')
        self.assertEqual(float(source_cross['contract_amount_origin']), 400)
        self.assertEqual(float(target_cross['contract_amount_origin']), 600)

        contract_rows = self.db.get_contract_statistics_rows(
            statistics_scope='contract', project_period_id=target_project_period
        )
        self.assertEqual(
            sum(row['contract_no'] == 'CR-PROJECT' for row in contract_rows),
            1,
        )

    def test_contract_scope_ignores_project_period_filter(self):
        rows = self.db.get_contract_statistics_rows(
            statistics_scope='contract',
            project_period_id=self.period_a,
        )
        self.assertEqual({row['contract_no'] for row in rows}, {'NC-1', 'CR-1'})

    def test_origin_amount_can_drive_ratio_and_ratio_can_drive_origin_amount(self):
        cross_master_id = ensure_cross_master_record(self.db, self.cross)
        third_period = self.db.execute_write(
            'INSERT INTO project_period (project_name, period_name, project_period_code) VALUES (?, ?, ?)',
            ('Project A', 'Phase 3', 'A-3'),
        )
        allocation_id, _ = save_cross_allocation(
            self.db, cross_master_id, third_period, 10, 999
        )
        row = next(row for row in self.db.execute_query(
            'SELECT * FROM contract_cross_allocation WHERE allocation_id = ?', (allocation_id,)
        ))
        self.assertEqual(float(row['allocated_origin_amount']), 100)
        save_cross_allocation(
            self.db,
            cross_master_id,
            third_period,
            10,
            250,
            allocation_id=allocation_id,
            origin_input_mode='amount',
        )
        row = self.db.execute_query(
            'SELECT allocation_ratio, allocated_origin_amount FROM contract_cross_allocation WHERE allocation_id = ?',
            (allocation_id,),
        )[0]
        self.assertEqual(float(row['allocated_origin_amount']), 250)
        self.assertEqual(float(row['allocation_ratio']), 25)

    def test_manual_mode_keeps_signed_change_and_reports_incomplete_completion(self):
        self.db.set_cross_allocation_mode(self.cross_master_id, 'change', 'manual')
        allocation = self.db.execute_query(
            '''SELECT allocation_id FROM contract_cross_allocation
               WHERE cross_master_id = ? AND project_period_id = ?''',
            (self.cross_master_id, self.period_a),
        )[0]
        save_cross_allocation(
            self.db,
            self.cross_master_id,
            self.period_a,
            40,
            400,
            allocation_id=allocation['allocation_id'],
            manual_values={'change': -5},
        )
        completion = get_allocation_completion(self.db, self.cross_master_id)
        self.assertFalse(completion['change'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
