import tkinter as tk
from tkinter import messagebox, ttk

import ttkbootstrap as ttkb

from src.models.db_manager import COST_CATEGORIES, db
from src.services.dashboard_service import (
    PERFORMANCE_STATUS_LABELS,
    SETTLEMENT_STATUS_LABELS,
    get_dashboard_data,
)
from src.views.dashboard_html import build_dashboard_html
from src.views.ui_theme import COLORS

try:
    from tkinterweb import HtmlFrame
except ImportError:
    HtmlFrame = None


def get_dashboard_palette():
    """Return the active ttkbootstrap colors in renderer-friendly form."""
    style = ttkb.Style.get_instance() or ttkb.Style(theme='cosmo')
    colors = style.colors
    return {
        'primary': colors.primary,
        'secondary': colors.secondary,
        'success': colors.success,
        'info': colors.info,
        'warning': colors.warning,
        'danger': colors.danger,
        'light': colors.light,
        'dark': colors.dark,
        'bg': colors.bg,
        'fg': colors.fg,
        'border': colors.border,
        'inputbg': colors.inputbg,
    }


def dashboard_button(parent, *, bootstyle, **kwargs):
    """Create a semantic button protected from the global action restyler."""
    button = ttkb.Button(parent, bootstyle=bootstyle, **kwargs)
    button._preserve_action_style = True
    return button


def dashboard_filter_field(parent, label, row, column, *, rowspan=1):
    """Create one consistently aligned label-and-control group in the filter grid."""
    field = ttkb.Frame(parent, bootstyle='light')
    field.grid(
        row=row,
        column=column,
        rowspan=rowspan,
        sticky='nsew' if rowspan > 1 else 'ew',
        padx=6,
        pady=(0, 8) if row == 0 and rowspan == 1 else 0,
    )
    ttkb.Label(field, text=label, bootstyle='secondary').pack(anchor='w', pady=(0, 3))
    return field


class MultiSelectDropdown(ttkb.Frame):
    """Compact button that opens a multi-select checklist popup."""

    def __init__(self, parent, all_label, width=16, on_confirm=None):
        super().__init__(parent, bootstyle='light')
        self.all_label = all_label
        self.options = []
        self.selected = []
        self.on_confirm = on_confirm
        self.text_var = tk.StringVar()
        self.button = dashboard_button(
            self,
            textvariable=self.text_var,
            command=self._open_popup,
            width=width,
            bootstyle='primary-outline',
        )
        self.button.pack(fill=tk.X, expand=True)
        self._update_text()

    def set_options(self, options, selected=None):
        self.options = list(dict.fromkeys(str(option) for option in options if str(option)))
        allowed = set(self.options)
        self.selected = [value for value in (selected or []) if value in allowed]
        self._update_text()

    def get_selected(self):
        return list(self.selected)

    def clear(self):
        self.selected = []
        self._update_text()

    def set_enabled(self, enabled):
        self.button.configure(state=tk.NORMAL if enabled else tk.DISABLED)

    @staticmethod
    def _popup_position(anchor_x, anchor_y, anchor_height, popup_width, popup_height, screen_width, screen_height):
        """Place a checklist below its triggering field, keeping it on-screen."""
        x = min(max(anchor_x, 0), max(screen_width - popup_width, 0))
        below_y = anchor_y + anchor_height + 2
        if below_y + popup_height > screen_height:
            below_y = max(anchor_y - popup_height - 2, 0)
        return int(x), int(below_y)

    def _place_popup_below_field(self, popup):
        popup.update_idletasks()
        x, y = self._popup_position(
            self.button.winfo_rootx(),
            self.button.winfo_rooty(),
            self.button.winfo_height(),
            popup.winfo_reqwidth(),
            popup.winfo_reqheight(),
            popup.winfo_screenwidth(),
            popup.winfo_screenheight(),
        )
        popup.geometry(f'+{x}+{y}')

    def _update_text(self):
        if not self.selected:
            text = self.all_label
        elif len(self.selected) == 1:
            text = self.selected[0]
        else:
            text = f'已选择 {len(self.selected)} 项'
        self.text_var.set(f'{text}  ▾')

    def _open_popup(self):
        palette = get_dashboard_palette()
        popup = tk.Toplevel(self)
        popup.title(self.all_label)
        popup.transient(self.winfo_toplevel())
        popup.resizable(False, False)
        popup.grab_set()

        body = ttkb.Frame(popup, padding=12, bootstyle='light')
        body.pack(fill=tk.BOTH, expand=True)
        checklist = ttkb.Frame(body, bootstyle='light')
        checklist.pack(fill=tk.BOTH, expand=True)
        canvas = tk.Canvas(
            checklist, width=280, height=min(max(len(self.options), 4), 10) * 30,
            background=palette['bg'], highlightthickness=0,
        )
        scrollbar = ttkb.Scrollbar(checklist, orient=tk.VERTICAL, command=canvas.yview, bootstyle='primary-round')
        options_frame = ttkb.Frame(canvas, bootstyle='light')
        canvas_window = canvas.create_window((0, 0), window=options_frame, anchor='nw')
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        options_frame.bind(
            '<Configure>', lambda _event: canvas.configure(scrollregion=canvas.bbox('all')),
        )
        canvas.bind(
            '<Configure>', lambda event: canvas.itemconfigure(canvas_window, width=event.width),
        )

        check_vars = {}
        mark_widgets = {}
        for option in self.options:
            check_var = tk.BooleanVar(value=option in self.selected)
            check_vars[option] = check_var
            row = ttkb.Frame(options_frame, bootstyle='light')
            row.pack(fill=tk.X, anchor='w', padx=4, pady=2)
            mark = tk.Canvas(
                row, width=18, height=18, background=palette['bg'],
                highlightthickness=0, cursor='hand2',
            )
            mark.pack(side=tk.LEFT, padx=(0, 6))
            label = ttkb.Label(row, text=option, bootstyle='dark', cursor='hand2')
            label.pack(side=tk.LEFT, fill=tk.X, expand=True)
            mark_widgets[option] = mark

            def draw_mark(name=option):
                canvas_widget = mark_widgets[name]
                canvas_widget.delete('all')
                if check_vars[name].get():
                    canvas_widget.create_rectangle(
                        2, 2, 16, 16, fill=palette['primary'], outline=palette['primary'],
                    )
                    canvas_widget.create_line(
                        5, 9, 8, 13, 14, 6, fill='white', width=2,
                        capstyle=tk.ROUND, joinstyle=tk.ROUND,
                    )
                else:
                    canvas_widget.create_rectangle(
                        2, 2, 16, 16, fill=palette['bg'], outline=palette['border'],
                    )

            def toggle(_event=None, name=option):
                check_vars[name].set(not check_vars[name].get())
                draw_mark(name)

            mark.bind('<Button-1>', toggle)
            label.bind('<Button-1>', toggle)
            draw_mark()

        actions = ttkb.Frame(body, bootstyle='light')
        actions.pack(fill=tk.X, pady=(8, 0))
        def set_all(value):
            for option, check_var in check_vars.items():
                check_var.set(value)
                mark_widgets[option].delete('all')
                if value:
                    mark_widgets[option].create_rectangle(
                        2, 2, 16, 16, fill=palette['primary'], outline=palette['primary'],
                    )
                    mark_widgets[option].create_line(
                        5, 9, 8, 13, 14, 6, fill='white', width=2,
                        capstyle=tk.ROUND, joinstyle=tk.ROUND,
                    )
                else:
                    mark_widgets[option].create_rectangle(
                        2, 2, 16, 16, fill=palette['bg'], outline=palette['border'],
                    )

        dashboard_button(
            actions, text='全选', command=lambda: set_all(True), bootstyle='primary-outline',
        ).pack(side=tk.LEFT)
        dashboard_button(
            actions, text='清空', command=lambda: set_all(False), bootstyle='secondary-outline',
        ).pack(side=tk.LEFT, padx=4)

        def confirm():
            self.selected = [option for option in self.options if check_vars[option].get()]
            self._update_text()
            popup.grab_release()
            popup.destroy()
            if self.on_confirm:
                self.on_confirm(self.get_selected())

        def cancel():
            popup.grab_release()
            popup.destroy()

        dashboard_button(actions, text='取消', command=cancel, bootstyle='secondary-outline').pack(side=tk.RIGHT)
        dashboard_button(actions, text='确定', command=confirm, bootstyle='primary').pack(side=tk.RIGHT, padx=(4, 0))
        popup.protocol('WM_DELETE_WINDOW', cancel)
        self._place_popup_below_field(popup)


class DashboardView:
    def __init__(self, parent):
        self.parent = parent
        self.metric_values = {}
        self.global_project_period_keyword = ''
        # The view is created inside a canvas-backed viewport.  Rendering HTML
        # before that viewport receives its final size makes Tkhtml reflow once
        # more when the canvas is resized, which is visible as a brief shake.
        self._is_active = False
        self._setup_ui()
        self.load_filter_options()

    def activate(self):
        """Render once after MainWindow has sized the viewport."""
        if self._is_active:
            return
        self._is_active = True
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=(0, 0, 0, 4))
        main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)

        filters = ttkb.Labelframe(
            main,
            text='筛选条件',
            bootstyle='primary',
            padding=(14, 10),
        )
        filters.grid(row=0, column=0, sticky='ew')

        self.filter_grid = ttkb.Frame(filters, bootstyle='light')
        self.filter_grid.pack(fill=tk.X, expand=True)
        filter_grid = self.filter_grid
        # Use content-oriented columns instead of equal thirds: project and
        # period names receive more room, while status and action fields stay compact.
        filter_grid.columnconfigure(0, weight=1, minsize=150)
        filter_grid.columnconfigure(1, weight=2, minsize=210)
        filter_grid.columnconfigure(2, weight=2, minsize=210)
        filter_grid.columnconfigure(3, weight=1, minsize=166)
        filter_grid.rowconfigure(0, weight=1)
        filter_grid.rowconfigure(1, weight=1)

        scope_field = dashboard_filter_field(filter_grid, '统计口径', 0, 0)
        self.statistics_scope_var = tk.StringVar(value='项目分期口径')
        self.statistics_scope_combo = ttkb.Combobox(
            scope_field,
            textvariable=self.statistics_scope_var,
            values=('合同口径', '项目分期口径'),
            state='readonly',
            width=18,
            bootstyle='primary',
        )
        self.statistics_scope_combo.pack(fill=tk.X, expand=True)
        self.statistics_scope_combo.bind('<<ComboboxSelected>>', self._on_statistics_scope_selected)

        project_field = dashboard_filter_field(filter_grid, '项目名称', 0, 1)
        self.project_filter = MultiSelectDropdown(
            project_field, '全部项目名称', width=18, on_confirm=self._on_project_selected,
        )
        self.project_filter.pack(fill=tk.X, expand=True)

        period_field = dashboard_filter_field(filter_grid, '分期名称', 0, 2)
        self.period_filter = MultiSelectDropdown(
            period_field, '全部分期名称', width=18, on_confirm=self._on_filter_selected,
        )
        self.period_filter.pack(fill=tk.X, expand=True)

        performance_field = dashboard_filter_field(filter_grid, '履约状态', 1, 0)
        self.performance_filter = MultiSelectDropdown(
            performance_field, '全部履约状态', width=18, on_confirm=self._on_filter_selected,
        )
        self.performance_filter.pack(fill=tk.X, expand=True)

        settlement_field = dashboard_filter_field(filter_grid, '结算状态', 1, 1)
        self.settlement_filter = MultiSelectDropdown(
            settlement_field, '全部结算状态', width=18, on_confirm=self._on_filter_selected,
        )
        self.settlement_filter.pack(fill=tk.X, expand=True)

        cost_field = dashboard_filter_field(filter_grid, '成本科目归属', 1, 2)
        self.cost_category_filter = MultiSelectDropdown(
            cost_field, '全部成本科目', width=18, on_confirm=self._on_filter_selected,
        )
        self.cost_category_filter.pack(fill=tk.X, expand=True)

        actions_field = dashboard_filter_field(filter_grid, '操作', 0, 3)
        actions = ttkb.Frame(actions_field, bootstyle='light')
        actions.pack(fill=tk.X, expand=True)
        self.refresh_button = dashboard_button(actions, text='刷新', command=self.refresh, bootstyle='primary')
        self.refresh_button.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))
        self.reset_button = dashboard_button(actions, text='重置', command=self.reset_filters, bootstyle='secondary-outline')
        self.reset_button.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(4, 0))

        display = ttk.Frame(main)
        display.grid(row=1, column=0, sticky='nsew', pady=(10, 0))
        display.columnconfigure(0, weight=1)
        display.rowconfigure(0, weight=1)
        self.html_frame = None
        self.html_error_var = tk.StringVar()
        if HtmlFrame is None:
            self.html_error_var.set('HTML 看板组件未安装，请安装 requirements.txt 中的 tkinterweb 后重启。')
            ttk.Label(display, textvariable=self.html_error_var, foreground=COLORS['danger']).grid(
                row=0, column=0, sticky='nsew', padx=12, pady=12,
            )
        else:
            try:
                self.html_frame = HtmlFrame(
                    display,
                    messages_enabled=False,
                    horizontal_scrollbar=False,
                    vertical_scrollbar=True,
                    javascript_enabled=False,
                    threading_enabled=False,
                )
                self.html_frame.grid(row=0, column=0, sticky='nsew')
            except Exception as exc:
                self.html_error_var.set(f'HTML 看板初始化失败：{exc}')
                ttk.Label(display, textvariable=self.html_error_var, foreground=COLORS['danger']).grid(
                    row=0, column=0, sticky='nsew', padx=12, pady=12,
                )

    def load_filter_options(self):
        self.project_filter.set_options(db.get_project_names())
        self._load_period_options()

        self.performance_filter.set_options(PERFORMANCE_STATUS_LABELS.values())
        self.settlement_filter.set_options(SETTLEMENT_STATUS_LABELS.values())
        self.cost_category_filter.set_options(COST_CATEGORIES)
        self._update_period_filter_state()

    def _on_statistics_scope_selected(self, _event=None):
        self._update_period_filter_state()
        self.refresh()

    def _update_period_filter_state(self):
        enabled = self.statistics_scope_var.get() != '合同口径'
        if not enabled:
            self.period_filter.clear()
        else:
            self._load_period_options()
        self.period_filter.set_enabled(enabled)

    def _load_period_options(self):
        project_names = self.project_filter.get_selected()
        period_names = []
        if project_names:
            for project_name in project_names:
                period_names.extend(
                    row['period_name']
                    for row in db.get_project_periods(
                        include_inactive=True,
                        project_name=project_name,
                    )
                    if row['period_name']
                )
        self.period_filter.set_options(period_names)

    def _on_project_selected(self, _selected):
        self._update_period_filter_state()
        self.refresh()

    def _on_filter_selected(self, _selected):
        """Refresh once after a multi-select popup has been confirmed."""
        self.refresh()

    def reset_filters(self):
        self.statistics_scope_var.set('项目分期口径')
        self.project_filter.clear()
        self._update_period_filter_state()
        self.performance_filter.clear()
        self.settlement_filter.clear()
        self.cost_category_filter.clear()
        self.refresh()

    def refresh(self):
        try:
            data = self._get_dashboard_data()
        except Exception as exc:
            messagebox.showerror('看板刷新失败', str(exc))
            return
        self._render(data)

    def _get_dashboard_data(self, **overrides):
        params = {
            'project_name': self.project_filter.get_selected() or None,
            'period_name': self.period_filter.get_selected() or None,
            'performance_status': self._status_values(self.performance_filter, PERFORMANCE_STATUS_LABELS),
            'settlement_status': self._status_values(self.settlement_filter, SETTLEMENT_STATUS_LABELS),
            'cost_category': self.cost_category_filter.get_selected() or None,
            'statistics_scope': 'contract' if self.statistics_scope_var.get() == '合同口径' else 'project_period',
            'project_period_keyword': self.global_project_period_keyword,
            'refresh_rollups': False,
        }
        params.update(overrides)
        return get_dashboard_data(**params)

    def set_global_search_keyword(self, keyword):
        """Refresh dashboard data for the project or period keyword in the app toolbar."""
        keyword = str(keyword or '').strip()
        if keyword == self.global_project_period_keyword:
            return
        self.global_project_period_keyword = keyword
        # During page construction MainWindow supplies the existing toolbar
        # keyword.  Store it, then let activate() perform the single initial
        # render after the canvas size is stable.
        if self._is_active:
            self.refresh()

    def apply_global_search_suggestion(self, suggestion):
        """Make a selected toolbar suggestion the authoritative dashboard scope."""
        suggestion = suggestion or {}
        project_name = str(suggestion.get('project_name') or '').strip()
        if not project_name:
            return

        # A global suggestion replaces prior project selections rather than
        # combining with them, so its result always has an unambiguous scope.
        self.project_filter.set_options(self.project_filter.options, selected=[project_name])
        self._update_period_filter_state()

        is_period_suggestion = suggestion.get('kind') == 'period'
        period_name = str(suggestion.get('period_name') or '').strip()
        if (
            is_period_suggestion
            and period_name
            and self.statistics_scope_var.get() != '合同口径'
        ):
            self.period_filter.set_options(self.period_filter.options, selected=[period_name])
        else:
            self.period_filter.clear()
        self.global_project_period_keyword = str(suggestion.get('search_text') or project_name).strip()
        self.refresh()

    def preview_global_search_suggestion(self, suggestion):
        """Render a hovered project/period result without changing filters."""
        suggestion = suggestion or {}
        project_name = str(suggestion.get('project_name') or '').strip()
        if suggestion.get('kind') not in {'project', 'period'} or not project_name:
            return False
        period_name = str(suggestion.get('period_name') or '').strip()
        if self.statistics_scope_var.get() == '合同口径':
            period_name = ''
        try:
            data = self._get_dashboard_data(
                project_name=[project_name],
                period_name=[period_name] if period_name else None,
                project_period_keyword=str(suggestion.get('search_text') or project_name).strip(),
            )
        except Exception as exc:
            messagebox.showerror('看板预览失败', str(exc))
            return False
        self._render(data)
        return True

    @staticmethod
    def _status_values(filter_widget, labels):
        reverse = {label: value for value, label in labels.items()}
        values = [reverse[label] for label in filter_widget.get_selected() if label in reverse]
        return values or None

    def _render(self, data):
        if self.html_frame is None:
            if not self.html_error_var.get():
                self.html_error_var.set('HTML 看板不可用，请检查 tkinterweb 安装。')
            return
        try:
            self.html_frame.load_html(build_dashboard_html(data, palette=get_dashboard_palette()))
        except Exception as exc:
            messagebox.showerror('HTML 看板渲染失败', str(exc))
