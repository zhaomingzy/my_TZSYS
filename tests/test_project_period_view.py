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
        self.db_path = os.path.join(self.temp_dir.name, 'ledger_test.db')
        self.db = DatabaseManager(self.db_path)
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

    def fill_form(self, project_name, period_name, code, status='在建', remark=''):
        self.view.fields['项目名称'].insert(0, project_name)
        self.view.fields['分期名称'].insert(0, period_name)
        self.view.fields['项目分期编码'].insert(0, code)
        self.view.status_combo.set(status)
        self.view.fields['备注'].insert(0, remark)

    def get_period(self, period_id):
        return self.db.get_project_period(period_id)

    def select_tree_row(self, period_id):
        for item_id in self.view.tree.get_children():
            values = self.view.tree.item(item_id)['values']
            if values[0] == period_id:
                self.view.tree.selection_set(item_id)
                self.view.on_select(None)
                return
        self.fail(f'Project period {period_id} was not found in the tree')

    def test_add_project_period(self):
        self.fill_form('济南项目', '住宅一期', 'JN-P1', '在建', '首批示例')

        with patch.object(project_period_view.messagebox, 'showinfo') as showinfo:
            self.view.on_save()

        rows = self.db.execute_query('SELECT * FROM project_period WHERE project_period_code = ?', ('JN-P1',))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['project_name'], '济南项目')
        self.assertEqual(rows[0]['period_name'], '住宅一期')
        self.assertEqual(rows[0]['project_period_status'], 1)
        self.assertEqual(rows[0]['remark'], '首批示例')
        showinfo.assert_called_once_with('成功', '记录已添加')

    def test_edit_project_period_and_status_backfill(self):
        period_id = self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, period_name, project_period_code, project_period_status, remark)
               VALUES (?, ?, ?, ?, ?)''',
            ('涿州项目', '住宅一期', 'ZZ-P1', 2, '原备注'),
        )
        self.view.refresh()

        self.select_tree_row(period_id)

        self.assertEqual(self.view.fields['项目名称'].get(), '涿州项目')
        self.assertEqual(self.view.fields['分期名称'].get(), '住宅一期')
        self.assertEqual(self.view.fields['项目分期编码'].get(), 'ZZ-P1')
        self.assertEqual(self.view.status_combo.get(), '完工')
        self.assertEqual(self.view.fields['备注'].get(), '原备注')

        self.view.fields['项目名称'].delete(0, tk.END)
        self.view.fields['项目名称'].insert(0, '涿州项目-更新')
        self.view.status_combo.set('终止')
        self.view.fields['备注'].delete(0, tk.END)
        self.view.fields['备注'].insert(0, '更新备注')

        with patch.object(project_period_view.messagebox, 'showinfo') as showinfo:
            self.view.on_save()

        updated = self.get_period(period_id)
        self.assertEqual(updated['project_name'], '涿州项目-更新')
        self.assertEqual(updated['project_period_status'], 3)
        self.assertEqual(updated['remark'], '更新备注')
        showinfo.assert_called_once_with('成功', '记录已更新')

    def test_duplicate_code_prompt_can_cancel_or_continue(self):
        self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, project_period_code, project_period_status)
               VALUES (?, ?, ?)''',
            ('既有项目', 'DUP-001', 1),
        )
        self.fill_form('新项目', '住宅二期', 'DUP-001')

        with patch.object(project_period_view.messagebox, 'askyesno', return_value=False) as askyesno:
            self.view.on_save()

        count_after_cancel = self.db.execute_query(
            'SELECT COUNT(*) AS cnt FROM project_period WHERE project_period_code = ?',
            ('DUP-001',),
        )[0]['cnt']
        self.assertEqual(count_after_cancel, 1)
        askyesno.assert_called_once_with('编码重复', '项目分期编码已存在，仍要保存吗？')

        with patch.object(project_period_view.messagebox, 'askyesno', return_value=True), \
             patch.object(project_period_view.messagebox, 'showinfo'):
            self.view.on_save()

        count_after_continue = self.db.execute_query(
            'SELECT COUNT(*) AS cnt FROM project_period WHERE project_period_code = ?',
            ('DUP-001',),
        )[0]['cnt']
        self.assertEqual(count_after_continue, 2)

    def test_delete_unreferenced_project_period(self):
        period_id = self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, project_period_code, project_period_status)
               VALUES (?, ?, ?)''',
            ('可删除项目', 'DEL-001', 1),
        )
        self.view.current_id = period_id

        with patch.object(project_period_view.messagebox, 'askyesno', return_value=True), \
             patch.object(project_period_view.messagebox, 'showinfo') as showinfo:
            self.view.on_delete()

        self.assertIsNone(self.get_period(period_id))
        showinfo.assert_called_once_with('成功', '记录已删除')

    def test_delete_referenced_project_period_is_blocked(self):
        period_id = self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, project_period_code, project_period_status)
               VALUES (?, ?, ?)''',
            ('被引用项目', 'REF-001', 1),
        )
        self.db.execute_write(
            '''INSERT INTO contract_master (contract_no, contract_name, project_period_id)
               VALUES (?, ?, ?)''',
            ('HT-REF-001', '引用保护合同', period_id),
        )
        self.view.current_id = period_id

        with patch.object(project_period_view.messagebox, 'askyesno', return_value=True), \
             patch.object(project_period_view.messagebox, 'showerror') as showerror:
            self.view.on_delete()

        self.assertIsNotNone(self.get_period(period_id))
        showerror.assert_called_once_with('无法删除', '该项目分期已被合同或业务台账引用，不能删除。')

        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute_write('DELETE FROM project_period WHERE project_period_id = ?', (period_id,))


if __name__ == '__main__':
    unittest.main(verbosity=2)
