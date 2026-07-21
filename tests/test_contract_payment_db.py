import os
import sqlite3
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.contract_selector import (
    SearchableContractSelector,
    contract_result_values,
    filter_contract_options,
    find_contract_option,
    selected_contract_name,
)
from src.views.contract_payment_view import (
    delete_contract_payment,
    evaluate_contract_payment_limit,
    get_contract_options,
    get_new_payment_defaults,
    get_payment,
    get_payment_detail,
    get_payment_row_risk_status,
    get_payment_risk_indicator,
    get_payment_risk_tooltip,
    get_contract_payment_limit_summary,
    get_payment_rows,
    payment_list_values,
    parse_non_negative_amount,
    save_contract_payment,
    sort_payment_rows,
    validate_contract_payment_deletion,
)


class ContractPaymentDbTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')
        self.db = DatabaseManager(self.db_path)
        self.db.connect()
        self.period_id = self.insert_project_period()
        self.other_period_id = self.insert_project_period('Project Beta', 'Phase 2', 'BETA-P2')
        self.contract_id = self.insert_contract(self.period_id)
        self.other_contract_id = self.insert_contract(
            self.other_period_id,
            contract_no='HT-PAY-002',
            contract_name='Payment Contract Two',
        )

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def insert_project_period(self, project_name='Project Alpha', period_name='Phase 1', code='ALPHA-P1'):
        return self.db.execute_write(
            '''
            INSERT INTO project_period
                (project_name, period_name, project_period_code, project_period_status)
            VALUES (?, ?, ?, ?)
            ''',
            (project_name, period_name, code, 1),
        )

    def insert_contract(self, project_period_id, contract_no='HT-PAY-001', contract_name='Payment Contract'):
        return self.db.execute_write(
            '''
            INSERT INTO contract_master
                (contract_no, contract_name, project_period_id, contract_amount_origin)
            VALUES (?, ?, ?, ?)
            ''',
            (contract_no, contract_name, project_period_id, 1000),
        )

    def base_payment_values(self, **overrides):
        values = {
            'contract_id': self.contract_id,
            'current_application_amount': '88.80',
            'current_confirmed_output_amount': '95.60',
            'payment_date': '2026-07-09',
            'payment_status': 0,
            'file_id': 'payment.pdf',
            'remark': 'first payment',
        }
        values.update(overrides)
        return values

    def test_payment_record_can_insert_update_delete_and_preserve_dual_amounts(self):
        payment_id = save_contract_payment(self.db, self.base_payment_values())

        inserted = get_payment(self.db, payment_id)
        self.assertIsNotNone(inserted)
        self.assertEqual(inserted['contract_id'], self.contract_id)
        self.assertEqual(inserted['project_period_id'], self.period_id)
        self.assertEqual(inserted['payment_batch_no'], '第一次')
        self.assertEqual(float(inserted['before_payment_confirmed_output_amount']), 0)
        self.assertEqual(float(inserted['before_payment_paid_amount']), 0)
        self.assertEqual(float(inserted['current_application_amount']), 88.80)
        self.assertEqual(float(inserted['current_confirmed_output_amount']), 95.60)

        save_contract_payment(
            self.db,
            self.base_payment_values(
                contract_id=self.other_contract_id,
                current_application_amount='120',
                current_confirmed_output_amount='140',
                payment_status=2,
            ),
            payment_application_id=payment_id,
        )

        updated = get_payment(self.db, payment_id)
        self.assertEqual(updated['contract_id'], self.other_contract_id)
        self.assertEqual(updated['project_period_id'], self.other_period_id)
        self.assertEqual(updated['payment_batch_no'], '第一次')
        self.assertEqual(updated['file_id'], 'payment.pdf')
        self.assertEqual(float(updated['before_payment_confirmed_output_amount']), 0)
        self.assertEqual(float(updated['before_payment_paid_amount']), 0)
        self.assertEqual(float(updated['current_application_amount']), 120)
        self.assertEqual(float(updated['current_confirmed_output_amount']), 140)
        self.assertEqual(updated['payment_status'], 2)

        save_contract_payment(
            self.db,
            self.base_payment_values(
                contract_id=self.other_contract_id,
                file_id='replacement.pdf',
            ),
            payment_application_id=payment_id,
        )
        self.assertEqual(get_payment(self.db, payment_id)['file_id'], 'replacement.pdf')

        delete_contract_payment(self.db, payment_id)
        self.assertIsNone(get_payment(self.db, payment_id))

    def test_new_payment_uses_master_totals_and_next_batch(self):
        first_id = save_contract_payment(self.db, self.base_payment_values())
        first = get_payment(self.db, first_id)
        self.assertEqual(first['payment_batch_no'], '第一次')

        defaults = get_new_payment_defaults(self.db, self.contract_id)
        self.assertEqual(defaults['payment_batch_no'], '第二次')
        self.assertEqual(defaults['before_payment_confirmed_output_amount'], 95.60)
        self.assertEqual(defaults['before_payment_paid_amount'], 88.80)

        second_id = save_contract_payment(
            self.db,
            self.base_payment_values(
                payment_batch_no='手工批次不会保存',
                before_payment_confirmed_output_amount='999',
                before_payment_paid_amount='999',
                current_application_amount='10',
                current_confirmed_output_amount='12',
            ),
        )
        second = get_payment(self.db, second_id)
        self.assertEqual(second['payment_batch_no'], '第二次')
        self.assertEqual(float(second['before_payment_confirmed_output_amount']), 95.60)
        self.assertEqual(float(second['before_payment_paid_amount']), 88.80)

    def test_contract_search_matches_contract_and_project_fields(self):
        options = get_contract_options(self.db)

        self.assertEqual([item['id'] for item in filter_contract_options(options, 'HT-PAY-001')], [self.contract_id])
        self.assertEqual([item['id'] for item in filter_contract_options(options, 'payment contract two')], [self.other_contract_id])
        self.assertEqual([item['id'] for item in filter_contract_options(options, 'Project Alpha')], [self.contract_id])
        self.assertEqual([item['id'] for item in filter_contract_options(options, 'BETA-P2')], [self.other_contract_id])
        self.assertEqual(filter_contract_options(options, 'missing-contract'), [])
        self.assertEqual(
            contract_result_values(next(item for item in options if item['id'] == self.contract_id)),
            ('HT-PAY-001', 'Payment Contract', 'Project Alpha / Phase 1 [ALPHA-P1]'),
        )
        self.assertEqual(
            selected_contract_name(next(item for item in options if item['id'] == self.contract_id)),
            'Payment Contract',
        )

    def test_contract_search_requires_confirmation_before_selecting(self):
        class FakeTree:
            class TkIndex:
                def __str__(self):
                    return 'headings'

            def __init__(self):
                self.focused_id = None
                self.selected_id = None

            def cget(self, key):
                if key != 'show':
                    raise AssertionError(f'unexpected tree option: {key}')
                return (self.TkIndex(),)

            def identify_row(self, _y):
                return str(self.outer.contract_id)

            def focus(self, item_id=None):
                if item_id is None:
                    return self.focused_id
                self.focused_id = item_id

            def selection_set(self, item_id):
                self.selected_id = item_id

            def selection(self):
                return (self.selected_id,) if self.selected_id else ()

        class FakeButton:
            def __init__(self):
                self.options = {}

            def configure(self, **kwargs):
                self.options.update(kwargs)

        options = get_contract_options(self.db)
        selector = SearchableContractSelector.__new__(SearchableContractSelector)
        selector.options = options
        selector.selected_id = None
        selector.pending_id = None
        selector.result_tree = FakeTree()
        selector.result_tree.outer = self
        selector.confirm_button = FakeButton()

        selector._on_result_click(type('Event', (), {'y': 1})())
        self.assertIsNone(selector.get_selected_id())
        self.assertEqual(selector.get_pending_id(), self.contract_id)
        self.assertEqual(selector.result_tree.focused_id, str(self.contract_id))
        self.assertEqual(selector.result_tree.selected_id, str(self.contract_id))

        confirmed = []
        selector._set_option = lambda option, notify: confirmed.append((option['id'], notify))
        self.assertTrue(selector.confirm_pending_contract())
        self.assertEqual(confirmed, [(self.contract_id, True)])
        self.assertEqual(find_contract_option(options, self.other_contract_id)['id'], self.other_contract_id)
        self.assertIsNone(find_contract_option(options, 999999))

        class FakeSearchVar:
            def __init__(self, value):
                self.value = value

            def set(self, value):
                self.value = value

            def get(self):
                return self.value

        selector.selected_id = self.contract_id
        selector.pending_id = self.other_contract_id
        selector.search_var = FakeSearchVar('待清空')
        selector._updating = False
        restored = []
        selector.refresh_results = lambda: restored.append(True)
        selector.clear_selected_contract()
        self.assertIsNone(selector.get_selected_id())
        self.assertIsNone(selector.get_pending_id())
        self.assertEqual(selector.search_var.get(), '')
        self.assertEqual(restored, [True])
        self.assertEqual(selector.confirm_button.options['text'], '确定选择')

        selector.selected_id = self.contract_id
        cancelled = []
        selector.clear_selected_contract = lambda: cancelled.append(True)
        self.assertTrue(selector.confirm_pending_contract())
        self.assertEqual(cancelled, [True])

        selector.selected_id = self.contract_id
        selector.pending_id = self.other_contract_id
        selector._updating = False
        refreshed = []
        selector.refresh_results = lambda: refreshed.append(True)
        selector._on_search_changed()
        self.assertIsNone(selector.get_selected_id())
        self.assertIsNone(selector.get_pending_id())
        self.assertEqual(refreshed, [True])
        self.assertEqual(selector.confirm_button.options['text'], '确定选择')

    def test_payment_limit_summary_and_statuses(self):
        first_id = save_contract_payment(
            self.db,
            self.base_payment_values(current_application_amount='100', current_confirmed_output_amount='120'),
        )

        edited_summary = get_contract_payment_limit_summary(
            self.db, self.contract_id, 150, 160, payment_application_id=first_id,
        )
        self.assertEqual(edited_summary['cumulative_paid_amount'], 150)
        self.assertEqual(edited_summary['cumulative_confirmed_output_amount'], 160)

        near_assessment = evaluate_contract_payment_limit(
            get_contract_payment_limit_summary(self.db, self.contract_id, 880, 100),
        )
        self.assertEqual([item['key'] for item in near_assessment['near_limit_items']], ['cumulative_paid_amount'])
        self.assertEqual(near_assessment['over_limit_items'], [])

        over_assessment = evaluate_contract_payment_limit(
            get_contract_payment_limit_summary(self.db, self.contract_id, 1001, 1001),
        )
        self.assertEqual(
            {item['key'] for item in over_assessment['over_limit_items']},
            {'cumulative_paid_amount', 'cumulative_confirmed_output_amount'},
        )

        self.db.execute_write(
            'UPDATE contract_master SET contract_amount_origin = 0 WHERE contract_id = ?',
            (self.other_contract_id,),
        )
        zero_dynamic_assessment = evaluate_contract_payment_limit(
            get_contract_payment_limit_summary(self.db, self.other_contract_id, 1, 0),
        )
        self.assertEqual([item['key'] for item in zero_dynamic_assessment['over_limit_items']], ['cumulative_paid_amount'])

    def test_payment_rows_expose_near_and_over_limit_risk_status(self):
        near_id = save_contract_payment(
            self.db,
            self.base_payment_values(current_application_amount='980', current_confirmed_output_amount='100'),
        )
        over_id = save_contract_payment(
            self.db,
            self.base_payment_values(current_application_amount='30', current_confirmed_output_amount='920'),
        )
        rows_by_id = {row['payment_application_id']: row for row in get_payment_rows(self.db)}

        self.assertEqual(get_payment_row_risk_status(rows_by_id[near_id]), 'near_limit')
        self.assertEqual(get_payment_row_risk_status(rows_by_id[over_id]), 'over_limit')
        self.assertEqual(get_payment_risk_indicator(rows_by_id[near_id]), '⚠')
        self.assertEqual(get_payment_risk_indicator(rows_by_id[over_id]), '!!!')
        self.assertIn('接近超额提醒', get_payment_risk_tooltip(rows_by_id[near_id]))
        self.assertIn('累计实付款', get_payment_risk_tooltip(rows_by_id[near_id]))
        self.assertIn('超额提醒', get_payment_risk_tooltip(rows_by_id[over_id]))
        self.assertIn('累计确认产值', get_payment_risk_tooltip(rows_by_id[over_id]))
        self.assertEqual(
            [row['payment_application_id'] for row in sort_payment_rows(
                [rows_by_id[near_id], rows_by_id[over_id]], 'risk_indicator', descending=True,
            )],
            [over_id, near_id],
        )

    def test_only_last_payment_record_for_each_contract_can_be_deleted(self):
        first_id = save_contract_payment(self.db, self.base_payment_values())
        second_id = save_contract_payment(
            self.db,
            self.base_payment_values(current_application_amount='10', current_confirmed_output_amount='12'),
        )
        other_contract_id = save_contract_payment(
            self.db,
            self.base_payment_values(
                contract_id=self.other_contract_id,
                current_application_amount='15',
                current_confirmed_output_amount='16',
            ),
        )

        with self.assertRaisesRegex(ValueError, '仅可删除最后一次的付款记录'):
            validate_contract_payment_deletion(self.db, first_id)
        with self.assertRaisesRegex(ValueError, '仅可删除最后一次的付款记录'):
            delete_contract_payment(self.db, first_id)
        self.assertIsNotNone(get_payment(self.db, first_id))
        self.assertIsNotNone(get_payment(self.db, second_id))

        delete_contract_payment(self.db, second_id)
        self.assertIsNone(get_payment(self.db, second_id))
        self.assertIsNotNone(get_payment(self.db, first_id))

        delete_contract_payment(self.db, other_contract_id)
        self.assertIsNone(get_payment(self.db, other_contract_id))

    def test_payment_detail_read_supports_selection_backfill(self):
        payment_id = save_contract_payment(
            self.db,
            self.base_payment_values(
                remark='detail remark',
            ),
        )

        detail = get_payment_detail(self.db, payment_id)

        self.assertEqual(detail['payment_application_id'], payment_id)
        self.assertEqual(detail['contract_no'], 'HT-PAY-001')
        self.assertEqual(detail['contract_name'], 'Payment Contract')
        self.assertEqual(detail['project_period'], 'Project Alpha / Phase 1 [ALPHA-P1]')
        self.assertEqual(detail['payment_status_label'], '已付款')
        self.assertEqual(detail['remark'], 'detail remark')
        self.assertEqual(float(detail['contract_amount_origin']), 1000)
        self.assertEqual(float(detail['contract_amount_dynamic']), 1000)
        self.assertEqual(float(detail['contract_paid_amount']), 88.80)
        self.assertEqual(float(detail['contract_output_amount_confirmed']), 95.60)
        self.assertAlmostEqual(float(detail['before_payment_paid_ratio']), 0.0)
        self.assertAlmostEqual(float(detail['contract_cumulative_paid_ratio']), 0.0888)

    def test_payment_list_values_and_sorting_use_row_data(self):
        first_id = save_contract_payment(
            self.db,
            self.base_payment_values(
                current_application_amount='9',
                payment_date='2026-07-02',
            ),
        )
        second_id = save_contract_payment(
            self.db,
            self.base_payment_values(
                current_application_amount='100',
                payment_date='2026-07-01',
            ),
        )
        rows = get_payment_rows(self.db)

        values = payment_list_values(
            next(row for row in rows if row['payment_application_id'] == first_id),
            (
                'payment_application_id',
                'payment_batch_no',
                'current_application_amount',
                'cumulative_paid_amount',
                'before_payment_paid_ratio',
                'contract_cumulative_paid_ratio',
                'cumulative_confirmed_output_amount',
            ),
        )
        self.assertEqual(values, (first_id, '第一次', '¥9.00', '¥9.00', '0.00%', '0.90%', '¥95.60'))

        detail = get_payment_detail(self.db, first_id)
        self.assertEqual(
            float(detail['current_confirmed_output_amount']),
            float(next(row for row in rows if row['payment_application_id'] == first_id)['current_confirmed_output_amount']),
        )

        self.assertEqual(
            [row['payment_application_id'] for row in sort_payment_rows(rows, 'current_application_amount')],
            [first_id, second_id],
        )
        self.assertEqual(
            [row['payment_application_id'] for row in sort_payment_rows(rows, 'payment_date')],
            [second_id, first_id],
        )
        self.assertEqual(
            [row['payment_application_id'] for row in sort_payment_rows(rows, 'cumulative_paid_amount')],
            [first_id, second_id],
        )

    def test_negative_amounts_are_rejected(self):
        self.assertEqual(parse_non_negative_amount('¥1,234.50', '本条实付款金额'), 1234.50)
        with self.assertRaises(ValueError):
            parse_non_negative_amount('-0.01', '本条实付款金额')
        with self.assertRaises(ValueError):
            save_contract_payment(
                self.db,
                self.base_payment_values(current_application_amount='-1'),
            )

    def test_invalid_contract_id_is_guarded_and_foreign_key_constrained(self):
        with self.assertRaisesRegex(ValueError, '合同不存在'):
            save_contract_payment(self.db, self.base_payment_values(contract_id=999999))

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                '''
                INSERT INTO contract_payment (
                    contract_id, project_period_id, payment_batch_no,
                    before_payment_confirmed_output_amount, before_payment_paid_amount,
                    current_application_amount, current_confirmed_output_amount
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ''',
                (999999, self.period_id, 'BAD-FK', 0, 0, 1, 1),
            )


if __name__ == '__main__':
    unittest.main(verbosity=2)
