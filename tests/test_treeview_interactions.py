import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest

from src.views.ui_theme import (
    autofit_treeview_columns,
    install_treeview_cell_tooltips,
    visible_treeview_columns,
)


class TreeviewInteractionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def make_tree(self):
        tree = ttk.Treeview(self.root, columns=('contract_id', 'contract_name', 'project_name'), show='headings')
        for column in tree['columns']:
            tree.heading(column, text=column)
            tree.column(column, width=80)
        tree['displaycolumns'] = ('contract_name', 'project_name')
        tree.pack()
        return tree

    def test_visible_columns_follow_displaycolumns_and_all(self):
        tree = self.make_tree()
        self.assertEqual(visible_treeview_columns(tree), ('contract_name', 'project_name'))
        tree['displaycolumns'] = '#all'
        self.assertEqual(visible_treeview_columns(tree), ('contract_id', 'contract_name', 'project_name'))
        tree.destroy()

    def test_tooltip_targets_visible_column_when_id_is_hidden(self):
        tree = self.make_tree()
        tree.column('contract_name', width=60)
        item = tree.insert('', 'end', values=('1', '这是一个被截断的合同名称', '项目'))
        tooltip = install_treeview_cell_tooltips(tree)
        tree.identify_row = lambda _y: item
        tree.identify_column = lambda _x: '#1'
        tree.identify_region = lambda _x, _y: 'cell'
        tooltip._on_motion(SimpleNamespace(x=4, y=4, x_root=100, y_root=100))
        self.assertIsNotNone(tooltip.pending)
        self.assertEqual(tooltip.pending[1], 'contract_name')
        tree.destroy()

    def test_manual_column_width_survives_autofit_and_keeps_columns_fixed(self):
        tree = self.make_tree()
        install_treeview_cell_tooltips(tree)
        controller = tree._column_width_controller
        tree.column('contract_name', width=186)
        controller.resizing = True
        controller._capture_manual_widths()
        tree.insert('', 'end', values=('1', '短名称', '项目'))
        autofit_treeview_columns(tree)
        self.assertEqual(int(tree.column('contract_name', 'width')), 186)
        self.assertFalse(bool(tree.column('contract_name', 'stretch')))
        self.assertFalse(bool(tree.column('project_name', 'stretch')))
        tree.destroy()
