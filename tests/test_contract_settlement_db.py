import os
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.contract_selector import filter_contract_options
from src.views.contract_settlement_view import (
    calculate_contract_settlement_total,
    delete_settlement,
    get_settlement_detail,
    get_settlement_rows,
    get_contract_options,
    parse_contract_id,
    parse_settlement_amount,
    save_settlement,
    SETTLEMENT_RECOGNITION_FIELD_LABELS,
    SETTLEMENT_TYPES,
    sort_settlement_rows,
)
from src.views.contract_master_view import summarize_recognition
from src.models.contract_settlement_recognizer import (
    has_settlement_core_fields,
    recognize_settlement_text,
    review_settlement_recognition,
)


class ContractSettlementDbTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')
        self.db = DatabaseManager(self.db_path)
        self.db.connect()
        self.period_id = self.insert_project_period('Project Alpha', 'Phase 1', 'ALPHA-P1')
        self.other_period_id = self.insert_project_period('Project Beta', 'Phase 2', 'BETA-P2')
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

    def insert_contract(self, contract_no='HT-SET-001', project_period_id=None):
        return self.db.execute_write(
            '''
            INSERT INTO contract_master
                (contract_no, contract_name, project_period_id, contract_amount_origin)
            VALUES (?, ?, ?, ?)
            ''',
            (contract_no, 'Settlement Contract', project_period_id or self.period_id, 1000),
        )

    def get_settlement(self, settlement_id):
        rows = self.db.execute_query(
            'SELECT * FROM contract_settlement WHERE settlement_id = ?',
            (settlement_id,),
        )
        return rows[0] if rows else None

    def test_contract_options_support_shared_live_search_fields(self):
        options = get_contract_options(self.db)
        for keyword in ('HT-SET-001', 'Settlement Contract', 'Project Alpha', 'ALPHA-P1'):
            self.assertEqual(
                [option['id'] for option in filter_contract_options(options, keyword)],
                [self.contract_id],
            )

    def test_settlement_insert_update_delete(self):
        self.db.execute_write(
            'UPDATE contract_master SET cost_category = ? WHERE contract_id = ?',
            ('营销费用', self.contract_id),
        )
        settlement_id = save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-001',
                'settlement_name': 'First Settlement',
                'settlement_amount': 800,
                'settlement_date': '2026-07-09',
                'settlement_status': 1,
                'settlement_basis': 'Contract clause',
                'file_id': '1',
                'remark': 'Initial record',
            },
        )

        inserted = self.get_settlement(settlement_id)
        self.assertIsNotNone(inserted)
        self.assertEqual(inserted['contract_id'], self.contract_id)
        self.assertEqual(inserted['project_period_id'], self.period_id)
        self.assertEqual(float(inserted['settlement_amount']), 800)
        self.assertEqual(inserted['settlement_status'], 1)
        master = self.db.execute_query(
            'SELECT settlement_status FROM contract_master WHERE contract_id = ?',
            (self.contract_id,),
        )[0]
        self.assertEqual(master['settlement_status'], 2)

        save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-001-UPDATED',
                'settlement_name': 'Updated Settlement',
                'settlement_amount': 900.5,
                'settlement_date': '2026-07-10',
                'settlement_status': 2,
                'settlement_basis': 'Final statement',
                'file_id': '2',
                'remark': 'Updated record',
            },
            settlement_id=settlement_id,
        )

        updated = self.get_settlement(settlement_id)
        self.assertEqual(updated['settlement_no'], 'JS-001-UPDATED')
        self.assertEqual(updated['settlement_status'], 2)
        self.assertEqual(float(updated['settlement_amount']), 900.5)
        self.assertEqual(calculate_contract_settlement_total(self.db, self.contract_id), 900.5)

        rows = get_settlement_rows(self.db)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['contract_no'], 'HT-SET-001')
        self.assertEqual(rows[0]['project_name'], 'Project Alpha')
        self.assertEqual(rows[0]['cost_category'], '营销费用')
        self.assertEqual(rows[0]['settlement_status_label'], '已结算')

        delete_settlement(self.db, settlement_id)
        self.assertIsNone(self.get_settlement(settlement_id))
        master = self.db.execute_query(
            'SELECT settlement_status FROM contract_master WHERE contract_id = ?',
            (self.contract_id,),
        )[0]
        self.assertEqual(master['settlement_status'], 0)

    def test_stage_settlements_repeat_but_final_settlement_is_unique(self):
        base = {
            'contract_id': self.contract_id,
            'settlement_name': 'Settlement',
            'settlement_amount': 100,
            'settlement_date': '2026-07-09',
        }
        first_stage = save_settlement(self.db, {
            **base, 'settlement_no': 'JS-STAGE-1',
            'settlement_type': SETTLEMENT_TYPES['阶段结算'],
        })
        save_settlement(self.db, {
            **base, 'settlement_no': 'JS-STAGE-2',
            'settlement_type': SETTLEMENT_TYPES['阶段结算'],
        })
        final_id = save_settlement(self.db, {
            **base, 'settlement_no': 'JS-FINAL-1',
            'settlement_type': SETTLEMENT_TYPES['最终结算'],
        })
        self.assertEqual(self.get_settlement(final_id)['settlement_type'], SETTLEMENT_TYPES['最终结算'])

        with self.assertRaisesRegex(ValueError, '已存在最终结算'):
            save_settlement(self.db, {
                **base, 'settlement_no': 'JS-FINAL-2',
                'settlement_type': SETTLEMENT_TYPES['最终结算'],
            })

        save_settlement(self.db, {
            **base, 'settlement_no': 'JS-FINAL-1-UPDATED',
            'settlement_type': SETTLEMENT_TYPES['最终结算'],
        }, settlement_id=final_id)
        self.assertEqual(self.get_settlement(first_stage)['settlement_type'], SETTLEMENT_TYPES['阶段结算'])

    def test_database_unique_index_blocks_duplicate_final_settlement(self):
        self.db.execute_write(
            '''INSERT INTO contract_settlement
               (contract_id, project_period_id, settlement_type)
               VALUES (?, ?, ?)''',
            (self.contract_id, self.period_id, SETTLEMENT_TYPES['最终结算']),
        )
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                '''INSERT INTO contract_settlement
                   (contract_id, project_period_id, settlement_type)
                   VALUES (?, ?, ?)''',
                (self.contract_id, self.period_id, SETTLEMENT_TYPES['最终结算']),
            )

    def test_no_settlement_contract_keeps_no_settlement_status_when_synced(self):
        self.db.execute_write(
            'UPDATE contract_master SET settlement_required = 0 WHERE contract_id = ?',
            (self.contract_id,),
        )

        save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-NOT-REQUIRED',
                'settlement_amount': 100,
                'settlement_date': '2026-07-12',
            },
        )

        master = self.db.execute_query(
            'SELECT settlement_status FROM contract_master WHERE contract_id = ?',
            (self.contract_id,),
        )[0]
        self.assertEqual(master['settlement_status'], 3)

    def test_settlement_detail_supports_read_only_selection_fill(self):
        settlement_id = save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-DETAIL',
                'settlement_name': 'Detail Settlement',
                'settlement_amount': 456.78,
                'settlement_date': '2026-07-11',
                'settlement_status': 2,
                'settlement_basis': 'Final audit statement',
                'file_id': '123',
                'remark': 'Readonly detail source',
            },
        )

        detail = get_settlement_detail(self.db, settlement_id)

        self.assertEqual(detail['settlement_id'], settlement_id)
        self.assertEqual(detail['settlement_no'], 'JS-DETAIL')
        self.assertEqual(detail['contract_no'], 'HT-SET-001')
        self.assertEqual(detail['project_name'], 'Project Alpha')
        self.assertEqual(detail['settlement_status_label'], '已结算')
        self.assertEqual(float(detail['contract_settlement_total']), 456.78)
        self.assertEqual(detail['settlement_basis'], 'Final audit statement')

    def test_update_can_preserve_existing_attachment_id(self):
        settlement_id = save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-FILE',
                'settlement_name': 'File Settlement',
                'settlement_amount': 10,
                'file_id': 'old-attachment',
            },
        )

        save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-FILE',
                'settlement_name': 'File Settlement Updated',
                'settlement_amount': 20,
                'file_id': self.get_settlement(settlement_id)['file_id'],
            },
            settlement_id=settlement_id,
        )

        self.assertEqual(self.get_settlement(settlement_id)['file_id'], 'old-attachment')

    def test_save_settlement_uses_current_contract_project_period(self):
        other_contract_id = self.insert_contract(
            contract_no='HT-SET-002',
            project_period_id=self.other_period_id,
        )

        settlement_id = save_settlement(
            self.db,
            {
                'contract_id': other_contract_id,
                'settlement_no': 'JS-002',
                'settlement_name': 'Second Settlement',
                'settlement_amount': 100,
            },
        )

        row = self.get_settlement(settlement_id)
        self.assertEqual(row['project_period_id'], self.other_period_id)

    def test_settlement_foreign_keys_and_delete_protection(self):
        with self.assertRaises(sqlite3.IntegrityError):
            save_settlement(
                self.db,
                {
                    'contract_id': 999999,
                    'settlement_no': 'JS-BAD',
                    'settlement_name': 'Bad FK',
                    'settlement_amount': 10,
                },
            )

        settlement_id = save_settlement(
            self.db,
            {
                'contract_id': self.contract_id,
                'settlement_no': 'JS-FK',
                'settlement_name': 'FK Guard',
                'settlement_amount': 10,
            },
        )

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                'DELETE FROM contract_master WHERE contract_id = ?',
                (self.contract_id,),
            )

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write(
                'DELETE FROM project_period WHERE project_period_id = ?',
                (self.period_id,),
            )

        delete_settlement(self.db, settlement_id)
        self.db.execute_write(
            'DELETE FROM contract_master WHERE contract_id = ?',
            (self.contract_id,),
        )


class ContractSettlementViewLogicTest(unittest.TestCase):
    def test_settlement_text_recognition_extracts_source_fields(self):
        result = recognize_settlement_text(
            '结算编号：JS-2026-01\n结算名称：一标段竣工结算\n'
            '结算金额：1,234.50元\n结算日期：2026年7月9日\n'
            '结算依据：合同及竣工结算审核报告\n备注：已完成审核'
        )
        self.assertEqual(result['settlement_no'], 'JS-2026-01')
        self.assertEqual(result['settlement_name'], '一标段竣工结算')
        self.assertEqual(result['settlement_amount'], '1234.5')
        self.assertEqual(result['settlement_date'], '2026-07-09')
        self.assertEqual(result['settlement_basis'], '合同及竣工结算审核报告')
        self.assertEqual(result['remark'], '已完成审核')

    def test_settlement_core_fields_allow_pdf_extraction_to_stop_early(self):
        self.assertTrue(has_settlement_core_fields('结算编号：JS-1\n结算金额：100元'))
        self.assertFalse(has_settlement_core_fields('结算编号：JS-1\n结算名称：竣工结算'))

    def test_settlement_ai_review_reports_disabled_state(self):
        with patch(
            'src.models.contract_settlement_recognizer.load_ai_review_settings',
            return_value={'enabled': False, 'api_key': ''},
        ):
            result = review_settlement_recognition('结算编号：JS-1', {'settlement_no': 'JS-1'})
        self.assertEqual(result['_ai_review_status'], 'AI复核未启用')

    def test_settlement_ai_review_skips_complete_local_result(self):
        settings = {'enabled': True, 'api_key': 'configured', 'provider': 'bailian'}
        recognized = {
            'settlement_no': 'JS-1', 'settlement_name': '竣工结算',
            'settlement_amount': '100', 'settlement_date': '2026-07-09',
            'settlement_basis': '合同及审核报告', 'remark': '已复核',
        }
        with patch(
            'src.models.contract_settlement_recognizer.load_ai_review_settings',
            return_value=settings,
        ), patch('src.models.contract_settlement_recognizer.request_chat_completion') as request:
            result = review_settlement_recognition('完整结算资料', recognized)
        request.assert_not_called()
        self.assertEqual(result['_ai_review_status'], '本地识别已满足，无需 AI 复核')

    def test_settlement_recognition_report_uses_settlement_fields(self):
        recognized, missing = summarize_recognition(
            {
                'settlement_no': 'JS-1',
                'settlement_name': '竣工结算',
                'settlement_amount': '100',
                '_ai_review_status': 'AI复核未启用',
                '_applied_fields': '结算编号、结算名称、结算金额',
            },
            SETTLEMENT_RECOGNITION_FIELD_LABELS,
        )
        self.assertEqual(
            recognized,
            [('结算编号', 'JS-1'), ('结算名称', '竣工结算'), ('结算金额', '100')],
        )
        self.assertEqual(missing, ['结算日期', '结算依据', '备注'])

    def test_settlement_recognition_report_has_no_contract_fields(self):
        _recognized, missing = summarize_recognition(
            {'contract_no': 'HT-001', 'contract_name': '不应显示的合同字段'},
            SETTLEMENT_RECOGNITION_FIELD_LABELS,
        )
        self.assertNotIn('合同编号', missing)
        self.assertNotIn('合同名称', missing)
        self.assertEqual(
            missing,
            ['结算编号', '结算名称', '结算金额', '结算日期', '结算依据', '备注'],
        )
    def test_contract_id_parser(self):
        self.assertEqual(parse_contract_id('HT-001 - Contract | Project (ID:8)'), 8)
        self.assertIsNone(parse_contract_id(''))
        self.assertIsNone(parse_contract_id('HT-001 - Contract'))

    def test_amount_parser_accepts_blank_and_positive_amounts(self):
        self.assertEqual(parse_settlement_amount(''), 0)
        self.assertEqual(parse_settlement_amount(' 88.60 '), 88.6)

    def test_amount_parser_rejects_invalid_and_negative_amounts(self):
        with self.assertRaises(ValueError):
            parse_settlement_amount('abc')
        with self.assertRaises(ValueError):
            parse_settlement_amount('-1')

    def test_settlement_list_sort_uses_numeric_date_or_text_order(self):
        rows = [
            {
                'settlement_id': 3,
                'settlement_name': 'Beta',
                'settlement_amount': 20,
                'settlement_date': '2026-07-10',
            },
            {
                'settlement_id': 1,
                'settlement_name': 'Alpha',
                'settlement_amount': 100,
                'settlement_date': '2026-07-09',
            },
            {
                'settlement_id': 2,
                'settlement_name': 'Gamma',
                'settlement_amount': 5,
                'settlement_date': '2026-07-11',
            },
        ]

        self.assertEqual(
            [row['settlement_amount'] for row in sort_settlement_rows(rows, 'settlement_amount')],
            [5, 20, 100],
        )
        self.assertEqual(
            [row['settlement_date'] for row in sort_settlement_rows(rows, 'settlement_date', descending=True)],
            ['2026-07-11', '2026-07-10', '2026-07-09'],
        )
        self.assertEqual(
            [row['settlement_name'] for row in sort_settlement_rows(rows, 'settlement_name')],
            ['Alpha', 'Beta', 'Gamma'],
        )


if __name__ == '__main__':
    unittest.main(verbosity=2)
