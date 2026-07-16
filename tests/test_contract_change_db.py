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
from src.views.contract_change_view import (
    CHANGE_TYPE_FIELD_LABELS,
    CHANGE_TYPES,
    EFFECTIVE_STATUS,
    NEUTRAL_CHANGE_FIELD_LABELS,
    calculate_contract_change_total,
    change_list_values,
    delete_contract_change,
    get_contract_change_detail,
    get_contract_change_rows,
    get_contract_options,
    normalize_change_values,
    parse_change_amount,
    save_contract_change,
    sort_change_rows,
    sync_change_primary_attachment,
    validate_required_change_amount,
    validate_required_change_date,
    validate_required_text,
)


class ContractChangeDbTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')
        self.db = DatabaseManager(self.db_path)
        self.db.connect()
        self.period_id = self.insert_project_period()
        self.other_period_id = self.insert_project_period('Project Beta', 'Phase 2', 'BETA-P2')
        self.contract_id = self.insert_contract()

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

    def insert_contract(self, contract_no='HT-CHANGE-001', period_id=None):
        return self.db.execute_write(
            '''
            INSERT INTO contract_master
                (contract_no, contract_name, project_period_id, contract_amount_origin)
            VALUES (?, ?, ?, ?)
            ''',
            (contract_no, 'Change Contract', period_id or self.period_id, 1000),
        )

    def change_values(self, **overrides):
        values = {
            'contract_id': self.contract_id,
            'change_no': 'BG-001',
            'change_name': 'Design Change',
            'change_type': CHANGE_TYPES['设计变更'],
            'change_content': 'Scope adjusted',
            'change_amount': 88.5,
            'sign_date': '2026-07-09',
            'approval_status': EFFECTIVE_STATUS['暂估待生效'],
            'file_id': None,
            'remark': 'initial',
        }
        values.update(overrides)
        return values

    def get_change(self, change_id):
        rows = self.db.execute_query(
            'SELECT * FROM contract_change WHERE change_id = ?',
            (change_id,),
        )
        return rows[0] if rows else None

    def test_contract_options_support_shared_live_search_fields(self):
        options = get_contract_options(self.db)
        for keyword in ('HT-CHANGE-001', 'Change Contract', 'Project Alpha', 'ALPHA-P1'):
            self.assertEqual(
                [option['id'] for option in filter_contract_options(options, keyword)],
                [self.contract_id],
            )

    def test_contract_change_insert_update_delete(self):
        change_id = save_contract_change(self.db, self.change_values())

        inserted = self.get_change(change_id)
        self.assertIsNotNone(inserted)
        self.assertEqual(inserted['contract_id'], self.contract_id)
        self.assertEqual(inserted['project_period_id'], self.period_id)
        self.assertEqual(float(inserted['change_amount']), 88.5)
        self.assertEqual(inserted['change_type'], CHANGE_TYPES['设计变更'])

        save_contract_change(
            self.db,
            self.change_values(
                change_name='Design Change Updated',
                change_type=CHANGE_TYPES['工程签证'],
                change_amount=-12.25,
                approval_status=EFFECTIVE_STATUS['已生效'],
                remark='updated',
            ),
            change_id,
        )

        updated = self.get_change(change_id)
        self.assertEqual(updated['change_name'], 'Design Change Updated')
        self.assertEqual(updated['change_type'], CHANGE_TYPES['工程签证'])
        self.assertEqual(float(updated['change_amount']), -12.25)
        self.assertEqual(updated['approval_status'], EFFECTIVE_STATUS['已生效'])
        self.assertEqual(updated['remark'], 'updated')

        rows = get_contract_change_rows(self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['contract_no'], 'HT-CHANGE-001')
        self.assertEqual(change_list_values(rows[0])['cost_category'], '建安成本')

        delete_contract_change(self.db, change_id)
        self.assertIsNone(self.get_change(change_id))

    def test_save_takes_project_period_from_selected_contract(self):
        other_contract_id = self.insert_contract('HT-CHANGE-002', self.other_period_id)

        change_id = save_contract_change(
            self.db,
            self.change_values(contract_id=other_contract_id, change_no='BG-002'),
        )

        inserted = self.get_change(change_id)
        self.assertEqual(inserted['contract_id'], other_contract_id)
        self.assertEqual(inserted['project_period_id'], self.other_period_id)

    def test_detail_read_supports_selected_row_backfill(self):
        change_id = save_contract_change(
            self.db,
            self.change_values(
                change_no='BG-DETAIL',
                change_name='Detail Change',
                change_content='Detailed content',
                file_id='123',
                remark='Detail remark',
            ),
        )

        detail = get_contract_change_detail(self.db, change_id)

        self.assertEqual(detail['change_id'], change_id)
        self.assertEqual(detail['change_no'], 'BG-DETAIL')
        self.assertEqual(detail['contract_no'], 'HT-CHANGE-001')
        self.assertEqual(detail['project_name'], 'Project Alpha')
        self.assertEqual(detail['period_name'], 'Phase 1')
        self.assertEqual(detail['project_period_code'], 'ALPHA-P1')
        self.assertEqual(detail['change_content'], 'Detailed content')
        self.assertEqual(detail['change_type'], CHANGE_TYPES['设计变更'])
        self.assertEqual(detail['remark'], 'Detail remark')
        self.assertEqual(detail['file_id'], '123')

    def test_change_type_is_required_and_effective_status_is_saved(self):
        values = self.change_values()
        values.pop('change_type')
        values['approval_status'] = EFFECTIVE_STATUS['已生效']

        with self.assertRaises(ValueError):
            save_contract_change(self.db, values)

        change_id = save_contract_change(self.db, self.change_values(approval_status=EFFECTIVE_STATUS['已生效']))
        row = self.get_change(change_id)

        self.assertEqual(row['change_type'], CHANGE_TYPES['设计变更'])
        self.assertEqual(row['approval_status'], EFFECTIVE_STATUS['已生效'])

        with self.assertRaises(ValueError):
            normalize_change_values(self.db, self.change_values(approval_status=1))

    def test_change_type_field_labels_match_selected_type(self):
        self.assertEqual(CHANGE_TYPE_FIELD_LABELS['设计变更'], {
            'change_no': '变更编号',
            'change_name': '变更名称',
            'sign_date': '变更日期',
            'change_content': '变更内容',
        })
        self.assertEqual(CHANGE_TYPE_FIELD_LABELS['工程签证'], {
            'change_no': '签证编号',
            'change_name': '签证名称',
            'sign_date': '签证日期',
            'change_content': '签证内容',
        })
        self.assertEqual(NEUTRAL_CHANGE_FIELD_LABELS['change_no'], '编号')

    def test_legacy_change_table_is_migrated_with_design_change_default(self):
        legacy_path = os.path.join(self.temp_dir.name, 'legacy_change.db')
        connection = sqlite3.connect(legacy_path)
        connection.execute(
            '''CREATE TABLE contract_change (
                change_id INTEGER PRIMARY KEY AUTOINCREMENT,
                contract_id INTEGER NOT NULL,
                project_period_id INTEGER NOT NULL,
                change_no TEXT,
                approval_status INTEGER
            )'''
        )
        connection.execute(
            'INSERT INTO contract_change (contract_id, project_period_id, change_no, approval_status) VALUES (?, ?, ?, ?)',
            (1, 1, 'BG-LEGACY', 3),
        )
        connection.commit()
        connection.close()

        legacy_db = DatabaseManager(legacy_path)
        legacy_db.connect()
        row = legacy_db.execute_query(
            'SELECT change_type, approval_status FROM contract_change WHERE change_no = ?',
            ('BG-LEGACY',),
        )[0]
        legacy_db.close()

        self.assertEqual(row['change_type'], CHANGE_TYPES['设计变更'])
        self.assertEqual(row['approval_status'], EFFECTIVE_STATUS['暂估待生效'])

    def test_primary_attachment_sync_uses_newest_remaining_attachment(self):
        change_id = save_contract_change(self.db, self.change_values())
        first_id = self.db.execute_write(
            '''INSERT INTO attachment
               (file_path, file_name, file_type, file_size, related_table, related_id)
               VALUES (?, ?, ?, ?, ?, ?)''',
            ('C:/attachments/first.pdf', 'first.pdf', 'PDF', 10, 'contract_change', change_id),
        )
        second_id = self.db.execute_write(
            '''INSERT INTO attachment
               (file_path, file_name, file_type, file_size, related_table, related_id)
               VALUES (?, ?, ?, ?, ?, ?)''',
            ('C:/attachments/second.pdf', 'second.pdf', 'PDF', 20, 'contract_change', change_id),
        )

        sync_change_primary_attachment(self.db, change_id)
        self.assertEqual(self.get_change(change_id)['file_id'], str(second_id))

        self.db.execute_write('DELETE FROM attachment WHERE attachment_id = ?', (second_id,))
        sync_change_primary_attachment(self.db, change_id)
        self.assertEqual(self.get_change(change_id)['file_id'], str(first_id))

    def test_positive_and_negative_change_amounts_are_saved(self):
        plus_id = save_contract_change(
            self.db,
            self.change_values(change_no='BG-PLUS', change_amount=parse_change_amount('120.75')),
        )
        minus_id = save_contract_change(
            self.db,
            self.change_values(change_no='BG-MINUS', change_amount=parse_change_amount('-45.25')),
        )

        plus = self.get_change(plus_id)
        minus = self.get_change(minus_id)
        self.assertEqual(float(plus['change_amount']), 120.75)
        self.assertEqual(float(minus['change_amount']), -45.25)

        self.db.execute_write(
            'UPDATE contract_change SET approval_status = ? WHERE change_id IN (?, ?)',
            (EFFECTIVE_STATUS['已生效'], plus_id, minus_id),
        )
        self.assertEqual(calculate_contract_change_total(self.db, self.contract_id), 75.5)

    def test_change_amount_parser_rejects_non_numeric_text(self):
        self.assertEqual(parse_change_amount(''), 0)
        with self.assertRaises(ValueError):
            parse_change_amount('abc')

    def test_required_change_fields_reject_blank_values_and_allow_zero_amount(self):
        self.assertEqual(validate_required_text(' content ', '变更内容'), 'content')
        self.assertEqual(validate_required_change_date('2026-07-14'), '2026-07-14')
        self.assertEqual(validate_required_change_amount('0'), 0)
        self.assertEqual(validate_required_change_amount('-10.5'), -10.5)

        for key in ('change_no', 'change_name', 'change_content', 'sign_date', 'change_amount'):
            with self.assertRaises(ValueError):
                normalize_change_values(self.db, self.change_values(**{key: ''}))
        with self.assertRaises(ValueError):
            validate_required_change_date('2026-02-30')

    def test_attachment_and_remark_remain_optional(self):
        change_id = save_contract_change(
            self.db,
            self.change_values(file_id=None, remark=''),
        )
        row = self.get_change(change_id)
        self.assertIsNone(row['file_id'])
        self.assertEqual(row['remark'], '')

    def test_invalid_contract_id_is_guarded_and_foreign_key_constrained(self):
        with self.assertRaises(ValueError):
            normalize_change_values(self.db, self.change_values(contract_id=999999))

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                '''
                INSERT INTO contract_change
                    (contract_id, project_period_id, change_no, change_amount)
                VALUES (?, ?, ?, ?)
                ''',
                (999999, self.period_id, 'BG-BAD-FK', 10),
            )

    def test_sort_change_rows_uses_numeric_and_date_order(self):
        rows = [
            {'change_id': 2, 'change_amount': '9', 'sign_date': '2026-07-10', 'change_no': 'B'},
            {'change_id': 1, 'change_amount': '100', 'sign_date': '2026-07-08', 'change_no': 'A'},
        ]

        numeric_sorted = sort_change_rows(rows, 'change_amount')
        date_sorted = sort_change_rows(rows, 'sign_date')
        text_sorted = sort_change_rows(rows, 'change_no', descending=True)

        self.assertEqual([row['change_amount'] for row in numeric_sorted], ['9', '100'])
        self.assertEqual([row['sign_date'] for row in date_sorted], ['2026-07-08', '2026-07-10'])
        self.assertEqual([row['change_no'] for row in text_sorted], ['B', 'A'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
