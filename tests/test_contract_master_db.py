import os
import sqlite3
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.contract_master_view import (
    build_recognition_message,
    can_confirm_dangerous_delete,
    contract_list_values,
    dangerous_delete_countdown_message,
    get_attachment_file_type_icon_key,
    get_attachment_file_type_style,
    parse_contract_amount_origin,
    parse_project_period_id,
    format_amount_wan,
    resolve_batch_contract_no,
    resolve_contract_file_id,
    summarize_recognition,
    sort_contract_rows,
    validate_required_sign_date,
    validate_required_contract_amount_origin,
)


class ContractMasterDbTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')
        self.db = DatabaseManager(self.db_path)

        schema_path = os.path.join(PROJECT_ROOT, 'db_schema.sql')
        with open(schema_path, 'r', encoding='utf-8') as f:
            self.db.connect().executescript(f.read())
        self.db.connect().commit()

        self.period_id = self.insert_project_period('Project Alpha', 'Phase 1', 'ALPHA-P1')
        self.other_period_id = self.insert_project_period('Project Beta', 'Phase 2', 'BETA-P2')

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def insert_project_period(self, project_name, period_name, code):
        return self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, period_name, project_period_code, project_period_status)
               VALUES (?, ?, ?, ?)''',
            (project_name, period_name, code, 1),
        )

    def insert_contract(self, **overrides):
        values = {
            'contract_no': 'HT-TEST-001',
            'contract_name': 'Contract One',
            'contract_party_a': 'Party A',
            'contract_party_b': 'Party B',
            'sign_date': '2026-07-01',
            'start_date': '2026-07-02',
            'end_date': '2026-12-31',
            'contract_amount_origin': 1000.5,
            'is_cross_period': 0,
            'performance_status': 0,
            'settlement_status': 0,
            'payment_method_desc': 'Bank transfer',
            'file_id': 'contract-one.pdf',
            'project_period_id': self.period_id,
        }
        values.update(overrides)

        return self.db.execute_write(
            '''INSERT INTO contract_master
               (contract_no, contract_name, contract_party_a, contract_party_b,
                sign_date, start_date, end_date, contract_amount_origin,
                is_cross_period, performance_status, settlement_status,
                payment_method_desc, file_id, project_period_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (
                values['contract_no'],
                values['contract_name'],
                values['contract_party_a'],
                values['contract_party_b'],
                values['sign_date'],
                values['start_date'],
                values['end_date'],
                values['contract_amount_origin'],
                values['is_cross_period'],
                values['performance_status'],
                values['settlement_status'],
                values['payment_method_desc'],
                values['file_id'],
                values['project_period_id'],
            ),
        )

    def get_contract(self, contract_id):
        rows = self.db.execute_query(
            'SELECT * FROM contract_master WHERE contract_id = ?',
            (contract_id,),
        )
        return rows[0] if rows else None

    def test_contract_master_insert_update_delete(self):
        contract_id = self.insert_contract()

        inserted = self.get_contract(contract_id)
        self.assertIsNotNone(inserted)
        self.assertEqual(inserted['project_period_id'], self.period_id)
        self.assertEqual(inserted['file_id'], 'contract-one.pdf')

        self.db.execute_write(
            '''UPDATE contract_master
               SET contract_name = ?, contract_amount_origin = ?,
                   is_cross_period = ?, performance_status = ?,
                   project_period_id = ?, file_id = ?,
                   updated_at = CURRENT_TIMESTAMP
               WHERE contract_id = ?''',
            (
                'Contract One Updated',
                1200,
                1,
                1,
                self.other_period_id,
                'contract-one-updated.docx',
                contract_id,
            ),
        )

        updated = self.get_contract(contract_id)
        self.assertEqual(updated['contract_name'], 'Contract One Updated')
        self.assertEqual(float(updated['contract_amount_origin']), 1200)
        self.assertEqual(updated['is_cross_period'], 1)
        self.assertEqual(updated['performance_status'], 1)
        self.assertEqual(updated['project_period_id'], self.other_period_id)
        self.assertEqual(updated['file_id'], 'contract-one-updated.docx')

        self.db.execute_write(
            'DELETE FROM contract_master WHERE contract_id = ?',
            (contract_id,),
        )
        self.assertIsNone(self.get_contract(contract_id))

    def test_contract_master_update_can_preserve_existing_file_id(self):
        contract_id = self.insert_contract(file_id='original.pdf')
        existing_file_id = self.get_contract(contract_id)['file_id']
        resolved_file_id = resolve_contract_file_id(None, existing_file_id)

        self.db.execute_write(
            '''UPDATE contract_master
               SET contract_amount_origin = ?, file_id = ?, updated_at = CURRENT_TIMESTAMP
               WHERE contract_id = ?''',
            (1500, resolved_file_id, contract_id),
        )

        updated = self.get_contract(contract_id)
        self.assertEqual(float(updated['contract_amount_origin']), 1500)
        self.assertEqual(updated['file_id'], 'original.pdf')

    def test_ocr_review_status_can_complete_and_return_to_pending(self):
        contract_id = self.insert_contract()
        self.db.execute_write(
            'UPDATE contract_master SET ocr_review_status = ? WHERE contract_id = ?',
            (0, contract_id),
        )
        self.assertEqual(
            self.get_contract(contract_id)['ocr_review_status'],
            0,
        )
        self.db.execute_write(
            'UPDATE contract_master SET ocr_review_status = ? WHERE contract_id = ?',
            (1, contract_id),
        )
        self.assertEqual(
            self.get_contract(contract_id)['ocr_review_status'],
            1,
        )

    def test_find_contracts_by_name_finds_same_name_and_can_exclude_current(self):
        contract_id = self.insert_contract(contract_name='Repeated Contract')

        matches = self.db.find_contracts_by_name('Repeated Contract')
        excluded = self.db.find_contracts_by_name('Repeated Contract', exclude_contract_id=contract_id)

        self.assertEqual([row['contract_id'] for row in matches], [contract_id])
        self.assertEqual(excluded, [])

    def test_contract_master_project_period_foreign_key(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.insert_contract(
                contract_no='HT-BAD-FK',
                contract_name='Bad FK Contract',
                project_period_id=999999,
            )

        contract_id = self.insert_contract(
            contract_no='HT-FK-001',
            contract_name='FK Guard Contract',
        )
        self.assertGreater(contract_id, 0)

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                'DELETE FROM project_period WHERE project_period_id = ?',
                (self.period_id,),
            )


class ContractMasterViewLogicTest(unittest.TestCase):
    def test_dangerous_delete_countdown_only_enables_at_zero(self):
        self.assertFalse(can_confirm_dangerous_delete(1))
        self.assertTrue(can_confirm_dangerous_delete(0))
        self.assertEqual(dangerous_delete_countdown_message(5), '请等待 5 秒后确认删除。')
        self.assertEqual(dangerous_delete_countdown_message(0), '已可确认彻底删除。')

    def test_attachment_file_type_styles_use_clear_extension_categories(self):
        self.assertEqual(get_attachment_file_type_style('contract.pdf')[0], 'PDF')
        self.assertEqual(get_attachment_file_type_style('contract.docx')[0], 'DOC')
        self.assertEqual(get_attachment_file_type_style('ledger.xlsx')[0], 'XLS')
        self.assertEqual(get_attachment_file_type_style('site.png')[0], 'IMG')
        self.assertEqual(get_attachment_file_type_icon_key('unknown.bin'), 'file')

    def test_contract_list_values_uses_row_values_not_dict_keys(self):
        row = {
            'contract_id': 7,
            'contract_no': 'HT-TEST-007',
            'contract_name': 'Contract Seven',
        }
        values = contract_list_values(row, ('contract_id', 'contract_no', 'contract_name'))

        self.assertEqual(values, (7, 'HT-TEST-007', 'Contract Seven'))

    def test_contract_list_sort_uses_numeric_or_text_order_by_column(self):
        rows = [
            {'contract_id': 10, 'contract_name': 'Beta', 'contract_amount_origin': 9},
            {'contract_id': 2, 'contract_name': 'Alpha', 'contract_amount_origin': 100},
        ]

        self.assertEqual(
            [row['contract_id'] for row in sort_contract_rows(rows, 'contract_amount_origin')],
            [10, 2],
        )
        self.assertEqual(
            [row['contract_name'] for row in sort_contract_rows(rows, 'contract_name')],
            ['Alpha', 'Beta'],
        )

    def test_project_period_id_parser(self):
        self.assertEqual(parse_project_period_id('Project Alpha / Phase 1 [ALPHA-P1] (ID:7)'), 7)
        self.assertEqual(parse_project_period_id('Project Only (ID:11)'), 11)
        self.assertIsNone(parse_project_period_id(''))
        self.assertIsNone(parse_project_period_id('Project Alpha'))

    def test_amount_parser_accepts_blank_and_positive_amounts(self):
        self.assertEqual(parse_contract_amount_origin(''), 0)
        self.assertEqual(parse_contract_amount_origin(' 88.60 '), 88.6)

    def test_amount_parser_rejects_invalid_and_negative_amounts(self):
        with self.assertRaises(ValueError):
            parse_contract_amount_origin('abc')
        with self.assertRaises(ValueError):
            parse_contract_amount_origin('-1')

    def test_required_amount_rejects_blank_and_accepts_zero(self):
        with self.assertRaisesRegex(ValueError, '原始金额不能为空'):
            validate_required_contract_amount_origin('')
        self.assertEqual(validate_required_contract_amount_origin('0'), 0)

    def test_batch_missing_contract_number_uses_manual_fill_placeholder(self):
        self.assertEqual(resolve_batch_contract_no({}), '识别失败，需手工填报')
        self.assertEqual(resolve_batch_contract_no({'contract_no': 'HT-001'}), 'HT-001')

    def test_contract_list_amount_uses_wan_with_two_decimals(self):
        self.assertEqual(format_amount_wan(619538027.62), '61,953.80')
        self.assertEqual(format_amount_wan(0), '0.00')

    def test_sign_date_is_required_and_must_be_iso_date(self):
        self.assertEqual(validate_required_sign_date('2026-07-11'), '2026-07-11')
        with self.assertRaisesRegex(ValueError, '签约日期不能为空'):
            validate_required_sign_date('')
        with self.assertRaisesRegex(ValueError, '签约日期格式无效'):
            validate_required_sign_date('2026-02-30')

    def test_file_id_resolution_preserves_or_replaces_existing_file(self):
        self.assertEqual(resolve_contract_file_id(None, 'old.pdf'), 'old.pdf')
        self.assertEqual(resolve_contract_file_id('', 'old.pdf'), 'old.pdf')
        self.assertEqual(
            resolve_contract_file_id(os.path.join('C:\\temp', 'new.docx'), 'old.pdf'),
            'new.docx',
        )
        self.assertIsNone(resolve_contract_file_id(None, None))

    def test_recognition_summary_separates_recognized_and_missing_fields(self):
        recognized_labels, missing_labels = summarize_recognition({
            'contract_no': 'HT-001',
            'contract_name': '测试合同',
        })

        self.assertEqual(recognized_labels[:2], [('合同编号', 'HT-001'), ('合同名称', '测试合同')])
        self.assertIn('甲方单位', missing_labels)
        self.assertIn('付款方式', missing_labels)

    def test_recognition_message_lists_recognized_and_missing_fields(self):
        message = build_recognition_message({
            'contract_no': 'HT-001',
            'contract_amount_origin': '1000',
        })

        self.assertIn('已识别字段：', message)
        self.assertIn('- 合同编号: HT-001', message)
        self.assertIn('- 原始金额: 1000', message)
        self.assertIn('未识别字段：', message)

    def test_recognition_summary_uses_default_contract_field_mapping(self):
        recognized_labels, missing_labels = summarize_recognition({'contract_no': 'HT-001'})

        self.assertIn(('合同编号', 'HT-001'), recognized_labels)
        self.assertIn('合同名称', missing_labels)


if __name__ == '__main__':
    unittest.main(verbosity=2)
