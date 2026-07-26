import tkinter as tk
from tkinter import ttk
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock

from src.views.contract_change_view import ContractChangeView
from src.views.contract_cross_view import ContractCrossView
from src.views.contract_master_view import ContractMasterView
from src.views.contract_payment_view import ContractPaymentView
from src.views.contract_settlement_view import ContractSettlementView
from src.views.contract_supplement_view import ContractSupplementView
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

    class FakeTree:
        def __init__(self, column='#2'):
            self.column = column
            self.selected = None
            self.focused = None

        def identify_region(self, _x, _y):
            return 'cell'

        def identify_column(self, _x):
            return self.column

        def identify_row(self, _y):
            return 'row-1'

        def selection_set(self, item_id):
            self.selected = item_id

        def focus(self, item_id):
            self.focused = item_id

    def test_ledger_double_click_selects_then_opens_its_edit_dialog(self):
        cases = (
            (ContractMasterView, 'on_contract_double_click', 'open_edit_contract'),
            (ContractSupplementView, 'on_supplement_double_click', 'open_edit_supplement'),
            (ContractChangeView, 'on_change_double_click', 'open_edit_change'),
            (ContractSettlementView, 'on_settlement_double_click', 'open_edit_settlement'),
            (ContractPaymentView, 'on_payment_double_click', 'open_edit_payment'),
        )
        event = SimpleNamespace(x=10, y=10)
        for view_type, handler_name, edit_name in cases:
            view = view_type.__new__(view_type)
            view.tree = self.FakeTree()
            view.on_select = MagicMock()
            setattr(view, edit_name, MagicMock())
            getattr(view, handler_name)(event)
            self.assertEqual(view.tree.selected, 'row-1')
            self.assertEqual(view.tree.focused, 'row-1')
            view.on_select.assert_called_once_with(None)
            getattr(view, edit_name).assert_called_once_with()

    def test_ledger_double_click_does_not_edit_from_checkbox_column(self):
        view = ContractPaymentView.__new__(ContractPaymentView)
        view.tree = self.FakeTree(column='#1')
        view.on_select = MagicMock()
        view.open_edit_payment = MagicMock()
        self.assertEqual(view.on_payment_double_click(SimpleNamespace(x=10, y=10)), 'break')
        view.on_select.assert_not_called()
        view.open_edit_payment.assert_not_called()

    def test_cross_allocation_double_click_selects_then_opens_editor(self):
        view = ContractCrossView.__new__(ContractCrossView)
        view.master_tree = self.FakeTree()
        view.on_master_select = MagicMock()
        view.on_edit_allocation = MagicMock()
        view.on_master_double_click(SimpleNamespace(x=10, y=10))
        self.assertEqual(view.master_tree.selected, 'row-1')
        self.assertEqual(view.master_tree.focused, 'row-1')
        view.on_master_select.assert_called_once_with(None)
        view.on_edit_allocation.assert_called_once_with()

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
