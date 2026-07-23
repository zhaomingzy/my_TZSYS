import os
import sys
import unittest
import tempfile

from openpyxl import load_workbook


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.views.ledger_import import (
    UNMAPPED,
    normalize_amount,
    normalize_date,
    normalize_mapped_row,
    normalize_project_period_label,
    project_names_in_source_label,
    project_period_match_key,
    source_project_period_count,
    source_project_names,
    read_ledger_file,
    write_unimported_contract_report,
)


class LedgerImportTest(unittest.TestCase):
    def test_finds_multiple_system_projects_in_source_order(self):
        self.assertEqual(
            project_names_in_source_label(
                '项目乙 / 一期；项目甲 / 二期',
                ['项目甲', '项目乙', '项目丙'],
            ),
            ['项目乙', '项目甲'],
        )
        self.assertEqual(
            project_names_in_source_label('项目甲 / 一期、二期', ['项目甲', '项目乙']),
            ['项目甲'],
        )

    def test_extracts_source_projects_without_system_project_setup(self):
        self.assertEqual(
            source_project_names('外部项目甲-一期*；外部项目乙-二期；项目丙-三期'),
            ['外部项目甲', '外部项目乙', '项目丙'],
        )
        self.assertEqual(source_project_period_count('项目甲-一期；项目甲-二期'), 2)

    def test_normalizes_external_project_period_marker(self):
        self.assertEqual(normalize_project_period_label('C地块项目 / C地块高层五期、六期*'), 'C地块项目 / C地块高层五期、六期')
        self.assertEqual(normalize_project_period_label('项目A*;项目B*'), '项目A*;项目B')
        self.assertEqual(
            project_period_match_key('C地块项目-C地块高层五期、六期*'),
            project_period_match_key('C地块项目 / C地块高层五期、六期'),
        )

    def test_writes_unimported_contract_reconciliation_workbook(self):
        with tempfile.TemporaryDirectory() as directory:
            source_path = os.path.join(directory, 'contracts.xls')
            path = write_unimported_contract_report(
                source_path, ['合同编号', '合同名称'], [(2, ['HT-1', '补充协议'], '补充合同规则跳过')],
            )
            self.assertTrue(os.path.isfile(path))
            workbook = load_workbook(path, read_only=True, data_only=True)
            rows = list(workbook.active.iter_rows(values_only=True))
            workbook.close()
        self.assertEqual(rows[0][-2:], ('源文件行号', '未导入原因'))
        self.assertEqual(rows[1][-2:], (2, '补充合同规则跳过'))
    def test_reads_html_export_saved_with_xls_suffix(self):
        with tempfile.NamedTemporaryFile(suffix='.xls', mode='w', encoding='utf-8', delete=False) as source:
            source.write('<html><body><table><tr><td>合同编号</td><td>合同名称</td></tr><tr><td>HT-1</td><td>测试合同</td></tr></table></body></html>')
            path = source.name
        try:
            headers, rows = read_ledger_file(path)
        finally:
            os.unlink(path)
        self.assertEqual(headers, ['合同编号', '合同名称'])
        self.assertEqual(rows, [['HT-1', '测试合同']])
    def test_normalizes_common_dates_and_amounts(self):
        self.assertEqual(normalize_date('2022.1.3'), '2022-01-03')
        self.assertEqual(normalize_date('2022年1月3日'), '2022-01-03')
        self.assertEqual(normalize_amount('￥1,234.5'), '1234.50')
        self.assertEqual(normalize_amount('2万元'), '20000.00')

    def test_mapped_row_reports_missing_required_and_bad_format(self):
        fields = [
            {'key': 'contract_no', 'label': '合同编号', 'required': True},
            {'key': 'sign_date', 'label': '签约日期', 'kind': 'date'},
        ]
        values, errors = normalize_mapped_row(
            ['编号', '日期'], ['', 'not-a-date'],
            {'contract_no': '编号', 'sign_date': '日期'}, fields,
        )
        self.assertEqual(values['contract_no'], '')
        self.assertTrue(any('合同编号' in item for item in errors))
        self.assertTrue(any('签约日期' in item for item in errors))

    def test_unmapped_field_is_treated_as_empty(self):
        values, errors = normalize_mapped_row(
            ['编号'], ['HT-1'], {'contract_no': UNMAPPED},
            [{'key': 'contract_no', 'label': '合同编号', 'required': True}],
        )
        self.assertEqual(values['contract_no'], '')
        self.assertEqual(len(errors), 1)


if __name__ == '__main__':
    unittest.main()
