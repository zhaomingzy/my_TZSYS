import os
import sqlite3
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.contract_payment_view import (
    delete_contract_payment,
    get_payment,
    get_payment_detail,
    get_payment_rows,
    payment_list_values,
    parse_non_negative_amount,
    save_contract_payment,
    sort_payment_rows,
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
            'payment_batch_no': 'PAY-001',
            'before_payment_confirmed_output_amount': '300.50',
            'before_payment_paid_amount': '180.25',
            'current_application_amount': '88.80',
            'current_confirmed_output_amount': '95.60',
            'payment_date': '2026-07-09',
            'payment_method': '银行转账',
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
        self.assertEqual(float(inserted['before_payment_confirmed_output_amount']), 300.50)
        self.assertEqual(float(inserted['before_payment_paid_amount']), 180.25)
        self.assertEqual(float(inserted['current_application_amount']), 88.80)
        self.assertEqual(float(inserted['current_confirmed_output_amount']), 95.60)

        save_contract_payment(
            self.db,
            self.base_payment_values(
                contract_id=self.other_contract_id,
                payment_batch_no='PAY-002',
                before_payment_confirmed_output_amount='700',
                before_payment_paid_amount='500',
                current_application_amount='120',
                current_confirmed_output_amount='140',
                payment_status=2,
            ),
            payment_application_id=payment_id,
        )

        updated = get_payment(self.db, payment_id)
        self.assertEqual(updated['contract_id'], self.other_contract_id)
        self.assertEqual(updated['project_period_id'], self.other_period_id)
        self.assertEqual(updated['payment_batch_no'], 'PAY-002')
        self.assertEqual(updated['file_id'], 'payment.pdf')
        self.assertEqual(float(updated['before_payment_confirmed_output_amount']), 700)
        self.assertEqual(float(updated['before_payment_paid_amount']), 500)
        self.assertEqual(float(updated['current_application_amount']), 120)
        self.assertEqual(float(updated['current_confirmed_output_amount']), 140)
        self.assertEqual(updated['payment_status'], 2)

        save_contract_payment(
            self.db,
            self.base_payment_values(
                contract_id=self.other_contract_id,
                payment_batch_no='PAY-003',
                file_id='replacement.pdf',
            ),
            payment_application_id=payment_id,
        )
        self.assertEqual(get_payment(self.db, payment_id)['file_id'], 'replacement.pdf')

        delete_contract_payment(self.db, payment_id)
        self.assertIsNone(get_payment(self.db, payment_id))

    def test_payment_detail_read_supports_selection_backfill(self):
        payment_id = save_contract_payment(
            self.db,
            self.base_payment_values(
                payment_batch_no='PAY-DETAIL',
                payment_method='Bank transfer',
                remark='detail remark',
            ),
        )

        detail = get_payment_detail(self.db, payment_id)

        self.assertEqual(detail['payment_application_id'], payment_id)
        self.assertEqual(detail['contract_no'], 'HT-PAY-001')
        self.assertEqual(detail['contract_name'], 'Payment Contract')
        self.assertEqual(detail['project_period'], 'Project Alpha / Phase 1 [ALPHA-P1]')
        self.assertEqual(detail['payment_status_label'], '待审核')
        self.assertEqual(detail['payment_method'], 'Bank transfer')
        self.assertEqual(detail['remark'], 'detail remark')

    def test_payment_list_values_and_sorting_use_row_data(self):
        first_id = save_contract_payment(
            self.db,
            self.base_payment_values(
                payment_batch_no='PAY-SMALL',
                current_application_amount='9',
                payment_date='2026-07-02',
            ),
        )
        second_id = save_contract_payment(
            self.db,
            self.base_payment_values(
                payment_batch_no='PAY-LARGE',
                current_application_amount='100',
                payment_date='2026-07-01',
            ),
        )
        rows = get_payment_rows(self.db)

        values = payment_list_values(
            next(row for row in rows if row['payment_application_id'] == first_id),
            ('payment_application_id', 'payment_batch_no', 'current_application_amount'),
        )
        self.assertEqual(values, (first_id, 'PAY-SMALL', '9.00'))

        self.assertEqual(
            [row['payment_application_id'] for row in sort_payment_rows(rows, 'current_application_amount')],
            [first_id, second_id],
        )
        self.assertEqual(
            [row['payment_application_id'] for row in sort_payment_rows(rows, 'payment_date')],
            [second_id, first_id],
        )

    def test_negative_amounts_are_rejected(self):
        with self.assertRaises(ValueError):
            parse_non_negative_amount('-0.01', '本条申请付款金额')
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
