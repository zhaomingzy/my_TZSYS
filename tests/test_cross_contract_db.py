import os
import sqlite3
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.contract_cross_view import (
    delete_cross_allocation,
    ensure_all_cross_master_records,
    ensure_cross_master_record,
    get_allocation_warning_text,
    get_allocation_field_summaries,
    get_cross_allocations,
    get_cross_master_rows,
    get_cross_project_allocation_label,
    get_remaining_allocation_defaults,
    save_cross_allocation,
)


class CrossContractDbTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')
        self.db = DatabaseManager(self.db_path)
        self.db.connect()
        self.period_1 = self.insert_project_period('Project Alpha', 'Phase 1', 'ALPHA-P1')
        self.period_2 = self.insert_project_period('Project Alpha', 'Phase 2', 'ALPHA-P2')
        self.period_3 = self.insert_project_period('Project Beta', 'Phase 1', 'BETA-P1')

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

    def insert_contract(self, contract_no='HT-CROSS-001', is_cross_period=1):
        return self.db.execute_write(
            '''
            INSERT INTO contract_master
                (contract_no, contract_name, project_period_id, is_cross_period,
                 contract_amount_origin)
            VALUES (?, ?, ?, ?, ?)
            ''',
            (contract_no, 'Cross Contract', self.period_1, is_cross_period, 1000),
        )

    def cross_master_count(self):
        return self.db.execute_query(
            'SELECT COUNT(*) AS cnt FROM contract_cross_master'
        )[0]['cnt']

    def test_cross_contract_can_generate_master_row(self):
        contract_id = self.insert_contract()

        cross_master_id = ensure_cross_master_record(self.db, contract_id)

        self.assertIsNotNone(cross_master_id)
        rows = get_cross_master_rows(self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['contract_id'], contract_id)
        self.assertEqual(rows[0]['project_period_id'], self.period_1)
        self.assertEqual(float(rows[0]['origin_contract_amount']), 1000)

    def test_cost_included_allocation_drives_ratio_and_keeps_signing_display(self):
        contract_id = self.insert_contract()
        self.db.execute_write(
            'UPDATE contract_master SET contract_amount_non_cost = ? WHERE contract_id = ?',
            (200, contract_id),
        )
        cross_master_id = ensure_cross_master_record(self.db, contract_id)
        save_cross_allocation(self.db, cross_master_id, self.period_1, 50, 400)
        save_cross_allocation(self.db, cross_master_id, self.period_2, 50, 400)
        rows = get_cross_allocations(self.db, cross_master_id)
        self.assertEqual([float(row['allocated_cost_included_amount']) for row in rows], [400, 400])
        self.assertEqual([float(row['allocated_origin_amount']) for row in rows], [500, 500])
        completion = get_allocation_field_summaries(self.db, cross_master_id)[0]
        self.assertEqual(completion['label'], '纳入成本金额')
        self.assertTrue(completion['complete'])

    def test_master_rows_expose_original_contract_amounts_not_allocation_totals(self):
        contract_id = self.insert_contract()
        cross_master_id = ensure_cross_master_record(self.db, contract_id)
        for field_key in ('supplement', 'change', 'settlement', 'application', 'confirmed_output', 'paid'):
            self.db.set_cross_allocation_mode(cross_master_id, field_key, 'manual')
        self.db.execute_write(
            'INSERT INTO contract_supplement (contract_id, project_period_id, supplement_amount) VALUES (?, ?, ?)',
            (contract_id, self.period_1, 20),
        )
        self.db.execute_write(
            'INSERT INTO contract_change (contract_id, project_period_id, change_amount) VALUES (?, ?, ?)',
            (contract_id, self.period_1, -5),
        )
        self.db.execute_write(
            '''INSERT INTO contract_settlement
               (contract_id, project_period_id, settlement_amount, settlement_type)
               VALUES (?, ?, ?, ?)''',
            (contract_id, self.period_1, 40, 1),
        )
        self.db.execute_write(
            '''INSERT INTO contract_payment
               (contract_id, project_period_id, current_application_amount, current_confirmed_output_amount)
               VALUES (?, ?, ?, ?)''',
            (contract_id, self.period_1, 50, 45),
        )
        self.db.refresh_contract_rollups()
        save_cross_allocation(
            self.db, cross_master_id, self.period_1, 60, 600,
            manual_values={
                'supplement': 10,
                'change': -2,
                'settlement': 12,
                'application': 14,
                'confirmed_output': 15,
                'paid': 16,
            },
        )

        row = get_cross_master_rows(self.db)[0]
        self.assertEqual(float(row['origin_contract_amount']), 1000)
        self.assertEqual(float(row['supplement_amount']), 20)
        self.assertEqual(float(row['change_amount']), -5)
        self.assertEqual(float(row['dynamic_contract_amount']), 1015)
        self.assertEqual(float(row['settlement_amount']), 40)
        self.assertEqual(float(row['application_amount']), 50)
        self.assertEqual(float(row['output_amount_confirmed']), 45)
        self.assertEqual(float(row['paid_amount']), 50)

    def test_same_contract_cannot_generate_duplicate_cross_master(self):
        contract_id = self.insert_contract()

        first_id = ensure_cross_master_record(self.db, contract_id)
        second_id = ensure_cross_master_record(self.db, contract_id)

        self.assertEqual(first_id, second_id)
        self.assertEqual(self.cross_master_count(), 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                '''
                INSERT INTO contract_cross_master (
                    contract_id, project_period_id, contract_no, contract_name
                )
                VALUES (?, ?, ?, ?)
                ''',
                (contract_id, self.period_1, 'HT-CROSS-001', 'Duplicate'),
            )

    def test_backfill_only_creates_rows_for_cross_contracts(self):
        cross_id = self.insert_contract('HT-CROSS-001', is_cross_period=1)
        non_cross_id = self.insert_contract('HT-NC-001', is_cross_period=0)

        created = ensure_all_cross_master_records(self.db)

        self.assertEqual(created, 1)
        rows = get_cross_master_rows(self.db)
        self.assertEqual([row['contract_id'] for row in rows], [cross_id])
        self.assertNotIn(non_cross_id, [row['contract_id'] for row in rows])

    def test_can_add_multiple_allocations_and_block_duplicate_period(self):
        contract_id = self.insert_contract()
        cross_master_id = ensure_cross_master_record(self.db, contract_id)

        first_id, first_total = save_cross_allocation(
            self.db, cross_master_id, self.period_1, 60, 600
        )
        second_id, second_total = save_cross_allocation(
            self.db, cross_master_id, self.period_2, 45, 450
        )

        self.assertNotEqual(first_id, second_id)
        self.assertEqual(first_total, 60)
        self.assertEqual(second_total, 105)
        rows = get_cross_allocations(self.db, cross_master_id)
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            [row['project_period_id'] for row in rows],
            [self.period_1, self.period_2],
        )
        with self.assertRaisesRegex(ValueError, '项目分期不能重复'):
            save_cross_allocation(self.db, cross_master_id, self.period_1, 10, 100)

    def test_cross_project_allocation_is_allowed_and_identified(self):
        contract_id = self.insert_contract()
        cross_master_id = ensure_cross_master_record(self.db, contract_id)

        save_cross_allocation(self.db, cross_master_id, self.period_1, 40, 400)
        other_project_allocation_id, _ = save_cross_allocation(
            self.db, cross_master_id, self.period_3, 60, 600
        )

        self.assertEqual(
            get_cross_project_allocation_label(self.db, cross_master_id),
            '跨项目分摊：Project Beta',
        )
        delete_cross_allocation(self.db, other_project_allocation_id)
        self.assertEqual(
            get_cross_project_allocation_label(self.db, cross_master_id),
            '主属项目内分摊',
        )

    def test_virtual_period_cannot_be_used_as_allocation_target(self):
        contract_id = self.insert_contract()
        cross_master_id = ensure_cross_master_record(self.db, contract_id)
        virtual_period_id = self.db.ensure_virtual_cross_period('Project Alpha')

        with self.assertRaisesRegex(ValueError, '不能选择虚拟跨期分期'):
            save_cross_allocation(self.db, cross_master_id, virtual_period_id, 100, 1000)

    def test_allocation_validation_blocks_negative_values(self):
        contract_id = self.insert_contract()
        cross_master_id = ensure_cross_master_record(self.db, contract_id)

        with self.assertRaisesRegex(ValueError, '分摊比例不能为负'):
            save_cross_allocation(self.db, cross_master_id, self.period_1, -1, 100)

        with self.assertRaisesRegex(ValueError, '纳入成本分摊金额不能为负'):
            save_cross_allocation(self.db, cross_master_id, self.period_1, 10, -100)

    def test_new_allocation_defaults_to_unallocated_ratio_and_amount(self):
        contract_id = self.insert_contract()
        cross_master_id = ensure_cross_master_record(self.db, contract_id)
        save_cross_allocation(self.db, cross_master_id, self.period_1, 60, 600)

        defaults = get_remaining_allocation_defaults(self.db, cross_master_id)

        self.assertEqual(defaults['allocation_ratio'], '40.0000')
        self.assertEqual(defaults['allocated_origin_amount'], '400.00')
        self.assertEqual(defaults['origin_input_mode'], 'amount')

    def test_allocation_warning_text_explains_incomplete_fields(self):
        self.assertEqual(get_allocation_warning_text([]), '')
        self.assertEqual(
            get_allocation_warning_text(['原始金额', '结算金额']),
            '未分摊完成：原始金额、结算金额',
        )

    def test_field_summaries_report_remaining_manual_amounts_and_auto_mode(self):
        contract_id = self.insert_contract()
        cross_master_id = ensure_cross_master_record(self.db, contract_id)
        allocation_id, _ = save_cross_allocation(
            self.db, cross_master_id, self.period_1, 60, 600
        )
        self.db.execute_write(
            '''INSERT INTO contract_supplement
               (contract_id, project_period_id, supplement_amount) VALUES (?, ?, ?)''',
            (contract_id, self.period_1, 200),
        )
        self.db.set_cross_allocation_mode(cross_master_id, 'supplement', 'manual')
        save_cross_allocation(
            self.db, cross_master_id, self.period_1, 60, 600,
            allocation_id=allocation_id, manual_values={'supplement': 100},
        )

        summaries = {row['key']: row for row in get_allocation_field_summaries(self.db, cross_master_id)}
        self.assertEqual(summaries['origin']['total'], 1000)
        self.assertEqual(summaries['origin']['allocated'], 600)
        self.assertEqual(summaries['origin']['remaining'], 400)
        self.assertFalse(summaries['origin']['complete'])
        self.assertEqual(summaries['supplement']['total'], 200)
        self.assertEqual(summaries['supplement']['allocated'], 100)
        self.assertEqual(summaries['supplement']['remaining'], 100)
        self.assertFalse(summaries['supplement']['complete'])

        self.db.set_cross_allocation_mode(cross_master_id, 'supplement', 'ratio')
        summaries = {row['key']: row for row in get_allocation_field_summaries(self.db, cross_master_id)}
        self.assertEqual(summaries['supplement']['allocated'], 120)
        self.assertFalse(summaries['supplement']['complete'])

        draft_rows = [dict(row) for row in get_cross_allocations(self.db, cross_master_id)]
        draft_rows[0]['allocation_ratio'] = 100
        draft_summaries = {
            row['key']: row for row in get_allocation_field_summaries(
                self.db,
                cross_master_id,
                allocations=draft_rows,
                modes=self.db.get_cross_allocation_modes(cross_master_id),
            )
        }
        self.assertEqual(draft_summaries['supplement']['allocated'], 200)
        self.assertTrue(draft_summaries['supplement']['complete'])

        save_cross_allocation(self.db, cross_master_id, self.period_2, 40, 400)
        summaries = {row['key']: row for row in get_allocation_field_summaries(self.db, cross_master_id)}
        self.assertEqual(summaries['supplement']['allocated'], 200)
        self.assertTrue(summaries['supplement']['complete'])

    def test_delete_and_foreign_key_behavior(self):
        contract_id = self.insert_contract()
        cross_master_id = ensure_cross_master_record(self.db, contract_id)
        allocation_id, _ = save_cross_allocation(
            self.db, cross_master_id, self.period_1, 50, 500
        )

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                'DELETE FROM contract_cross_master WHERE cross_master_id = ?',
                (cross_master_id,),
            )

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                'DELETE FROM contract_master WHERE contract_id = ?',
                (contract_id,),
            )

        delete_cross_allocation(self.db, allocation_id)
        rows = get_cross_allocations(self.db, cross_master_id)
        self.assertEqual(rows, [])

        self.db.execute_write(
            'DELETE FROM contract_cross_master WHERE cross_master_id = ?',
            (cross_master_id,),
        )
        self.db.execute_write(
            'DELETE FROM contract_master WHERE contract_id = ?',
            (contract_id,),
        )


if __name__ == '__main__':
    unittest.main(verbosity=2)
