import os
import sqlite3
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.contract_selector import filter_contract_options
from src.views.contract_supplement_view import (
    build_supplement_defaults,
    delete_contract_supplement,
    get_contract_supplement_detail,
    get_contract_supplements,
    get_contract_options,
    list_row_values,
    parse_contract_id,
    parse_supplement_amount,
    recognized_supplement_field_values,
    save_contract_supplement,
    sort_supplement_rows,
    sync_supplement_primary_attachment,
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

    def test_contract_options_support_shared_live_search_fields(self):
        options = get_contract_options(self.db)
        for keyword in ('HT-SUP-001', 'Supplement Source Contract', 'Project Alpha', 'ALPHA-P1'):
            self.assertEqual(
                [option['id'] for option in filter_contract_options(options, keyword)],
                [self.contract_id],
            )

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
        self.assertEqual(updated['file_id'], '13')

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

    def test_detail_read_supports_selection_fill_and_list_values(self):
        supplement_id = save_contract_supplement(
            self.db,
            {
                'contract_id': self.contract_id,
                'supplement_no': 'BC-DETAIL',
                'supplement_name': 'Detail Supplement',
                'supplement_type': 1,
                'supplement_amount': '35.20',
                'sign_date': '2026-07-10',
                'effective_date': '2026-07-11',
                'affects_origin_amount': 1,
                'file_id': '18',
                'status': 1,
                'remark': 'detail row',
            },
        )

        detail = get_contract_supplement_detail(self.db, supplement_id)

        self.assertIsNotNone(detail)
        self.assertEqual(detail['supplement_no'], 'BC-DETAIL')
        self.assertEqual(detail['contract_no'], 'HT-SUP-001')
        self.assertEqual(detail['project_name'], 'Project Alpha')
        self.assertEqual(float(detail['contract_amount_dynamic']), 1035.2)
        values = list_row_values(
            detail,
            ('supplement_id', 'project_period', 'supplement_type', 'supplement_amount', 'status'),
        )
        self.assertEqual(values[0], supplement_id)
        self.assertEqual(values[1], 'Project Alpha / Phase 1 [ALPHA-P1]')
        self.assertEqual(values[2], '一般补充')
        self.assertEqual(values[3], '35.20')
        self.assertEqual(values[4], '生效')

    def test_update_preserves_existing_file_id_when_no_new_attachment(self):
        supplement_id = save_contract_supplement(
            self.db,
            {
                'contract_id': self.contract_id,
                'supplement_amount': 1,
                'file_id': 'old-file',
            },
        )

        save_contract_supplement(
            self.db,
            {
                'contract_id': self.contract_id,
                'supplement_amount': 2,
                'file_id': self.get_supplement(supplement_id)['file_id'],
            },
            supplement_id=supplement_id,
        )

        self.assertEqual(self.get_supplement(supplement_id)['file_id'], 'old-file')

    def test_primary_attachment_sync_uses_newest_remaining_attachment(self):
        supplement_id = save_contract_supplement(
            self.db, {'contract_id': self.contract_id, 'supplement_amount': 1}
        )
        older_attachment_id = self.db.execute_write(
            '''INSERT INTO attachment
               (file_path, file_name, file_type, file_size, related_table, related_id)
               VALUES (?, ?, ?, ?, ?, ?)''',
            ('older.pdf', 'older.pdf', 'PDF', 10, 'contract_supplement', supplement_id),
        )
        newer_attachment_id = self.db.execute_write(
            '''INSERT INTO attachment
               (file_path, file_name, file_type, file_size, related_table, related_id)
               VALUES (?, ?, ?, ?, ?, ?)''',
            ('newer.pdf', 'newer.pdf', 'PDF', 20, 'contract_supplement', supplement_id),
        )

        self.assertEqual(
            sync_supplement_primary_attachment(self.db, supplement_id), str(newer_attachment_id)
        )
        self.db.execute_write('DELETE FROM attachment WHERE attachment_id = ?', (newer_attachment_id,))
        self.assertEqual(
            sync_supplement_primary_attachment(self.db, supplement_id), str(older_attachment_id)
        )
        self.db.execute_write('DELETE FROM attachment WHERE attachment_id = ?', (older_attachment_id,))
        self.assertIsNone(sync_supplement_primary_attachment(self.db, supplement_id))

    def test_sort_supplement_rows_uses_numeric_date_and_text_rules(self):
        first_id = save_contract_supplement(
            self.db,
            {
                'contract_id': self.contract_id,
                'supplement_no': 'B',
                'supplement_amount': 200,
                'sign_date': '2026-07-11',
            },
        )
        second_id = save_contract_supplement(
            self.db,
            {
                'contract_id': self.contract_id,
                'supplement_no': 'A',
                'supplement_amount': 50,
                'sign_date': '2026-07-10',
            },
        )
        rows = get_contract_supplements(self.db)

        by_amount = sort_supplement_rows(rows, 'supplement_amount')
        by_date_desc = sort_supplement_rows(rows, 'sign_date', descending=True)
        by_text = sort_supplement_rows(rows, 'supplement_no')

        self.assertEqual([row['supplement_id'] for row in by_amount], [second_id, first_id])
        self.assertEqual([row['supplement_id'] for row in by_date_desc], [first_id, second_id])
        self.assertEqual([row['supplement_id'] for row in by_text], [second_id, first_id])


class ContractSupplementLogicTest(unittest.TestCase):
    def test_selected_contract_generates_two_digit_supplement_number_and_name(self):
        defaults = build_supplement_defaults('HT-2026-01', '示例合同', 1)
        self.assertEqual(defaults['supplement_no'], 'HT-2026-01-B01')
        self.assertEqual(defaults['supplement_name'], '示例合同补充协议')
        self.assertEqual(defaults['name_suffix_start'], len('示例合同'))

        next_defaults = build_supplement_defaults('HT-2026-01', '示例合同', 12)
        self.assertEqual(next_defaults['supplement_no'], 'HT-2026-01-B12')

    def test_recognized_fields_map_to_supplement_source_fields(self):
        values = recognized_supplement_field_values(
            {
                'contract_no': 'BC-OCR-001',
                'contract_name': 'OCR Supplement',
                'contract_amount_origin': 88.5,
                'sign_date': '2026-07-10',
                'start_date': '2026-07-11',
            }
        )
        self.assertEqual(values['补充编号'], 'BC-OCR-001')
        self.assertEqual(values['补充名称'], 'OCR Supplement')
        self.assertEqual(values['补充金额'], '88.5')
        self.assertEqual(values['签订日期'], '2026-07-10')
        self.assertEqual(values['生效日期'], '2026-07-11')

    def test_empty_recognized_values_do_not_overwrite_source_fields(self):
        values = recognized_supplement_field_values(
            {'contract_no': '', 'contract_name': None, 'start_date': ''}
        )
        self.assertEqual(values, {})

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
