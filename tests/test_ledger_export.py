import os
import sys
import tempfile
import unittest
from unittest.mock import patch

from openpyxl import load_workbook


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.views.ledger_export import (
    ExportColumn,
    LedgerToolController,
    export_ledger_bundle,
    export_rows_to_excel,
    filter_ledger_rows,
    sanitize_path_name,
)


class FakeButton:
    def __init__(self):
        self.text = None

    def configure(self, **kwargs):
        self.text = kwargs.get('text', self.text)


class FakeView:
    def __init__(self):
        self.refresh_count = 0

    def refresh(self):
        self.refresh_count += 1


class LedgerExportTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.temp_dir.name, 'ledger.db'))
        self.db.connect()

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def test_combined_filters_include_date_boundaries_and_multi_values(self):
        rows = [
            {'id': 1, 'project_name': '项目A', 'period_name': '一期', 'biz_date': '2026-01-01', 'type': '甲', 'contract': '合同1'},
            {'id': 2, 'project_name': '项目A', 'period_name': '二期', 'biz_date': '2026-01-31', 'type': '乙', 'contract': '合同2'},
            {'id': 3, 'project_name': '项目B', 'period_name': '一期', 'biz_date': '2026-02-01', 'type': '甲', 'contract': '合同3'},
        ]
        result = filter_ledger_rows(
            rows,
            {'project_name': '项目A', 'date_from': '2026-01-01', 'date_to': '2026-01-31',
             'type': '乙', 'contract': {'合同1', '合同2'}},
            'biz_date', extra_keys=('type',), multi_keys=('contract',),
        )
        self.assertEqual([row['id'] for row in result], [2])

    def test_controller_defaults_unchecked_and_toggles_only_visible_rows(self):
        controller = LedgerToolController.__new__(LedgerToolController)
        controller.view = FakeView()
        controller.id_key = 'id'
        controller.checked_ids = {99}
        controller.date_key = 'biz_date'
        controller.extra_filters = ()
        controller.multi_filters = ()
        controller.filters = {}
        controller.reset_checks = True
        controller.select_all_button = FakeButton()

        rows = [
            {'id': 1, 'project_name': 'A', 'period_name': '一期', 'biz_date': '2026-01-01'},
            {'id': 2, 'project_name': 'A', 'period_name': '一期', 'biz_date': '2026-01-02'},
        ]
        controller.prepare_rows(rows)
        self.assertEqual(controller.checked_ids, set())
        self.assertEqual(controller.select_all_button.text, '全选')

        controller.toggle_all()
        self.assertEqual(controller.checked_ids, {1, 2})
        self.assertEqual(controller.select_all_button.text, '取消全选')
        controller.filtered_rows = [rows[0]]
        controller.toggle_all()
        self.assertEqual(controller.checked_ids, {2})
        self.assertEqual(controller.select_all_button.text, '全选')

    def test_excel_and_attachment_bundle_are_formatted_and_partitioned(self):
        source = os.path.join(self.temp_dir.name, 'source.txt')
        with open(source, 'w', encoding='utf-8') as stream:
            stream.write('attachment')
        self.db.execute_write(
            '''INSERT INTO attachment
               (file_path, file_name, file_type, file_size, related_table, related_id)
               VALUES (?, ?, ?, ?, ?, ?)''',
            (source, '附件.txt', '.txt', 10, 'test_ledger', 1),
        )
        rows = [
            {'id': 1, 'name': '条目:一', 'amount': 1234.5, 'biz_date': '2026-01-02'},
            {'id': 2, 'name': '未勾选', 'amount': 8, 'biz_date': '2026-01-03'},
        ]
        with patch('src.views.ledger_export.filedialog.askdirectory', return_value=self.temp_dir.name):
            result = export_ledger_bundle(
                None, '测试台账', rows, 'id', {1},
                (ExportColumn('name', '名称'), ExportColumn('amount', '金额', 'number'),
                 ExportColumn('biz_date', '日期', 'date')),
                lambda row: row['name'], 'test_ledger', True, self.db,
            )
        files = os.listdir(result['root'])
        excel = next(name for name in files if name.endswith('.xlsx'))
        workbook = load_workbook(os.path.join(result['root'], excel))
        sheet = workbook.active
        self.assertEqual(sheet.freeze_panes, 'A3')
        self.assertEqual(sheet['A3'].value, '条目:一')
        self.assertEqual(sheet['B3'].value, 1234.5)
        self.assertEqual(sheet['B3'].number_format, '¥#,##0.00')
        self.assertEqual(sheet['C3'].number_format, 'yyyy-mm-dd')
        self.assertEqual(result['row_count'], 1)
        self.assertEqual(result['attachment_count'], 1)
        attachment_dirs = [name for name in files if os.path.isdir(os.path.join(result['root'], name))]
        self.assertEqual(len(attachment_dirs), 1)
        self.assertNotIn(':', attachment_dirs[0])
        self.assertTrue(os.path.isfile(os.path.join(result['root'], attachment_dirs[0], '附件.txt')))
        self.assertEqual(sanitize_path_name('a:b/c'), 'a_b_c')

    def test_shared_excel_export_keeps_field_order_and_handles_empty_rows(self):
        excel_path = os.path.join(self.temp_dir.name, '合同汇总导出表.xlsx')
        count = export_rows_to_excel(
            excel_path,
            '合同汇总',
            [{'contract_no': 'HT-001', 'sign_date': '2026-07-16', 'amount': 1234.5}],
            (
                ExportColumn('contract_no', '合同编号'),
                ExportColumn('sign_date', '签约日期', 'date'),
                ExportColumn('amount', '动态金额', 'number'),
            ),
        )
        workbook = load_workbook(excel_path)
        sheet = workbook.active
        self.assertEqual(count, 1)
        self.assertEqual(sheet['A1'].value, '合同汇总导出表')
        self.assertEqual([sheet.cell(2, index).value for index in range(1, 4)], ['合同编号', '签约日期', '动态金额'])
        self.assertEqual(sheet['A3'].value, 'HT-001')
        self.assertEqual(sheet['B3'].number_format, 'yyyy-mm-dd')
        self.assertEqual(sheet['C3'].number_format, '¥#,##0.00')
        self.assertEqual(sheet.freeze_panes, 'A3')
        self.assertEqual(sheet.auto_filter.ref, 'A2:C3')

        empty_path = os.path.join(self.temp_dir.name, '空合同汇总.xlsx')
        empty_count = export_rows_to_excel(
            empty_path,
            '合同汇总',
            [],
            (ExportColumn('contract_no', '合同编号'),),
        )
        empty_sheet = load_workbook(empty_path).active
        self.assertEqual(empty_count, 0)
        self.assertEqual(empty_sheet['A1'].value, '合同汇总导出表')
        self.assertEqual(empty_sheet['A2'].value, '合同编号')
        self.assertIsNone(empty_sheet['A3'].value)

    def test_excel_dimensions_fit_content_with_width_cap_and_wrapped_row_height(self):
        excel_path = os.path.join(self.temp_dir.name, 'dimension_test.xlsx')
        long_remark = '项目说明' * 40
        export_rows_to_excel(
            excel_path,
            '项目分期',
            [{'code': 'P-001', 'remark': long_remark}],
            (ExportColumn('code', '分期编码'), ExportColumn('remark', '备注')),
        )
        sheet = load_workbook(excel_path).active
        self.assertLessEqual(sheet.column_dimensions['A'].width, 75)
        self.assertLessEqual(sheet.column_dimensions['B'].width, 75)
        self.assertEqual(sheet.column_dimensions['B'].width, 75)
        self.assertGreater(sheet.row_dimensions[3].height, 22)

    def test_excel_amount_columns_fit_formatted_currency_values(self):
        excel_path = os.path.join(self.temp_dir.name, 'amount_width_test.xlsx')
        export_rows_to_excel(
            excel_path,
            '金额测试',
            [{'amount': -987654321012345.67}],
            (ExportColumn('amount', '动态合同金额', 'number'),),
        )

        sheet = load_workbook(excel_path).active
        self.assertEqual(sheet['A3'].number_format, '¥#,##0.00')
        self.assertEqual(sheet['A3'].alignment.horizontal, 'right')
        self.assertFalse(sheet['A3'].alignment.wrap_text)
        self.assertGreaterEqual(sheet.column_dimensions['A'].width, 27)


if __name__ == '__main__':
    unittest.main(verbosity=2)
