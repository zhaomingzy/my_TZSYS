import csv
import os
import sys
import tempfile
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.utils.export_utils import export_selected_fields_to_csv


class ExportUtilsTest(unittest.TestCase):
    def test_selected_fields_export_preserves_header_order_and_chinese_text(self):
        fields = [
            {'key': 'contract_no', 'label': '合同编号'},
            {'key': 'contract_name', 'label': '合同名称'},
        ]
        rows = [
            {'contract_no': 'HT-001', 'contract_name': '一标段合同'},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, 'export.csv')

            count = export_selected_fields_to_csv(path, rows, fields)

            self.assertEqual(count, 1)
            with open(path, 'rb') as file:
                self.assertEqual(file.read(3), b'\xef\xbb\xbf')
            with open(path, newline='', encoding='utf-8-sig') as file:
                reader = csv.reader(file)
                self.assertEqual(next(reader), ['合同编号', '合同名称'])
                self.assertEqual(next(reader), ['HT-001', '一标段合同'])

    def test_selected_fields_export_writes_headers_for_empty_rows(self):
        fields = [
            {'key': 'contract_no', 'label': '合同编号'},
            {'key': 'paid_amount', 'label': '已付金额'},
        ]
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, 'empty.csv')

            count = export_selected_fields_to_csv(path, [], fields)

            self.assertEqual(count, 0)
            with open(path, newline='', encoding='utf-8-sig') as file:
                reader = csv.reader(file)
                self.assertEqual(next(reader), ['合同编号', '已付金额'])
                with self.assertRaises(StopIteration):
                    next(reader)


if __name__ == '__main__':
    unittest.main(verbosity=2)
