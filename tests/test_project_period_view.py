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
        for tree in (self.view.tree, self.view.virtual_tree):
            for item_id in tree.get_children():
                if tree.item(item_id)['values'][0] == period_id:
                    tree.selection_set(item_id)
                    self.view.on_select(tree=tree)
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

    def test_selecting_existing_project_fills_its_code(self):
        self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, period_name, project_period_code, project_code, period_code)
               VALUES (?, ?, ?, ?, ?)''',
            ('杭州项目', '一期', 'HZ-P1', 'HZ', 'P1'),
        )
        dialog, _ = self.create_dialog()
        dialog.set_field_value('项目名称', '杭州项目')
        dialog.fields['项目名称'].event_generate('<<ComboboxSelected>>')
        self.root.update()
        self.assertEqual(dialog.get_field_value('项目编码'), 'HZ')
        self.assertEqual(dialog.selected_project_code, 'HZ')
        dialog.window.destroy()

    def test_confirmed_project_code_change_updates_all_periods(self):
        first_id = self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, period_name, project_period_code, project_code, period_code)
               VALUES (?, ?, ?, ?, ?)''',
            ('杭州项目', '一期', 'HZ-P1', 'HZ', 'P1'),
        )
        second_id = self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, period_name, project_period_code, project_code, period_code, is_virtual_cross_period)
               VALUES (?, ?, ?, ?, ?, ?)''',
            ('杭州项目', '跨期', 'HZ-KQ', 'HZ', 'KQ', 1),
        )
        dialog, saved_ids = self.create_dialog()
        dialog.set_field_value('项目名称', '杭州项目')
        dialog.fields['项目名称'].event_generate('<<ComboboxSelected>>')
        self.root.update()
        dialog.set_field_value('项目编码', 'HZ2')
        dialog.set_field_value('分期名称', '二期')
        dialog.set_field_value('分期编码', 'P2')
        with patch.object(project_period_view.messagebox, 'askyesno', return_value=True), patch.object(project_period_view.messagebox, 'showinfo'):
            dialog.on_save()
        self.assertEqual(len(saved_ids), 1)
        first = self.get_period(first_id)
        second = self.get_period(second_id)
        added = self.get_period(saved_ids[0])
        self.assertEqual((first['project_code'], first['project_period_code']), ('HZ2', 'HZ2-P1'))
        self.assertEqual((second['project_code'], second['project_period_code']), ('HZ2', 'HZ2-KQ'))
        self.assertEqual((added['project_code'], added['project_period_code']), ('HZ2', 'HZ2-P2'))

    def test_declined_project_code_change_cancels_new_record(self):
        existing_id = self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, period_name, project_period_code, project_code, period_code)
               VALUES (?, ?, ?, ?, ?)''',
            ('杭州项目', '一期', 'HZ-P1', 'HZ', 'P1'),
        )
        dialog, saved_ids = self.create_dialog()
        dialog.set_field_value('项目名称', '杭州项目')
        dialog.fields['项目名称'].event_generate('<<ComboboxSelected>>')
        self.root.update()
        dialog.set_field_value('项目编码', 'HZ2')
        dialog.set_field_value('分期名称', '二期')
        dialog.set_field_value('分期编码', 'P2')
        with patch.object(project_period_view.messagebox, 'askyesno', return_value=False), patch.object(project_period_view.messagebox, 'showinfo'):
            dialog.on_save()
        self.assertEqual(saved_ids, [])
        self.assertEqual(self.db.execute_query(
            'SELECT COUNT(*) AS count FROM project_period WHERE project_name=?', ('杭州项目',)
        )[0]['count'], 1)
        existing = self.get_period(existing_id)
        self.assertEqual((existing['project_code'], existing['project_period_code']), ('HZ', 'HZ-P1'))
        dialog.window.destroy()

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

    def test_virtual_period_is_separated_and_shown_as_gray_type(self):
        normal_id = self.db.execute_write(
            'INSERT INTO project_period (project_name, period_name, project_period_code) VALUES (?, ?, ?)',
            ('项目甲', '跨期', 'MANUAL-CROSS'),
        )
        virtual_id = self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, period_name, project_period_code, is_virtual_cross_period)
               VALUES (?, ?, ?, ?)''',
            ('项目乙', '任意名称', 'SYSTEM-CROSS', 1),
        )
        self.view.refresh()

        normal_ids = [self.view.tree.item(item)['values'][0] for item in self.view.tree.get_children()]
        virtual_items = self.view.virtual_tree.get_children()
        self.assertIn(normal_id, normal_ids)
        self.assertEqual(len(virtual_items), 1)
        self.assertEqual(self.view.virtual_tree.item(virtual_items[0])['values'][0], virtual_id)
        self.assertEqual(self.view.virtual_tree.item(virtual_items[0])['values'][-1], '虚拟分期')
        self.assertIn('virtual_period', self.view.virtual_tree.item(virtual_items[0])['tags'])

    def test_virtual_period_is_readonly_but_orphan_can_be_deleted(self):
        virtual_id = self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, period_name, project_period_code, is_virtual_cross_period)
               VALUES (?, ?, ?, ?)''',
            ('跨期项目', '跨期', 'VIRTUAL-001', 1),
        )
        self.view.refresh()
        self.select_tree_row(virtual_id)
        self.assertEqual(self.view.detail_vars['分期类型'].get(), '虚拟分期')

        with patch.object(project_period_view.messagebox, 'showinfo') as showinfo:
            self.view.on_edit()
        showinfo.assert_called_once()

        with patch.object(project_period_view.messagebox, 'askyesno', return_value=True), patch.object(project_period_view.messagebox, 'showinfo'):
            self.view.on_delete()
        self.assertIsNone(self.get_period(virtual_id))

    def test_referenced_virtual_period_cannot_be_deleted(self):
        virtual_id = self.db.execute_write(
            '''INSERT INTO project_period
               (project_name, period_name, project_period_code, is_virtual_cross_period)
               VALUES (?, ?, ?, ?)''',
            ('跨期项目', '跨期', 'VIRTUAL-REF', 1),
        )
        self.db.execute_write(
            'INSERT INTO contract_master (contract_no, contract_name, project_period_id) VALUES (?, ?, ?)',
            ('HT-VIRTUAL-REF', '虚拟分期引用合同', virtual_id),
        )
        self.view.refresh()
        self.select_tree_row(virtual_id)
        with patch.object(project_period_view.messagebox, 'askyesno', return_value=True), patch.object(project_period_view.messagebox, 'showerror') as showerror:
            self.view.on_delete()
        self.assertIsNotNone(self.get_period(virtual_id))
        showerror.assert_called_once()


if __name__ == '__main__':
    unittest.main(verbosity=2)
