import os
import sqlite3
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
import src.views.project_period_view as project_period_view


class ProjectPeriodViewTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.temp_dir.name, 'ledger_test.db'))
        self.db.connect()
        self.original_db = project_period_view.db
        project_period_view.db = self.db
        self.root = tk.Tk()
        self.root.withdraw()
        self.view = project_period_view.ProjectPeriodView(self.root)

    def tearDown(self):
        self.root.destroy()
        project_period_view.db = self.original_db
        self.db.close()
        self.temp_dir.cleanup()

    def create_dialog(self, project_period_id=None):
        saved_ids = []
        dialog = project_period_view.ProjectPeriodEntryDialog(
            self.root, saved_ids.append, project_period_id
        )
        return dialog, saved_ids

    def fill_dialog(self, dialog, project_name, period_name, code, status='在建', remark=''):
        dialog.set_field_value('项目名称', project_name)
        dialog.set_field_value('分期名称', period_name)
        dialog.set_field_value('项目分期编码', code)
        dialog.status_combo.set(status)
        dialog.set_field_value('备注', remark)

    def get_period(self, period_id):
        return self.db.get_project_period(period_id)

    def select_tree_row(self, period_id):
        for item_id in self.view.tree.get_children():
            if self.view.tree.item(item_id)['values'][0] == period_id:
                self.view.tree.selection_set(item_id)
                self.view.on_select()
                return
        self.fail(f'Project period {period_id} was not found in the tree')

    def test_add_project_period_from_dialog(self):
        dialog, saved_ids = self.create_dialog()
        self.fill_dialog(dialog, '济南项目', '住宅一期', 'JN-P1', '在建', '首批示例')
        with patch.object(project_period_view.messagebox, 'showinfo'):
            dialog.on_save()
        self.assertEqual(len(saved_ids), 1)
        saved = self.get_period(saved_ids[0])
        self.assertEqual(saved['project_name'], '济南项目')
        self.assertEqual(saved['period_name'], '住宅一期')
        self.assertEqual(saved['project_period_status'], 1)

    def test_selected_record_is_readonly_and_edit_dialog_backfills_status(self):
        period_id = self.db.execute_write(
            'INSERT INTO project_period (project_name, period_name, project_period_code, project_period_status, remark) VALUES (?, ?, ?, ?, ?)',
            ('涿州项目', '住宅一期', 'ZZ-P1', 2, '原备注'),
        )
        self.view.refresh()
        self.select_tree_row(period_id)
        self.assertEqual(self.view.detail_vars['项目名称'].get(), '涿州项目')
        self.assertEqual(self.view.detail_vars['项目状态'].get(), '完工')
        dialog, _ = self.create_dialog(period_id)
        self.assertEqual(dialog.get_field_value('项目名称'), '涿州项目')
        self.assertEqual(dialog.status_combo.get(), '完工')
        self.fill_dialog(dialog, '涿州项目-更新', '住宅一期', 'ZZ-P1', '终止', '更新备注')
        with patch.object(project_period_view.messagebox, 'showinfo'):
            dialog.on_save()
        updated = self.get_period(period_id)
        self.assertEqual(updated['project_name'], '涿州项目-更新')
        self.assertEqual(updated['project_period_status'], 3)

    def test_duplicate_code_prompt_can_cancel_or_continue(self):
        self.db.execute_write(
            'INSERT INTO project_period (project_name, project_period_code, project_period_status) VALUES (?, ?, ?)',
            ('既有项目', 'DUP-001', 1),
        )
        dialog, saved_ids = self.create_dialog()
        self.fill_dialog(dialog, '新项目', '住宅二期', 'DUP-001')
        with patch.object(project_period_view.messagebox, 'askyesno', return_value=False):
            dialog.on_save()
        self.assertEqual(saved_ids, [])
        self.assertEqual(self.db.execute_query('SELECT COUNT(*) AS count FROM project_period WHERE project_period_code=?', ('DUP-001',))[0]['count'], 1)
        with patch.object(project_period_view.messagebox, 'askyesno', return_value=True), patch.object(project_period_view.messagebox, 'showinfo'):
            dialog.on_save()
        self.assertEqual(len(saved_ids), 1)

    def test_delete_unreferenced_project_period(self):
        period_id = self.db.execute_write(
            'INSERT INTO project_period (project_name, project_period_code, project_period_status) VALUES (?, ?, ?)',
            ('可删除项目', 'DEL-001', 1),
        )
        self.view.current_id = period_id
        with patch.object(project_period_view.messagebox, 'askyesno', return_value=True), patch.object(project_period_view.messagebox, 'showinfo'):
            self.view.on_delete()
        self.assertIsNone(self.get_period(period_id))

    def test_delete_referenced_project_period_is_blocked(self):
        period_id = self.db.execute_write(
            'INSERT INTO project_period (project_name, project_period_code, project_period_status) VALUES (?, ?, ?)',
            ('被引用项目', 'REF-001', 1),
        )
        self.db.execute_write(
            'INSERT INTO contract_master (contract_no, contract_name, project_period_id) VALUES (?, ?, ?)',
            ('HT-REF-001', '引用保护合同', period_id),
        )
        self.view.current_id = period_id
        with patch.object(project_period_view.messagebox, 'askyesno', return_value=True), patch.object(project_period_view.messagebox, 'showerror') as showerror:
            self.view.on_delete()
        self.assertIsNotNone(self.get_period(period_id))
        showerror.assert_called_once()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write('DELETE FROM project_period WHERE project_period_id = ?', (period_id,))


if __name__ == '__main__':
    unittest.main(verbosity=2)
