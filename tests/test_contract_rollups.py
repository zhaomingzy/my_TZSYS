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

    def test_dynamic_amount_uses_cost_included_amount_without_final_settlement(self):
        self.db.execute_write(
            'UPDATE contract_master SET contract_amount_non_cost = ? WHERE contract_id = ?',
            (200, self.contract_id),
        )
        self.db.refresh_contract_rollups(self.contract_id)
        self.assertEqual(float(self.get_contract()['contract_amount_dynamic']), 800)

        self.db.execute_write(
            '''INSERT INTO contract_settlement
               (contract_id, project_period_id, settlement_amount, settlement_type)
               VALUES (?, ?, ?, ?)''',
            (self.contract_id, self.period_id, 0, 2),
        )
        self.db.refresh_contract_rollups(self.contract_id)
        self.assertEqual(float(self.get_contract()['contract_amount_dynamic']), 0)

    def test_export_exposes_signing_and_cost_amount_fields(self):
        self.db.execute_write(
            'UPDATE contract_master SET contract_amount_non_cost = ? WHERE contract_id = ?',
            (120, self.contract_id),
        )
        preview = self.db.build_contract_export_preview(
            ['contract_amount_origin', 'contract_amount_cost_included', 'contract_amount_non_cost'],
        )
        self.assertEqual([field['label'] for field in preview['fields']], ['签约金额', '纳入成本金额', '不纳入成本金额'])
        self.assertEqual(preview['rows'][0]['contract_amount_origin'], 1000)
        self.assertEqual(preview['rows'][0]['contract_amount_cost_included'], 880)
        self.assertEqual(preview['rows'][0]['contract_amount_non_cost'], 120)

    def test_refresh_contract_rollups_treats_recorded_rows_as_effective(self):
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
                contract_id, project_period_id, settlement_amount, settlement_type
            )
            VALUES (?, ?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 400, 1),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_settlement (
                contract_id, project_period_id, settlement_amount, settlement_type
            )
            VALUES (?, ?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 50, 1),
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
        self.assertEqual(float(row['contract_amount_dynamic']), 2154)
        self.assertEqual(float(row['settlement_amount']), 450)
        self.assertEqual(float(row['output_amount_confirmed']), 150)
        self.assertEqual(float(row['paid_amount']), 150)

    def test_contract_detail_exposes_downstream_amounts_for_read_only_master_view(self):
        self.db.execute_write(
            '''INSERT INTO contract_supplement
               (contract_id, project_period_id, supplement_amount, affects_origin_amount, status)
               VALUES (?, ?, ?, ?, ?)''',
            (self.contract_id, self.period_id, 100, 1, 1),
        )
        self.db.execute_write(
            '''INSERT INTO contract_change
               (contract_id, project_period_id, change_amount, approval_status)
               VALUES (?, ?, ?, ?)''',
            (self.contract_id, self.period_id, 25, 2),
        )
        self.db.execute_write(
            '''INSERT INTO contract_payment
               (contract_id, project_period_id, current_application_amount,
                current_confirmed_output_amount, payment_status)
               VALUES (?, ?, ?, ?, ?)''',
            (self.contract_id, self.period_id, 90, 120, 2),
        )
        self.db.refresh_contract_rollups(self.contract_id)

        detail = self.db.get_contract_detail(self.contract_id)

        self.assertEqual(detail['project_name'], 'Rollup Project')
        self.assertEqual(float(detail['supplement_amount']), 100)
        self.assertEqual(float(detail['change_amount']), 25)
        self.assertEqual(float(detail['application_amount']), 90)
        self.assertEqual(float(detail['contract_amount_dynamic']), 1125)
        self.assertEqual(float(detail['output_amount_confirmed']), 120)
        self.assertEqual(float(detail['paid_amount']), 90)

    def test_final_settlement_overrides_dynamic_amount_including_zero(self):
        self.db.execute_write(
            '''INSERT INTO contract_supplement
               (contract_id, project_period_id, supplement_amount, affects_origin_amount)
               VALUES (?, ?, ?, ?)''',
            (self.contract_id, self.period_id, 100, 1),
        )
        self.db.execute_write(
            '''INSERT INTO contract_change
               (contract_id, project_period_id, change_amount)
               VALUES (?, ?, ?)''',
            (self.contract_id, self.period_id, 25),
        )
        self.db.execute_write(
            '''INSERT INTO contract_settlement
               (contract_id, project_period_id, settlement_amount, settlement_type)
               VALUES (?, ?, ?, ?)''',
            (self.contract_id, self.period_id, 500, 1),
        )
        self.db.refresh_contract_rollups(self.contract_id)
        self.assertEqual(float(self.get_contract()['contract_amount_dynamic']), 1125)

        final_id = self.db.execute_write(
            '''INSERT INTO contract_settlement
               (contract_id, project_period_id, settlement_amount, settlement_type)
               VALUES (?, ?, ?, ?)''',
            (self.contract_id, self.period_id, 800, 2),
        )
        self.db.refresh_contract_rollups(self.contract_id)
        self.assertEqual(float(self.get_contract()['contract_amount_dynamic']), 800)

        self.db.execute_write(
            'UPDATE contract_settlement SET settlement_amount = ? WHERE settlement_id = ?',
            (0, final_id),
        )
        self.db.refresh_contract_rollups(self.contract_id)
        self.assertEqual(float(self.get_contract()['contract_amount_dynamic']), 0)

        self.db.execute_write('DELETE FROM contract_settlement WHERE settlement_id = ?', (final_id,))
        self.db.refresh_contract_rollups(self.contract_id)
        self.assertEqual(float(self.get_contract()['contract_amount_dynamic']), 1125)

    def test_search_contracts_matches_contract_and_period_fields(self):
        self.db.refresh_contract_rollups(self.contract_id)

        self.assertEqual(len(self.db.search_contracts('HT-ROLL')), 1)
        self.assertEqual(len(self.db.search_contracts('Rollup Project')), 1)
        self.assertEqual(len(self.db.search_contracts('Phase A')), 1)
        self.assertEqual(self.db.search_contracts('not-found'), [])

    def test_contract_export_preview_respects_field_order_and_filters(self):
        other_period_id = self.db.execute_write(
            '''
            INSERT INTO project_period (project_name, period_name, project_period_code)
            VALUES (?, ?, ?)
            ''',
            ('Other Project', 'Phase B', 'OP-B'),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_master (
                project_period_id, contract_no, contract_name, contract_amount_origin,
                is_cross_period, performance_status, settlement_status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ''',
            (other_period_id, 'HT-OTHER-001', 'Other Contract', 2000, 1, 1, 2),
        )

        preview = self.db.build_contract_export_preview(
            ['contract_name', 'contract_no', 'project_name'],
            {
                'contract_keyword': 'ROLL',
                'project_keyword': 'Project',
                'is_cross_period': '0',
                'performance_status': '0',
                'settlement_status': '0',
            },
        )

        self.assertEqual(
            [field['key'] for field in preview['fields']],
            ['contract_name', 'contract_no', 'project_name'],
        )
        self.assertEqual(len(preview['rows']), 1)
        self.assertEqual(list(preview['rows'][0].keys()), ['contract_name', 'contract_no', 'project_name'])
        self.assertEqual(preview['rows'][0]['contract_no'], 'HT-ROLL-001')

    def test_contract_export_preview_uses_refreshed_rollup_fields(self):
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
            INSERT INTO contract_change (
                contract_id, project_period_id, change_amount, approval_status
            )
            VALUES (?, ?, ?, ?)
            ''',
            (self.contract_id, self.period_id, 25, 2),
        )

        preview = self.db.build_contract_export_preview(
            ['contract_no', 'contract_amount_dynamic'],
            {'contract_keyword': 'HT-ROLL'},
        )

        self.assertEqual(len(preview['rows']), 1)
        self.assertEqual(float(preview['rows'][0]['contract_amount_dynamic']), 1125)

    def test_contract_export_preview_filters_by_project_period_and_sign_date(self):
        self.db.execute_write(
            'UPDATE contract_master SET sign_date = ? WHERE contract_id = ?',
            ('2025-03-15', self.contract_id),
        )
        other_period_id = self.db.execute_write(
            '''
            INSERT INTO project_period (project_name, period_name, project_period_code)
            VALUES (?, ?, ?)
            ''',
            ('Rollup Project', 'Phase B', 'RP-B'),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_master (
                project_period_id, contract_no, contract_name,
                contract_amount_origin, sign_date
            )
            VALUES (?, ?, ?, ?, ?)
            ''',
            (other_period_id, 'HT-ROLL-002', 'Later Contract', 2000, '2025-04-01'),
        )

        preview = self.db.build_contract_export_preview(
            ['contract_no', 'sign_date'],
            {
                'project_name': 'Rollup Project',
                'project_period_id': self.period_id,
                'sign_date_from': '2025-03-01',
                'sign_date_to': '2025-03-31',
            },
        )

        self.assertEqual(len(preview['rows']), 1)
        self.assertEqual(preview['rows'][0]['contract_no'], 'HT-ROLL-001')

    def test_contract_export_preview_filters_parties_and_settlement_required(self):
        other_period_id = self.db.execute_write(
            '''
            INSERT INTO project_period (project_name, period_name, project_period_code)
            VALUES (?, ?, ?)
            ''',
            ('Rollup Project', 'Phase B', 'RP-B'),
        )
        self.db.execute_write(
            '''
            UPDATE contract_master
            SET contract_party_a = ?, contract_party_b = ?, settlement_required = ?
            WHERE contract_id = ?
            ''',
            ('甲方集团', '乙方建设', 1, self.contract_id),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_master (
                project_period_id, contract_no, contract_name, contract_amount_origin,
                contract_party_a, contract_party_b, settlement_required
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ''',
            (other_period_id, 'HT-PARTY-002', '无需结算合同', 2000, '甲方集团', '乙方建设', 0),
        )
        self.db.execute_write(
            '''
            INSERT INTO contract_master (
                project_period_id, contract_no, contract_name, contract_amount_origin,
                contract_party_a, contract_party_b, settlement_required
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            ''',
            (other_period_id, 'HT-PARTY-003', '未选择结算合同', 3000, '甲方集团', '其他单位', None),
        )

        contract_preview = self.db.build_contract_export_preview(
            ['contract_no', 'settlement_required_label'],
            {
                'statistics_scope': 'contract',
                'party_a_keyword': '甲方',
                'party_b_keyword': '乙方',
                'settlement_required': '0',
            },
        )
        self.assertEqual([row['contract_no'] for row in contract_preview['rows']], ['HT-PARTY-002'])
        self.assertEqual(contract_preview['rows'][0]['settlement_required_label'], '否')

        period_preview = self.db.build_contract_export_preview(
            ['contract_no', 'settlement_required_label'],
            {
                'statistics_scope': 'project_period',
                'project_period_id': other_period_id,
                'party_a_keyword': '甲方',
                'settlement_required': 'unset',
            },
        )
        self.assertEqual([row['contract_no'] for row in period_preview['rows']], ['HT-PARTY-003'])
        self.assertEqual(period_preview['rows'][0]['settlement_required_label'], '')

    def test_contract_export_preview_filters_cost_category(self):
        other_period_id = self.db.execute_write(
            '''INSERT INTO project_period (project_name, period_name, project_period_code)
               VALUES (?, ?, ?)''',
            ('Rollup Project', '成本分期', 'RP-COST'),
        )
        self.db.execute_write(
            'UPDATE contract_master SET cost_category = ? WHERE contract_id = ?',
            ('营销费用', self.contract_id),
        )
        self.db.execute_write(
            '''INSERT INTO contract_master
               (project_period_id, contract_no, contract_name, contract_amount_origin, cost_category)
               VALUES (?, ?, ?, ?, ?)''',
            (other_period_id, 'HT-COST-002', '建安合同', 2000, '建安成本'),
        )

        preview = self.db.build_contract_export_preview(
            ['contract_no', 'cost_category'],
            {'cost_category': '营销费用'},
        )

        self.assertEqual(preview['rows'], [{'contract_no': 'HT-ROLL-001', 'cost_category': '营销费用'}])

    def test_export_statistics_scope_uses_cross_contract_owner_project(self):
        owner_virtual_period = self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, period_name, project_period_code, is_virtual_cross_period)
               VALUES (?, ?, ?, ?)''',
            ('主属项目', '跨期', 'OWNER-CROSS', 1),
        )
        allocated_period = self.db.execute_write(
            '''INSERT INTO project_period (project_name, period_name, project_period_code)
               VALUES (?, ?, ?)''',
            ('分摊项目', '一期', 'TARGET-1'),
        )
        cross_contract_id = self.db.execute_write(
            '''INSERT INTO contract_master
               (project_period_id, contract_no, contract_name, contract_amount_origin, is_cross_period)
               VALUES (?, ?, ?, ?, ?)''',
            (owner_virtual_period, 'HT-CROSS-OWNER', '跨期主属合同', 800, 1),
        )
        cross_master_id = self.db.execute_write(
            '''INSERT INTO contract_cross_master
               (contract_id, project_period_id, contract_no, contract_name, origin_contract_amount)
               VALUES (?, ?, ?, ?, ?)''',
            (cross_contract_id, owner_virtual_period, 'HT-CROSS-OWNER', '跨期主属合同', 800),
        )
        self.db.execute_write(
            '''INSERT INTO contract_cross_allocation
               (cross_master_id, project_period_id, allocation_ratio, allocated_origin_amount)
               VALUES (?, ?, ?, ?)''',
            (cross_master_id, allocated_period, 100, 800),
        )

        contract_scope = self.db.build_contract_export_preview(
            ['contract_no', 'project_name', 'period_name'],
            {
                'statistics_scope': 'contract',
                'project_name': '主属项目',
                'project_period_id': allocated_period,
            },
        )
        period_scope = self.db.build_contract_export_preview(
            ['contract_no', 'project_name', 'period_name'],
            {
                'statistics_scope': 'project_period',
                'project_period_id': allocated_period,
            },
        )

        self.assertEqual([row['contract_no'] for row in contract_scope['rows']], ['HT-CROSS-OWNER'])
        self.assertEqual(contract_scope['rows'][0]['project_name'], '主属项目')
        self.assertEqual([row['contract_no'] for row in period_scope['rows']], ['HT-CROSS-OWNER'])
        self.assertEqual(period_scope['rows'][0]['project_name'], '分摊项目')

    def test_contract_export_preview_validates_sign_date_range(self):
        with self.assertRaisesRegex(ValueError, 'YYYY-MM-DD'):
            self.db.build_contract_export_preview(
                ['contract_no'],
                {'sign_date_from': '2025/03/01'},
            )

        with self.assertRaisesRegex(ValueError, '起始日期'):
            self.db.build_contract_export_preview(
                ['contract_no'],
                {'sign_date_from': '2025-04-01', 'sign_date_to': '2025-03-01'},
            )

    def test_contract_export_preview_rejects_invalid_or_empty_fields(self):
        with self.assertRaises(ValueError):
            self.db.build_contract_export_preview([], {})

        with self.assertRaises(ValueError):
            self.db.build_contract_export_preview(['contract_no', 'bad_field'], {})


if __name__ == '__main__':
    unittest.main(verbosity=2)
