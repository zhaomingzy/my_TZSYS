import os
import sys
import tempfile
import unittest
from unittest.mock import patch

from docx import Document
from openpyxl import Workbook


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.views.attachment_preview import (
    ATTACHMENT_CLICK_DELAY_MS,
    AttachmentClickPreviewController,
    AttachmentLinkPreviewController,
    EXCEL_PREVIEW_MAX_COLUMNS,
    EXCEL_PREVIEW_MAX_ROWS,
    extract_docx_preview_text,
    get_attachment_preview_kind,
    mousewheel_scroll_units,
    open_attachment_preview_dialog,
    read_excel_preview,
)
from src.views import attachment_preview


class AttachmentPreviewTest(unittest.TestCase):
    def test_attachment_list_controller_only_binds_double_click(self):
        class FakeTree:
            def __init__(self):
                self.bindings = []

            def winfo_toplevel(self):
                return object()

            def bind(self, sequence, callback, add=None):
                self.bindings.append((sequence, callback, add))

        tree = FakeTree()
        AttachmentClickPreviewController(tree, '#1', lambda _item_id: None)

        self.assertEqual([binding[0] for binding in tree.bindings], ['<Double-1>'])

    def test_preview_delay_allows_windows_double_click_to_cancel_single_preview(self):
        self.assertGreater(ATTACHMENT_CLICK_DELAY_MS, 500)

    def test_open_preview_reuses_existing_window_for_same_file(self):
        class FakeDialog:
            instances = []

            def __init__(self, _parent, file_path):
                self.file_path = file_path
                self.focus_count = 0
                self._exists = True
                FakeDialog.instances.append(self)

            def exists(self):
                return self._exists

            def focus(self):
                self.focus_count += 1

        attachment_preview._OPEN_PREVIEW_DIALOGS.clear()
        with patch('src.views.attachment_preview.os.path.isfile', return_value=True), \
                patch('src.views.attachment_preview.AttachmentPreviewDialog', FakeDialog):
            first = open_attachment_preview_dialog(None, 'C:/contracts/review.pdf')
            second = open_attachment_preview_dialog(None, 'C:/contracts/review.pdf')

        self.assertIs(first, second)
        self.assertEqual(len(FakeDialog.instances), 1)
        self.assertEqual(first.focus_count, 1)
        attachment_preview._OPEN_PREVIEW_DIALOGS.clear()

    def test_link_double_click_closes_existing_preview_before_external_open(self):
        class FakeDialog:
            def __init__(self):
                self.closed = False

            def exists(self):
                return True

            def close(self):
                self.closed = True
                attachment_preview._OPEN_PREVIEW_DIALOGS.clear()

        class FakeWidget:
            def __init__(self):
                self.bindings = {}

            def winfo_toplevel(self):
                return object()

            def bind(self, sequence, callback):
                self.bindings[sequence] = callback

        file_path = 'C:/contracts/review.pdf'
        dialog = FakeDialog()
        attachment_preview._OPEN_PREVIEW_DIALOGS[attachment_preview.normalize_preview_path(file_path)] = dialog
        widget = FakeWidget()
        controller = AttachmentLinkPreviewController(widget, lambda: file_path)

        with patch('src.views.attachment_preview.os.path.isfile', return_value=True), \
                patch('src.views.attachment_preview.open_attachment_with_default_application') as external_open:
            controller.on_double_click()

        self.assertTrue(dialog.closed)
        external_open.assert_called_once_with(file_path)
        self.assertFalse(attachment_preview._OPEN_PREVIEW_DIALOGS)
        attachment_preview._OPEN_PREVIEW_DIALOGS.clear()

    def test_mousewheel_scroll_units_supports_normal_and_high_resolution_deltas(self):
        self.assertEqual(mousewheel_scroll_units(120), -1)
        self.assertEqual(mousewheel_scroll_units(-120), 1)
        self.assertEqual(mousewheel_scroll_units(240), -2)
        self.assertEqual(mousewheel_scroll_units(0), 0)

    def test_preview_kind_covers_supported_and_legacy_file_types(self):
        self.assertEqual(get_attachment_preview_kind('contract.pdf'), 'pdf')
        self.assertEqual(get_attachment_preview_kind('contract.docx'), 'docx')
        self.assertEqual(get_attachment_preview_kind('contract.xlsx'), 'xlsx')
        self.assertEqual(get_attachment_preview_kind('contract.xls'), 'xls')
        self.assertEqual(get_attachment_preview_kind('scan.png'), 'image')
        self.assertEqual(get_attachment_preview_kind('notes.txt'), 'text')
        self.assertEqual(get_attachment_preview_kind('archive.zip'), 'unsupported')

    def test_docx_preview_extracts_paragraphs_and_table_cells(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'contract.docx')
            document = Document()
            document.add_paragraph('合同名称：测试合同')
            table = document.add_table(rows=1, cols=2)
            table.cell(0, 0).text = '甲方'
            table.cell(0, 1).text = '乙方'
            document.save(path)

            content = extract_docx_preview_text(path)

        self.assertIn('合同名称：测试合同', content)
        self.assertIn('甲方 | 乙方', content)

    def test_excel_preview_reads_sheets_and_truncates_large_ranges(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'contract.xlsx')
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = '合同信息'
            sheet.append(['合同编号', '合同名称'])
            sheet.append(['HT-001', '测试合同'])
            workbook.create_sheet('附件清单').append(['附件'])
            workbook.save(path)

            data = read_excel_preview(path)

        self.assertEqual(data['sheet_names'], ['合同信息', '附件清单'])
        self.assertEqual(data['headers'], ('列 1', '列 2'))
        self.assertEqual(data['rows'][1], ('HT-001', '测试合同'))
        self.assertFalse(data['truncated'])

    def test_excel_preview_marks_row_and_column_limits(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'large.xlsx')
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(list(range(EXCEL_PREVIEW_MAX_COLUMNS + 1)))
            for row in range(EXCEL_PREVIEW_MAX_ROWS):
                sheet.append([row])
            workbook.save(path)

            data = read_excel_preview(path)

        self.assertTrue(data['truncated'])


if __name__ == '__main__':
    unittest.main()
