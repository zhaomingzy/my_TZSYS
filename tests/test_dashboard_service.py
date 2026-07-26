import os
import tempfile
import unittest

from src.models.db_manager import DatabaseManager
from src.services.dashboard_service import get_dashboard_data


class DashboardServiceTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.temp_dir.name, 'dashboard.db'))
        self.period_a = self.db.execute_write(
            '''INSERT INTO project_period (project_name, period_name, project_period_code)
               VALUES (?, ?, ?)''',
            ('项目甲', '一期', 'A-1'),
        )
        self.period_b = self.db.execute_write(
            '''INSERT INTO project_period (project_name, period_name, project_period_code)
               VALUES (?, ?, ?)''',
            ('项目乙', '二期', 'B-2'),
        )
        self.contract_a = self._insert_contract(
            self.period_a, 'HT-A', '合同甲', 100, performance_status=0, settlement_status=0
        )
        self.contract_b = self._insert_contract(
            self.period_b, 'HT-B', '合同乙', 200, performance_status=1, settlement_status=2
        )
        self.contract_c = self._insert_contract(
            self.period_a, 'HT-C', '零金额合同', None, performance_status=0, settlement_status=1
        )
        self.period_a_second = self.db.execute_write(
            '''INSERT INTO project_period (project_name, period_name, project_period_code)
               VALUES (?, ?, ?)''',
            ('项目甲', '二期', 'A-2'),
        )
        self.contract_d = self._insert_contract(
            self.period_a_second, 'HT-D', '合同丁', 50, performance_status=0, settlement_status=2
        )
        self.db.execute_write(
            '''INSERT INTO contract_supplement
               (contract_id, project_period_id, supplement_amount, affects_origin_amount, status)
               VALUES (?, ?, ?, ?, ?)''',
            (self.contract_a, self.period_a, 20, 1, 1),
        )
        self.db.execute_write(
            '''INSERT INTO contract_settlement
               (contract_id, project_period_id, settlement_amount, settlement_type)
               VALUES (?, ?, ?, ?)''',
            (self.contract_a, self.period_a, 60, 1),
        )
        self.db.execute_write(
            '''INSERT INTO contract_change
               (contract_id, project_period_id, change_no, change_amount)
               VALUES (?, ?, ?, ?)''',
            (self.contract_a, self.period_a, 'BG-A', 15),
        )
        self.db.execute_write(
            '''INSERT INTO contract_payment
               (contract_id, project_period_id, current_application_amount,
                current_confirmed_output_amount, payment_status)
               VALUES (?, ?, ?, ?, ?)''',
            (self.contract_a, self.period_a, 30, 40, 2),
        )

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def _insert_contract(
        self, period_id, contract_no, contract_name, origin_amount,
        performance_status, settlement_status,
    ):
        return self.db.execute_write(
            '''INSERT INTO contract_master
               (project_period_id, contract_no, contract_name, contract_amount_origin,
                performance_status, settlement_status)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (
                period_id, contract_no, contract_name, origin_amount,
                performance_status, settlement_status,
            ),
        )

    def test_unfiltered_dashboard_metrics_and_contracts_share_the_same_scope(self):
        data = get_dashboard_data(database=self.db)

        self.assertEqual(data['metrics']['contract_count'], 4)
        self.assertEqual(data['metrics']['settled_contract_count'], 2)
        self.assertEqual(data['metrics']['contract_amount_origin'], 350)
        self.assertEqual(data['metrics']['contract_amount_dynamic'], 385)
        self.assertEqual(data['metrics']['change_amount'], 15)
        self.assertEqual(data['metrics']['settlement_amount'], 60)
        self.assertEqual(data['metrics']['output_amount_confirmed'], 40)
        self.assertEqual(data['metrics']['paid_amount'], 30)
        self.assertEqual(len(data['contracts']), 4)
        self.assertEqual(
            sum(item['count'] for item in data['performance_distribution']),
            data['metrics']['contract_count'],
        )
        self.assertAlmostEqual(data['progress'][0]['ratio'], 60 / 385)

    def test_period_and_status_filters_work_individually_and_together(self):
        period_data = get_dashboard_data(project_period_id=self.period_a, database=self.db)
        self.assertEqual(period_data['metrics']['contract_count'], 2)
        self.assertEqual(period_data['metrics']['settled_contract_count'], 0)
        self.assertEqual(period_data['metrics']['contract_amount_dynamic'], 135)

        project_data = get_dashboard_data(project_name='项目甲', database=self.db)
        self.assertEqual(project_data['metrics']['contract_count'], 3)
        self.assertEqual(project_data['metrics']['contract_amount_dynamic'], 185)
        self.assertEqual(project_data['metrics']['change_amount'], 15)

        multi_project_data = get_dashboard_data(
            project_name=['项目甲', '项目乙'],
            period_name=['一期', '二期'],
            performance_status=[0, 1],
            settlement_status=[1, 2],
            database=self.db,
        )
        self.assertEqual(multi_project_data['metrics']['contract_count'], 3)

        contract_scope_project_data = get_dashboard_data(
            project_name='项目甲',
            statistics_scope='contract',
            database=self.db,
        )
        self.assertEqual(contract_scope_project_data['metrics']['contract_count'], 3)

        project_period_data = get_dashboard_data(
            project_name='项目甲',
            period_name='二期',
            performance_status=0,
            settlement_status=2,
            database=self.db,
        )
        self.assertEqual([row['contract_no'] for row in project_period_data['contracts']], ['HT-D'])
        self.assertEqual(project_period_data['metrics']['settled_contract_count'], 1)

        performance_data = get_dashboard_data(performance_status=1, database=self.db)
        self.assertEqual([row['contract_no'] for row in performance_data['contracts']], ['HT-B'])

        settlement_data = get_dashboard_data(settlement_status=1, database=self.db)
        self.assertEqual([row['contract_no'] for row in settlement_data['contracts']], ['HT-C'])

        combined = get_dashboard_data(
            project_period_id=self.period_a,
            performance_status=0,
            settlement_status=0,
            database=self.db,
        )
        self.assertEqual([row['contract_no'] for row in combined['contracts']], ['HT-A'])
        self.assertEqual(combined['metrics']['paid_amount'], 30)

        settled_combined = get_dashboard_data(
            project_period_id=self.period_b,
            performance_status=1,
            settlement_status=2,
            database=self.db,
        )
        self.assertEqual(settled_combined['metrics']['contract_count'], 1)
        self.assertEqual(settled_combined['metrics']['settled_contract_count'], 1)

    def test_empty_result_and_zero_dynamic_amount_are_safe(self):
        empty = get_dashboard_data(
            project_period_id=self.period_b,
            performance_status=0,
            database=self.db,
        )
        self.assertEqual(empty['metrics']['contract_count'], 0)
        self.assertEqual(empty['metrics']['settled_contract_count'], 0)
        self.assertEqual(empty['contracts'], [])
        self.assertTrue(all(item['count'] == 0 for item in empty['performance_distribution']))
        self.assertTrue(all(item['ratio'] == 0 for item in empty['progress']))

        zero = get_dashboard_data(settlement_status=1, database=self.db)
        self.assertEqual(zero['metrics']['contract_amount_dynamic'], 0)
        self.assertTrue(all(item['ratio'] == 0 for item in zero['progress']))

    def test_project_period_keyword_filters_dashboard_data_with_existing_scope(self):
        project_match = get_dashboard_data(
            project_period_keyword='项目甲',
            database=self.db,
        )
        self.assertEqual(project_match['metrics']['contract_count'], 3)
        self.assertEqual(project_match['metrics']['contract_amount_dynamic'], 185)
        self.assertEqual(
            {row['key']: row['amount'] for row in project_match['amount_comparison']},
            {
                'contract_amount_origin': 150.0,
                'contract_amount_cost_included': 150.0,
                'contract_amount_dynamic': 185.0,
                'output_amount_confirmed': 40.0,
                'paid_amount': 30.0,
            },
        )

        period_match = get_dashboard_data(
            project_period_keyword='二期',
            performance_status=0,
            database=self.db,
        )
        self.assertEqual([row['contract_no'] for row in period_match['contracts']], ['HT-D'])

        full_period_match = get_dashboard_data(
            project_period_keyword='项目甲 / 二期',
            database=self.db,
        )
        self.assertEqual([row['contract_no'] for row in full_period_match['contracts']], ['HT-D'])

        no_match = get_dashboard_data(
            project_period_keyword='不存在的项目',
            database=self.db,
        )
        self.assertEqual(no_match['metrics']['contract_count'], 0)
        self.assertEqual(no_match['contracts'], [])


if __name__ == '__main__':
    unittest.main()
