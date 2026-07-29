# ============================================================
# 主窗口 - 4 块布局
# ============================================================

import tkinter as tk
from tkinter import ttk

import ttkbootstrap as ttkb
from src.models.db_manager import db
from src.services.global_navigation import (
    build_navigation_suggestions,
    navigation_sources_for_view,
)
from src.views.project_period_view import ProjectPeriodView
from src.views.dashboard_view import DashboardView
from src.views.contract_master_view import ContractMasterView
from src.views.contract_cross_view import ContractCrossView
from src.views.contract_supplement_view import ContractSupplementView
from src.views.contract_change_view import ContractChangeView
from src.views.contract_settlement_view import ContractSettlementView
from src.views.contract_payment_view import ContractPaymentView
from src.views.export_center_view import ExportCenterView
from src.views.help_view import HelpView, get_help_search_entries
from src.views.settings_view import SettingsView, get_settings_search_entries
from src.views.live_search import highlight_treeview_matches
from src.views.project_period_suggestions import (
    find_project_period_suggestions,
    move_suggestion_index,
)
from src.views.ui_theme import COLORS, apply_action_button_hierarchy, apply_app_style
from src.runtime_paths import resource_path
from src.services.tray_controller import TrayController


class MainWindow:
    # These pages have dense, similarly structured ledger layouts.  Keeping
    # their widgets alive removes the visible re-layout caused by rebuilding
    # every field and Treeview on each navigation.
    CACHED_VIEW_KEYS = frozenset({
        'contract', 'cross', 'supplement', 'change', 'settlement', 'payment',
    })
    SEARCH_PLACEHOLDERS = {
        'dashboard': '请输入项目名称或分期名称',
        'export_center': '请输入项目名称或分期名称',
        'help': '请输入使用说明关键词',
        'settings': '请输入系统设置关键词',
        'default': '请输入关键词',
    }
    SEARCH_TREE_ATTRIBUTES = {
        'project_period': ('tree',),
        'contract': ('tree',),
        'cross': ('master_tree',),
        'supplement': ('tree',),
        'change': ('tree',),
        'settlement': ('tree',),
        'payment': ('tree',),
    }

    def __init__(self, root):
        self.root = root
        bootstrap_style = ttkb.Style.get_instance()
        if bootstrap_style is None:
            ttkb.Style(theme='cosmo')
        elif bootstrap_style.theme.name != 'cosmo':
            bootstrap_style.theme_use('cosmo')
        self.root.title('本地成本台账系统')
        try:
            self.root.iconbitmap(resource_path('assets', 'app.ico'))
        except tk.TclError:
            pass
        try:
            self._taskbar_icon = tk.PhotoImage(file=resource_path('assets', 'app-icon.png'))
            self.root.iconphoto(True, self._taskbar_icon)
        except tk.TclError:
            self._taskbar_icon = None
        self.tray = TrayController(
            self.root,
            resource_path('assets', 'app-icon.png'),
            '本地成本台账系统',
        )
        self.root.protocol('WM_DELETE_WINDOW', self.tray.handle_window_close)
        self.root.bind('<Map>', self._maximize_on_restore, add='+')
        self.root.geometry('1400x800')
        self.root.minsize(1080, 620)
        apply_app_style(self.root)
        self._setup_ui()
        self.tray.start()
        self._show_initial_window()

    def _maximize_window(self):
        """Maximize the main window while preserving platform fallbacks."""
        try:
            self.root.state('zoomed')
        except tk.TclError:
            # Keep the configured 1400x800 geometry on platforms without zoomed state.
            pass

    def _show_initial_window(self):
        """Reveal the fully initialized window directly in its maximized state."""
        self._maximize_window()
        self.root.deiconify()

    def _maximize_on_restore(self, event):
        if event.widget is self.root:
            self.root.after_idle(self._maximize_window)

    def maximize_window(self):
        self.tray.maximize_window()

    def _setup_ui(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # 顶部工具栏：品牌和上下文搜索保持在同一视觉层级。
        self.toolbar = ttk.Frame(self.root, style='Toolbar.TFrame', padding=(18, 11))
        self.toolbar.grid(row=0, column=0, sticky='ew')
        self.toolbar.columnconfigure(2, weight=1)

        brand = ttk.Frame(self.toolbar, style='Toolbar.TFrame')
        brand.grid(row=0, column=0, rowspan=2, sticky='w', padx=(0, 24))
        ttk.Label(brand, text='本地成本台账系统', style='AppTitle.TLabel').pack(anchor='w')
        ttk.Label(brand, text='合同成本集中管理 · 过程记录可追溯', style='AppSubtitle.TLabel').pack(anchor='w', pady=(2, 0))

        self.search_var = tk.StringVar()
        self._search_placeholder_active = False
        self._search_after_id = None
        self._suggestion_popup = None
        self._suggestions = []
        self._suppress_suggestions = False
        self._hovered_suggestion_index = None
        self._dashboard_hover_preview_active = False
        self.project_period_rows = db.get_project_periods(include_virtual=True)
        self.help_search_entries = get_help_search_entries()
        self.settings_search_entries = get_settings_search_entries()
        ttk.Button(self.toolbar, text='全局搜索', command=self.on_search, style='Primary.TButton').grid(
            row=0, column=1, rowspan=2, sticky='w', padx=(0, 6)
        )
        self.search_entry = ttk.Entry(self.toolbar, textvariable=self.search_var, width=32, style='SearchPlaceholder.TEntry')
        self.search_entry.grid(row=0, column=2, rowspan=2, sticky='ew', padx=(0, 6))
        self.search_entry.bind('<Return>', self.on_search)
        self.search_entry.bind('<Down>', self._focus_first_suggestion)
        self.search_entry.bind('<Escape>', self._close_suggestions_to_search)
        self.search_entry.bind('<FocusIn>', self._on_search_focus_in)
        self.search_entry.bind('<FocusOut>', self._on_search_focus_out)
        self.search_status_var = tk.StringVar()
        ttk.Label(self.toolbar, textvariable=self.search_status_var, style='Toolbar.TLabel').grid(
            row=0, column=3, rowspan=2, sticky='w', padx=(6, 0)
        )
        self.search_var.trace_add('write', self._on_search_text_changed)
        self._set_search_placeholder(self.SEARCH_PLACEHOLDERS['default'])

        # 主体
        self.main_frame = ttk.Frame(self.root, padding=(14, 14, 14, 12))
        self.main_frame.grid(row=1, column=0, sticky='nsew')
        self.main_frame.columnconfigure(1, weight=1)
        self.main_frame.rowconfigure(0, weight=1)

        # 左侧导航
        self.nav_frame = ttk.Frame(self.main_frame, style='Nav.TFrame', padding=(8, 8))
        self.nav_frame.grid(row=0, column=0, sticky='ns', padx=(0, 14))
        self.nav_frame.rowconfigure(2, weight=1)
        self.nav_frame.columnconfigure(0, weight=1)
        nav_section_header = tk.Label(
            self.nav_frame,
            text='业务模块',
            background='#F57C00',
            foreground='#FFFFFF',
            font=('Microsoft YaHei UI', 14, 'bold'),
            anchor='w',
            padx=16,
        )
        nav_section_header.grid(row=0, column=0, sticky='ew', pady=(2, 7), ipady=5)

        business_items = [
            ('仪表看板', 'dashboard'),
            ('合同台账', 'contract'),
            ('跨期分摊', 'cross'),
            ('补充合同', 'supplement'),
            ('变更签证', 'change'),
            ('结算台账', 'settlement'),
            ('产值付款', 'payment'),
        ]
        utility_items = [
            ('导出中心', 'export_center'),
            ('项目分期', 'project_period'),
            ('使用说明', 'help'),
            ('系统设置', 'settings'),
        ]
        self.view_frames = {}
        self.nav_buttons = {}
        business_frame = ttk.Frame(self.nav_frame, style='Nav.TFrame')
        business_frame.grid(row=2, column=0, sticky='nsew')
        utility_frame = ttk.Frame(self.nav_frame, style='Nav.TFrame')
        utility_frame.grid(row=3, column=0, sticky='sew', pady=(8, 0))
        ttk.Separator(utility_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 8))
        for container, items in ((business_frame, business_items), (utility_frame, utility_items)):
            for label, key in items:
                btn = ttk.Button(
                    container,
                    text=label,
                    style='Nav.TButton',
                    command=lambda k=key: self.switch_view(k),
                )
                btn.pack(fill=tk.X, pady=2)
                self.nav_buttons[key] = btn

        # 右侧内容区（标题固定，点击导航后只替换业务页面）
        self.content_frame = ttk.Frame(self.main_frame)
        self.content_frame.grid(row=0, column=1, sticky='nsew')
        self.content_frame.columnconfigure(0, weight=1)
        self.content_frame.rowconfigure(1, weight=1)
        self.content_title_var = tk.StringVar()
        self.content_hint_var = tk.StringVar()
        content_header = ttk.Frame(self.content_frame)
        content_header.grid(row=0, column=0, sticky='ew', pady=(0, 10))
        content_header.columnconfigure(0, weight=1)
        self.content_title_label = ttk.Label(
            content_header, textvariable=self.content_title_var, style='PageTitle.TLabel',
        )
        self.content_title_label.grid(row=0, column=0, sticky='w')
        ttk.Label(content_header, textvariable=self.content_hint_var, style='PageHint.TLabel').grid(
            row=1, column=0, sticky='w', pady=(2, 0)
        )
        self.page_actions = ttk.Frame(content_header)
        self.page_actions.grid(row=0, column=1, rowspan=2, sticky='e')
        content_viewport = ttk.Frame(self.content_frame)
        content_viewport.grid(row=1, column=0, sticky='nsew')
        content_viewport.columnconfigure(0, weight=1)
        content_viewport.rowconfigure(0, weight=1)
        # Preserve the canvas viewport while scrollbars toggle.  Without these
        # reserved gutters, a tall ledger first lays out at the wider size and
        # then shifts its fields left when the vertical scrollbar appears.
        content_viewport.columnconfigure(1, minsize=18)
        content_viewport.rowconfigure(1, minsize=18)

        self.content_canvas = tk.Canvas(
            content_viewport,
            background='#F2F2F7',
            highlightthickness=0,
        )
        self.content_canvas.grid(row=0, column=0, sticky='nsew')
        self.content_v_scrollbar = ttk.Scrollbar(
            content_viewport,
            orient=tk.VERTICAL,
            command=self.content_canvas.yview,
        )
        self.content_v_scrollbar.grid(row=0, column=1, sticky='ns')
        self.content_h_scrollbar = ttk.Scrollbar(
            content_viewport,
            orient=tk.HORIZONTAL,
            command=self.content_canvas.xview,
        )
        self.content_h_scrollbar.grid(row=1, column=0, sticky='ew')
        self.content_canvas.configure(
            yscrollcommand=self._set_content_v_scrollbar,
            xscrollcommand=self._set_content_h_scrollbar,
        )
        self.content_v_scrollbar.grid_remove()
        self.content_h_scrollbar.grid_remove()

        self.content_body = ttk.Frame(self.content_canvas)
        self.content_window = self.content_canvas.create_window(
            (0, 0),
            window=self.content_body,
            anchor='nw',
        )
        self.content_body.bind('<Configure>', self._update_content_scrollregion)
        self.content_canvas.bind('<Configure>', self._resize_content_window)
        self.root.bind('<MouseWheel>', self._on_content_mousewheel, add='+')
        self.root.bind('<Shift-MouseWheel>', self._on_content_shift_mousewheel, add='+')

        # 默认进入高频业务模块，项目分期作为低频主数据维护入口放在导航底部。
        self.current_view = None
        self.current_view_instance = None
        self._active_view_host = None
        self._view_cache = {}
        self._dirty_cached_views = set()
        self._content_sync_after_id = None
        self._database_change_count = self._get_database_change_count()
        self.switch_view('dashboard')

    def switch_view(self, view_key):
        """切换视图"""
        self._mark_cached_views_dirty_if_database_changed()
        if view_key == self.current_view:
            self._refresh_cached_view_if_dirty(view_key)
            return

        self._hide_active_view()

        page_meta = {
            'dashboard': ('仪表看板', '按项目分期与业务状态查看合同规模、金额进度和图表'),
            'project_period': ('项目分期', '维护项目与分期基础信息，为各类合同台账提供归属依据。'),
            'contract': ('合同台账', '集中维护合同主档、履约状态与归档附件。'),
            'cross': ('跨期分摊', '按项目分期维护跨期合同的分摊比例与分析金额。'),
            'supplement': ('补充合同', '登记补充协议及其对合同金额的影响。'),
            'change': ('变更签证', '记录合同变更、签证内容和增减金额。'),
            'settlement': ('结算台账', '管理已生效的结算资料和结算金额。'),
            'payment': ('产值付款', '登记已完成的付款与确认产值数据。'),
            'export_center': ('导出中心', '选择合同汇总字段和筛选口径，预览确认后导出 Excel。'),
            'help': ('使用说明', '按模块查看操作步骤、关键字段和常见问题。'),
            'settings': ('系统设置', '管理本机数据、识别与复核、AI 配置和导出偏好。'),
        }
        title, hint = page_meta.get(view_key, ('业务模块', ''))
        self.content_title_var.set(title)
        self.content_title_label.configure(
            style='DashboardPageTitle.TLabel' if view_key == 'dashboard' else 'PageTitle.TLabel',
        )
        self.content_hint_var.set(hint)

        self._hide_suggestions()
        self._active_view_host, self.current_view_instance, created = self._get_view(view_key)
        self._active_view_host.pack(fill=tk.BOTH, expand=True)
        if created:
            apply_action_button_hierarchy(self._active_view_host)
        self._configure_page_actions(view_key, self.current_view_instance)
        self._refresh_cached_view_if_dirty(view_key)

        self.current_view = view_key
        for key, button in self.nav_buttons.items():
            button.configure(style='Active.Nav.TButton' if key == view_key else 'Nav.TButton')
        self._update_search_placeholder()
        self._apply_context_search()
        self.content_canvas.xview_moveto(0)
        self.content_canvas.yview_moveto(0)
        if view_key == 'dashboard':
            self.root.after_idle(lambda view=self.current_view_instance: self._activate_dashboard_view(view))
        else:
            self._request_content_size_sync()

    def _configure_page_actions(self, view_key, view):
        """Keep page-level actions visible above the scrolling content area."""
        for child in self.page_actions.winfo_children():
            child.destroy()
        if view_key != 'settings' or view is None:
            return
        ttk.Button(
            self.page_actions, text='恢复默认设置', command=view.on_reset,
            style='Secondary.TButton',
        ).pack(side=tk.RIGHT)
        ttk.Button(
            self.page_actions, text='保存设置', command=view.on_save,
            style='Primary.TButton',
        ).pack(side=tk.RIGHT, padx=(0, 8))

    def _get_view(self, view_key):
        """Return a view host and instance, reusing only high-frequency ledgers."""
        cached = view_key in self.CACHED_VIEW_KEYS
        if cached and view_key in self._view_cache:
            host, view = self._view_cache[view_key]
            return host, view, False

        host = ttk.Frame(self.content_body)
        if view_key == 'dashboard':
            view = DashboardView(host)
        elif view_key == 'project_period':
            view = ProjectPeriodView(host)
        elif view_key == 'contract':
            view = ContractMasterView(host)
        elif view_key == 'cross':
            view = ContractCrossView(host)
        elif view_key == 'supplement':
            view = ContractSupplementView(host)
        elif view_key == 'change':
            view = ContractChangeView(host)
        elif view_key == 'settlement':
            view = ContractSettlementView(host)
        elif view_key == 'payment':
            view = ContractPaymentView(host)
        elif view_key == 'export_center':
            view = ExportCenterView(host)
        elif view_key == 'help':
            view = HelpView(host, navigate=self.switch_view)
        elif view_key == 'settings':
            view = SettingsView(host)
        else:
            ttk.Label(host, text=f'页面 [{view_key}] 开发中...', font=('Microsoft YaHei', 14)).pack(expand=True)
            view = None
        if cached:
            self._view_cache[view_key] = (host, view)
        return host, view, True

    def _hide_active_view(self):
        if self._active_view_host is None:
            return
        if self.current_view in self.CACHED_VIEW_KEYS:
            self._active_view_host.pack_forget()
        else:
            self._active_view_host.destroy()
        self._active_view_host = None

    def _get_database_change_count(self):
        """Read SQLite's connection-local mutation counter without issuing writes."""
        try:
            return db.connect().total_changes
        except Exception:
            return None

    def _mark_cached_views_dirty_if_database_changed(self):
        current_count = self._get_database_change_count()
        if current_count is None:
            return
        if self._database_change_count is not None and current_count != self._database_change_count:
            self._dirty_cached_views.update(self._view_cache)
        self._database_change_count = current_count

    def _refresh_cached_view_if_dirty(self, view_key):
        if view_key not in self._dirty_cached_views:
            return
        cached = self._view_cache.get(view_key)
        if cached is None:
            return
        _host, view = cached
        refresh = getattr(view, 'refresh', None)
        if callable(refresh):
            refresh()
        self._dirty_cached_views.discard(view_key)

    def _activate_dashboard_view(self, view):
        """Size the dashboard viewport before its first HTML render.

        HtmlFrame calculates its document size while loading.  Deferring that
        one render until the canvas is measured prevents a second reflow and
        the momentary dashboard shake that occurred on view switches.
        """
        if self.current_view != 'dashboard' or self.current_view_instance is not view:
            return
        self._sync_content_size()
        view.activate()
        self._request_content_size_sync()

    def _update_content_scrollregion(self, _event=None):
        self._request_content_size_sync()

    def _resize_content_window(self, _event=None):
        self._request_content_size_sync()

    def _request_content_size_sync(self):
        """Coalesce geometry bursts from a page switch into one canvas resize."""
        if self._content_sync_after_id is not None:
            return
        self._content_sync_after_id = self.root.after_idle(self._run_content_size_sync)

    def _run_content_size_sync(self):
        self._content_sync_after_id = None
        self._sync_content_size()

    def _sync_content_size(self):
        """Keep the page at least viewport-sized while preserving overflow for scrolling."""
        if not self.content_body.winfo_exists():
            return
        self.content_body.update_idletasks()
        viewport_width = max(self.content_canvas.winfo_width(), 1)
        viewport_height = max(self.content_canvas.winfo_height(), 1)
        content_width = max(self.content_body.winfo_reqwidth(), viewport_width)
        content_height = max(self.content_body.winfo_reqheight(), viewport_height)
        self.content_canvas.itemconfigure(
            self.content_window,
            width=content_width,
            height=content_height,
        )
        self.content_canvas.configure(
            scrollregion=(0, 0, content_width, content_height),
        )
        self._update_content_scrollbar_visibility()

    def _set_content_v_scrollbar(self, first, last):
        self.content_v_scrollbar.set(first, last)
        self._set_content_scrollbar_visible(
            self.content_v_scrollbar,
            float(first) > 0 or float(last) < 1,
        )

    def _set_content_h_scrollbar(self, first, last):
        self.content_h_scrollbar.set(first, last)
        self._set_content_scrollbar_visible(
            self.content_h_scrollbar,
            float(first) > 0 or float(last) < 1,
        )

    def _set_content_scrollbar_visible(self, scrollbar, visible):
        if visible:
            scrollbar.grid()
        else:
            scrollbar.grid_remove()

    def _update_content_scrollbar_visibility(self):
        """Keep the main-page scrollbars out of sight until a page really overflows."""
        required_width = self.content_body.winfo_reqwidth()
        required_height = self.content_body.winfo_reqheight()
        viewport_width = max(self.content_canvas.winfo_width(), 1)
        viewport_height = max(self.content_canvas.winfo_height(), 1)
        self._set_content_scrollbar_visible(
            self.content_h_scrollbar,
            required_width > viewport_width,
        )
        self._set_content_scrollbar_visible(
            self.content_v_scrollbar,
            required_height > viewport_height,
        )

    def _pointer_is_over_content(self):
        pointer_x = self.root.winfo_pointerx()
        pointer_y = self.root.winfo_pointery()
        canvas_x = self.content_canvas.winfo_rootx()
        canvas_y = self.content_canvas.winfo_rooty()
        return (
            canvas_x <= pointer_x < canvas_x + self.content_canvas.winfo_width()
            and canvas_y <= pointer_y < canvas_y + self.content_canvas.winfo_height()
        )

    @staticmethod
    def _widget_uses_own_mousewheel(widget):
        return isinstance(widget, (ttk.Treeview, tk.Text))

    def _on_content_mousewheel(self, event):
        if not self._pointer_is_over_content() or self._widget_uses_own_mousewheel(event.widget):
            return None
        units = -1 if event.delta > 0 else 1
        self.content_canvas.yview_scroll(units * 3, 'units')
        return 'break'

    def _on_content_shift_mousewheel(self, event):
        if not self._pointer_is_over_content() or self._widget_uses_own_mousewheel(event.widget):
            return None
        units = -1 if event.delta > 0 else 1
        self.content_canvas.xview_scroll(units * 3, 'units')
        return 'break'

    def _on_search_focus_in(self, _event=None):
        if self._search_placeholder_active:
            self._search_placeholder_active = False
            self.search_var.set('')
            self.search_entry.configure(style='Search.TEntry')

    def _on_search_focus_out(self, _event=None):
        self.root.after(120, self._hide_suggestions_after_focus_change)
        if not self.search_var.get().strip():
            self._update_search_placeholder()

    def _set_search_placeholder(self, text):
        self._search_placeholder_active = True
        self.search_var.set(text)
        self.search_entry.configure(style='SearchPlaceholder.TEntry')

    def _update_search_placeholder(self):
        placeholder = self.SEARCH_PLACEHOLDERS.get(self.current_view, self.SEARCH_PLACEHOLDERS['default'])
        if self._search_placeholder_active or not self.search_var.get().strip():
            self._set_search_placeholder(placeholder)

    def _search_keyword(self):
        return '' if self._search_placeholder_active else self.search_var.get().strip()

    def _on_search_text_changed(self, *_args):
        if self._search_placeholder_active:
            return
        if self._suppress_suggestions:
            return
        self._refresh_suggestions()
        if self._search_after_id is not None:
            self.root.after_cancel(self._search_after_id)
        self._search_after_id = self.root.after(120, self._apply_context_search)

    def on_search(self, *_args):
        if self._search_after_id is not None:
            self.root.after_cancel(self._search_after_id)
            self._search_after_id = None
        self._apply_context_search()

    def _apply_context_search(self):
        self._search_after_id = None
        if self.current_view_instance is None:
            return
        keyword = self._search_keyword()
        if self.current_view == 'dashboard':
            self.current_view_instance.set_global_search_keyword(keyword)
            return
        if self.current_view == 'export_center':
            self.current_view_instance.set_global_search_keyword(keyword)
            return

        matched_count = 0
        for attribute in self.SEARCH_TREE_ATTRIBUTES.get(self.current_view, ()):
            tree = getattr(self.current_view_instance, attribute, None)
            if isinstance(tree, ttk.Treeview):
                matched_count += len(highlight_treeview_matches(tree, keyword))
        if keyword and not self._suggestions:
            self.search_status_var.set(f'高亮 {matched_count} 条' if matched_count else '未找到结果')

    def _refresh_suggestions(self):
        keyword = self._search_keyword()
        project_rows, navigation_entries = navigation_sources_for_view(
            self.current_view,
            self.project_period_rows,
            self.help_search_entries,
            self.settings_search_entries,
        )
        self._suggestions = build_navigation_suggestions(
            keyword, project_rows, navigation_entries,
        )
        if not self._suggestions:
            self._hide_suggestions()
            self.search_status_var.set('未找到结果' if keyword else '')
            return
        self.search_status_var.set(f'找到 {len(self._suggestions)} 个结果')
        self._show_suggestions()

    def _show_suggestions(self):
        suggestions = list(self._suggestions)
        self._hide_suggestions()
        self._suggestions = suggestions
        popup = tk.Toplevel(self.root)
        popup.withdraw()
        popup.overrideredirect(True)
        popup.transient(self.root)
        frame = ttk.Frame(popup, relief=tk.SOLID, borderwidth=1, padding=2)
        frame.pack(fill=tk.BOTH, expand=True)
        listbox = tk.Listbox(frame, activestyle='none', height=min(len(self._suggestions), 8), exportselection=False)
        listbox.pack(fill=tk.BOTH, expand=True)
        for suggestion in self._suggestions:
            listbox.insert(tk.END, suggestion['label'])
        listbox.bind('<Motion>', self._preview_suggestion_on_hover)
        listbox.bind('<Leave>', self._restore_dashboard_hover_preview)
        listbox.bind('<ButtonPress-1>', self._select_suggestion)
        listbox.bind('<Return>', self._select_suggestion)
        listbox.bind('<Up>', lambda event: self._move_suggestion_selection(event, -1))
        listbox.bind('<Down>', lambda event: self._move_suggestion_selection(event, 1))
        listbox.bind('<Escape>', self._close_suggestions_to_search)
        self.search_entry.update_idletasks()
        popup.geometry(f'{max(self.search_entry.winfo_width(), 320)}x{min(len(self._suggestions), 8) * 25 + 6}+'
                       f'{self.search_entry.winfo_rootx()}+{self.search_entry.winfo_rooty() + self.search_entry.winfo_height() + 2}')
        popup.deiconify()
        self._suggestion_popup = (popup, listbox)

    def _hide_suggestions(self):
        self._restore_dashboard_hover_preview()
        if self._suggestion_popup is not None:
            popup, _listbox = self._suggestion_popup
            if popup.winfo_exists():
                popup.destroy()
        self._suggestion_popup = None
        self._suggestions = []
        self._hovered_suggestion_index = None

    def _hide_suggestions_after_focus_change(self):
        if self._suggestion_popup is None:
            return
        popup, _listbox = self._suggestion_popup
        focused_widget = self.root.focus_get()
        if focused_widget is not None and focused_widget.winfo_toplevel() == popup:
            return
        self._hide_suggestions()

    def _focus_first_suggestion(self, _event=None):
        if self._suggestion_popup is None or not self._suggestions:
            return None
        _popup, listbox = self._suggestion_popup
        listbox.selection_clear(0, tk.END)
        listbox.selection_set(0)
        listbox.activate(0)
        listbox.see(0)
        listbox.focus_set()
        self._dashboard_hover_preview_active = False
        self._hovered_suggestion_index = None
        self._apply_dashboard_suggestion(self._suggestions[0])
        return 'break'

    def _move_suggestion_selection(self, _event, direction):
        if self._suggestion_popup is None:
            return 'break'
        _popup, listbox = self._suggestion_popup
        selected = listbox.curselection()
        current_index = selected[0] if selected else None
        next_index = move_suggestion_index(current_index, direction, len(self._suggestions))
        if next_index is None:
            return 'break'
        listbox.selection_clear(0, tk.END)
        listbox.selection_set(next_index)
        listbox.activate(next_index)
        listbox.see(next_index)
        self._dashboard_hover_preview_active = False
        self._hovered_suggestion_index = None
        self._apply_dashboard_suggestion(self._suggestions[next_index])
        return 'break'

    def _preview_suggestion_on_hover(self, event):
        if self._suggestion_popup is None or self.current_view != 'dashboard':
            return
        _popup, listbox = self._suggestion_popup
        index = listbox.nearest(event.y)
        if index == self._hovered_suggestion_index:
            return
        self._hovered_suggestion_index = index
        listbox.selection_clear(0, tk.END)
        listbox.selection_set(index)
        listbox.activate(index)
        listbox.see(index)
        suggestion = self._suggestions[index]
        if suggestion.get('kind') not in {'project', 'period'}:
            self._restore_dashboard_hover_preview()
            return
        if self.current_view_instance.preview_global_search_suggestion(suggestion):
            self._dashboard_hover_preview_active = True

    def _restore_dashboard_hover_preview(self, _event=None):
        if not getattr(self, '_dashboard_hover_preview_active', False):
            return
        self._dashboard_hover_preview_active = False
        self._hovered_suggestion_index = None
        if self.current_view == 'dashboard' and self.current_view_instance is not None:
            self.current_view_instance.refresh()

    def _apply_dashboard_suggestion(self, suggestion):
        """Preview a keyboard-highlighted dashboard suggestion immediately."""
        if suggestion.get('kind') not in {'project', 'period'}:
            return
        if self.current_view != 'dashboard' or self.current_view_instance is None:
            return
        if self._search_after_id is not None:
            self.root.after_cancel(self._search_after_id)
            self._search_after_id = None
        self.current_view_instance.apply_global_search_suggestion(suggestion)

    def _close_suggestions_to_search(self, _event=None):
        self._hide_suggestions()
        self.root.after_idle(self._restore_search_entry_focus)
        return 'break'

    def _restore_search_entry_focus(self):
        if not self.search_entry.winfo_exists():
            return
        self.search_entry.focus_force()
        self.search_entry.selection_clear()
        self.search_entry.icursor(tk.END)

    def _select_suggestion(self, event=None):
        if self._suggestion_popup is None:
            return 'break'
        _popup, listbox = self._suggestion_popup
        if event is not None and getattr(event, 'type', None) == tk.EventType.ButtonPress:
            selected_index = listbox.nearest(event.y)
        else:
            selected = listbox.curselection()
            selected_index = selected[0] if selected else None
        if selected_index is None:
            return 'break'
        suggestion = self._suggestions[selected_index]
        self._hide_suggestions()
        if self._search_after_id is not None:
            self.root.after_cancel(self._search_after_id)
            self._search_after_id = None
        self._suppress_suggestions = True
        self.search_var.set(suggestion['search_text'])
        self._suppress_suggestions = False
        self._navigate_search_suggestion(suggestion)
        self._hide_suggestions()
        self.root.after_idle(self._restore_search_entry_focus)
        return 'break'

    def _navigate_search_suggestion(self, suggestion):
        """Route a selected global result to its owning page and stable target."""
        kind = suggestion.get('kind')
        if kind in {'project', 'period'}:
            if self.current_view != 'dashboard':
                self.switch_view('dashboard')
            if self.current_view_instance is not None:
                self.current_view_instance.apply_global_search_suggestion(suggestion)
            return
        if kind == 'help':
            self.switch_view('help')
            self.current_view_instance.locate_search_entry(suggestion, suggestion.get('search_text', ''))
            return
        if kind == 'settings':
            self.switch_view('settings')
            target = self.current_view_instance.locate_search_entry(suggestion, suggestion.get('search_text', ''))
            if target is not None:
                self.root.after_idle(lambda widget=target: self._scroll_to_search_target(widget))

    def _scroll_to_search_target(self, widget):
        if not widget.winfo_exists():
            return
        self._sync_content_size()
        content_height = max(self.content_body.winfo_height(), 1)
        viewport_height = max(self.content_canvas.winfo_height(), 1)
        maximum = max(content_height - viewport_height, 1)
        offset = max(widget.winfo_y() - 12, 0)
        self.content_canvas.yview_moveto(min(offset / maximum, 1))

    def run(self):
        try:
            self.root.mainloop()
        finally:
            self.tray.stop()
