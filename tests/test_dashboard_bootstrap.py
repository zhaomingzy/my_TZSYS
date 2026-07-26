import tkinter as tk
from tkinter import ttk
import unittest

import ttkbootstrap as ttkb
from types import SimpleNamespace
from unittest.mock import Mock
from unittest.mock import patch

from src.views.dashboard_view import DashboardView, MultiSelectDropdown, dashboard_button, get_dashboard_palette
from src.views.main_window import MainWindow
from src.views.ui_theme import COLORS, apply_action_button_hierarchy, apply_app_style


class DashboardBootstrapTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tk.Tk()
        cls.root.withdraw()
        style = ttkb.Style.get_instance()
        if style is None:
            style = ttkb.Style(theme='cosmo')
        else:
            style.theme_use('cosmo')
        apply_app_style(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()
        # ttkbootstrap keeps a process-level Style singleton.  Reset it after
        # destroying this test root so later Tk tests bind to their own root.
        ttkb.Style.instance = None

    def test_cosmo_theme_and_palette_are_active(self):
        style = ttkb.Style.get_instance()
        self.assertEqual(style.theme.name, 'cosmo')
        self.assertEqual(get_dashboard_palette()['primary'].lower(), '#2780e3')

    def test_dashboard_buttons_keep_semantic_bootstyles(self):
        frame = ttkb.Frame(self.root)
        refresh = dashboard_button(frame, text='刷新', command=lambda: None, bootstyle='primary')
        apply_action_button_hierarchy(frame)
        self.assertEqual(refresh.cget('style'), 'primary.TButton')

    def test_navigation_section_title_has_its_own_non_button_hierarchy(self):
        style = ttk.Style(self.root)
        self.assertEqual(style.lookup('NavSectionHeader.TFrame', 'background'), '#FF8A1F')
        self.assertEqual(style.lookup('NavSectionAccent.TFrame', 'background'), '#FFFFFF')
        self.assertEqual(style.lookup('NavSectionTitle.TLabel', 'foreground'), '#FFFFFF')
        title_font = style.lookup('NavSectionTitle.TLabel', 'font')
        self.assertIn('Segoe UI Semibold', title_font)
        self.assertTrue(title_font.endswith('17'))
        self.assertEqual(style.lookup('DashboardPageTitle.TLabel', 'background'), COLORS['primary'])
        self.assertEqual(style.lookup('DashboardPageTitle.TLabel', 'foreground'), '#FFFFFF')
        self.assertEqual(style.lookup('Nav.TButton', 'background'), COLORS['surface'])

    def test_filter_confirmation_handlers_refresh_once(self):
        view = DashboardView.__new__(DashboardView)
        view.refresh = Mock()
        view._update_period_filter_state = Mock()

        DashboardView._on_filter_selected(view, [])
        view.refresh.assert_called_once()

        view.refresh.reset_mock()
        DashboardView._on_project_selected(view, [])
        view._update_period_filter_state.assert_called_once()
        view.refresh.assert_called_once()

        view.refresh.reset_mock()
        DashboardView._on_statistics_scope_selected(view)
        self.assertEqual(view._update_period_filter_state.call_count, 2)
        view.refresh.assert_called_once()

    def test_global_suggestion_replaces_project_and_syncs_period(self):
        class FakeFilter:
            def __init__(self, options=(), selected=()):
                self.options = list(options)
                self.selected = list(selected)

            def set_options(self, options, selected=None):
                self.options = list(options)
                self.selected = list(selected or [])

            def clear(self):
                self.selected = []

        class FakeVar:
            def get(self):
                return '项目分期口径'

        view = DashboardView.__new__(DashboardView)
        view.project_filter = FakeFilter(('项目甲', '项目乙'), ('项目乙',))
        view.period_filter = FakeFilter(('一期', '二期'), ('一期',))
        view.statistics_scope_var = FakeVar()
        view._update_period_filter_state = Mock()
        view.refresh = Mock()

        DashboardView.apply_global_search_suggestion(view, {
            'kind': 'period', 'project_name': '项目甲', 'period_name': '二期',
            'search_text': '项目甲 / 二期',
        })

        self.assertEqual(view.project_filter.selected, ['项目甲'])
        self.assertEqual(view.period_filter.selected, ['二期'])
        self.assertEqual(view.global_project_period_keyword, '项目甲 / 二期')
        view._update_period_filter_state.assert_called_once()
        view.refresh.assert_called_once()

    def test_dashboard_stores_initial_global_keyword_without_duplicate_render(self):
        view = DashboardView.__new__(DashboardView)
        view.global_project_period_keyword = ''
        view._is_active = False
        view.refresh = Mock()

        DashboardView.set_global_search_keyword(view, '项目一')
        self.assertEqual(view.global_project_period_keyword, '项目一')
        view.refresh.assert_not_called()

        view._is_active = True
        DashboardView.set_global_search_keyword(view, '项目一')
        view.refresh.assert_not_called()
        DashboardView.set_global_search_keyword(view, '项目二')
        view.refresh.assert_called_once()

    def test_dashboard_detail_rows_follow_the_clicked_visual_scope(self):
        view = DashboardView.__new__(DashboardView)
        view._last_dashboard_data = {
            'contracts': [
                {'contract_name': '合同甲', 'performance_status': 0, 'settlement_status': 2, 'change_amount': 8},
                {'contract_name': '合同乙', 'performance_status': 1, 'settlement_status': 0, 'change_amount': 0},
            ],
        }

        title, rows = DashboardView._detail_rows(view, 'settled_contract_count')
        self.assertEqual(title, '已结算合同数量')
        self.assertEqual([row['contract_name'] for row in rows], ['合同甲'])

        title, rows = DashboardView._detail_rows(view, 'performance_status:1')
        self.assertEqual(title, '履约结束')
        self.assertEqual([row['contract_name'] for row in rows], ['合同乙'])

        title, rows = DashboardView._detail_rows(view, 'change_amount')
        self.assertEqual(title, '变更签证金额')
        self.assertEqual([row['contract_name'] for row in rows], ['合同甲'])

        title, rows = DashboardView._detail_rows(view, 'amount_comparison')
        self.assertEqual(title, '合同产值付款对比')
        self.assertEqual([row['contract_name'] for row in rows], ['合同甲', '合同乙'])

    def test_dashboard_detail_dialog_replaces_the_previous_one(self):
        view = DashboardView.__new__(DashboardView)
        view.parent = Mock()
        view._last_dashboard_data = {'contracts': []}
        view._detail_rows = Mock(return_value=('合同数量', []))
        old_window = Mock()
        old_window.winfo_exists.return_value = True
        view._detail_dialog = SimpleNamespace(window=old_window)

        with patch('src.views.dashboard_view.DashboardDetailDialog') as dialog_class:
            DashboardView._open_detail(view, 'contract_count')

        old_window.destroy.assert_called_once_with()
        dialog_class.assert_called_once_with(view.parent, '合同数量', [])
        self.assertIs(view._detail_dialog, dialog_class.return_value)

    def test_keyboard_suggestion_highlight_applies_to_dashboard_immediately(self):
        class FakeListbox:
            def __init__(self):
                self.selected = ()
                self.active = None

            def curselection(self):
                return self.selected

            def selection_clear(self, _first, _last):
                self.selected = ()

            def selection_set(self, index):
                self.selected = (index,)

            def activate(self, index):
                self.active = index

            def see(self, _index):
                pass

        dashboard = Mock()
        root = Mock()
        window = MainWindow.__new__(MainWindow)
        window.root = root
        window._search_after_id = 'pending-search'
        window.current_view = 'dashboard'
        window.current_view_instance = dashboard
        window._suggestions = [
            {'kind': 'project', 'project_name': '项目甲'},
            {'kind': 'period', 'project_name': '项目乙', 'period_name': '一期'},
        ]
        listbox = FakeListbox()
        window._suggestion_popup = (None, listbox)

        self.assertEqual(MainWindow._move_suggestion_selection(window, None, 1), 'break')
        self.assertEqual(listbox.selected, (0,))
        root.after_cancel.assert_called_once_with('pending-search')
        self.assertIsNone(window._search_after_id)
        dashboard.apply_global_search_suggestion.assert_called_once_with(window._suggestions[0])

    def test_hovered_suggestion_previews_dashboard_without_confirming_filters(self):
        class FakeFilter:
            def __init__(self, selected):
                self.selected = list(selected)

            def get_selected(self):
                return list(self.selected)

        class FakeVar:
            def get(self):
                return '项目分期口径'

        view = DashboardView.__new__(DashboardView)
        view.project_filter = FakeFilter(['原项目'])
        view.period_filter = FakeFilter(['原分期'])
        view.performance_filter = FakeFilter([])
        view.settlement_filter = FakeFilter([])
        view.cost_category_filter = FakeFilter([])
        view.statistics_scope_var = FakeVar()
        view.global_project_period_keyword = '原项目 / 原分期'
        view._render = Mock()

        with patch('src.views.dashboard_view.get_dashboard_data', return_value={'metrics': {}}) as query:
            self.assertTrue(DashboardView.preview_global_search_suggestion(view, {
                'kind': 'period', 'project_name': '项目甲', 'period_name': '二期',
                'search_text': '项目甲 / 二期',
            }))

        self.assertEqual(view.project_filter.selected, ['原项目'])
        self.assertEqual(view.period_filter.selected, ['原分期'])
        self.assertEqual(view.global_project_period_keyword, '原项目 / 原分期')
        self.assertEqual(query.call_args.kwargs['project_name'], ['项目甲'])
        self.assertEqual(query.call_args.kwargs['period_name'], ['二期'])
        view._render.assert_called_once_with({'metrics': {}})

    def test_cached_ledger_refreshes_only_after_database_change(self):
        window = MainWindow.__new__(MainWindow)
        view = Mock()
        window._view_cache = {'settlement': (Mock(), view)}
        window._dirty_cached_views = set()
        window._database_change_count = 10
        window._get_database_change_count = Mock(return_value=10)

        window._mark_cached_views_dirty_if_database_changed()
        window._refresh_cached_view_if_dirty('settlement')
        view.refresh.assert_not_called()

        window._get_database_change_count.return_value = 11
        window._mark_cached_views_dirty_if_database_changed()
        window._refresh_cached_view_if_dirty('settlement')

        view.refresh.assert_called_once_with()
        self.assertNotIn('settlement', window._dirty_cached_views)

    def test_multiselect_uses_primary_outline_entry_button(self):
        widget = MultiSelectDropdown(self.root, '全部项目名称')
        self.assertEqual(widget.button.cget('style'), 'primary.Outline.TButton')
        self.assertEqual(widget.text_var.get(), '全部项目名称  ▾')
        widget.set_options(['项目甲'], selected=['项目甲'])
        self.assertEqual(widget.text_var.get(), '项目甲  ▾')
        widget.destroy()

    def test_multiselect_popup_is_positioned_below_the_triggering_field(self):
        self.assertEqual(
            MultiSelectDropdown._popup_position(420, 180, 32, 280, 260, 1920, 1080),
            (420, 214),
        )
        # Near the right/bottom edge, the popup remains visible and opens above.
        self.assertEqual(
            MultiSelectDropdown._popup_position(1800, 900, 32, 280, 260, 1920, 1080),
            (1640, 638),
        )


if __name__ == '__main__':
    unittest.main()
