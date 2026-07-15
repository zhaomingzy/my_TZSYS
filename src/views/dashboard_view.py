import tkinter as tk
from tkinter import messagebox, ttk

from src.models.db_manager import db
from src.services.dashboard_service import (
    PERFORMANCE_STATUS_LABELS,
    SETTLEMENT_STATUS_LABELS,
    get_dashboard_data,
)
from src.views.ui_theme import COLORS


def format_money(value):
    return f'¥{float(value or 0):,.2f}'


def format_metric_money(value):
    amount = float(value or 0)
    if abs(amount) >= 100_000_000:
        return f'¥{amount / 100_000_000:,.2f}亿'
    if abs(amount) >= 10_000:
        return f'¥{amount / 10_000:,.2f}万'
    return format_money(amount)


class DonutChart(ttk.Frame):
    """Responsive donut chart with a readable legend and centre total."""

    def __init__(self, parent, colors):
        super().__init__(parent, style='Surface.TFrame')
        self.colors = colors
        self.rows = []
        self.canvas = tk.Canvas(
            self,
            height=190,
            background=COLORS['surface'],
            highlightthickness=0,
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Configure>', lambda _event: self.draw())

    def set_rows(self, rows):
        self.rows = list(rows)
        self.draw()

    def draw(self):
        self.canvas.delete('all')
        width = max(self.canvas.winfo_width(), 260)
        height = max(self.canvas.winfo_height(), 190)
        total = sum(max(float(row.get('count', 0) or 0), 0) for row in self.rows)
        if not self.rows or total == 0:
            self.canvas.create_text(
                width / 2, height / 2, text='暂无数据', fill=COLORS['muted'], font=('Segoe UI', 10)
            )
            return

        diameter = min(126, height - 26, max(84, width * 0.43))
        left = 14
        top = max(10, (height - diameter) / 2)
        center_x = left + diameter / 2
        center_y = top + diameter / 2
        start = 90
        for index, row in enumerate(self.rows):
            value = max(float(row.get('count', 0) or 0), 0)
            extent = -360 * value / total
            color = self.colors[index % len(self.colors)]
            self.canvas.create_arc(
                left, top, left + diameter, top + diameter,
                start=start, extent=extent, style=tk.ARC, outline=color, width=18,
            )
            start += extent

        self.canvas.create_text(
            center_x, center_y - 10, text=str(int(total)), fill=COLORS['text'],
            font=('Segoe UI Semibold', 19),
        )
        self.canvas.create_text(
            center_x, center_y + 13, text='合同总数', fill=COLORS['muted'], font=('Segoe UI', 9),
        )

        legend_x = left + diameter + 22
        row_height = min(34, max(27, (height - 22) // len(self.rows)))
        legend_top = max(12, (height - row_height * len(self.rows)) / 2)
        for index, row in enumerate(self.rows):
            y = legend_top + index * row_height
            color = self.colors[index % len(self.colors)]
            count = int(row.get('count', 0) or 0)
            percent = count / total * 100
            self.canvas.create_oval(legend_x, y + 5, legend_x + 10, y + 15, fill=color, outline='')
            self.canvas.create_text(
                legend_x + 17,
                y + 10,
                text=row['label'],
                anchor='w',
                fill=COLORS['text'],
                font=('Segoe UI', 9),
            )
            self.canvas.create_text(
                width - 14,
                y + 10,
                text=f'{count} · {percent:.0f}%',
                anchor='e',
                fill=COLORS['muted'],
                font=('Segoe UI', 9),
            )


class ProgressGaugeChart(ttk.Frame):
    """A payment-progress gauge with directly labelled financial milestones."""

    def __init__(self, parent):
        super().__init__(parent, style='Surface.TFrame')
        self.rows = []
        self.canvas = tk.Canvas(
            self, height=190, background=COLORS['surface'], highlightthickness=0,
        )
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Configure>', lambda _event: self.draw())

    def set_rows(self, rows):
        self.rows = list(rows)
        self.draw()

    def draw(self):
        self.canvas.delete('all')
        width = max(self.canvas.winfo_width(), 260)
        height = max(self.canvas.winfo_height(), 190)
        if not self.rows:
            self.canvas.create_text(
                width / 2, height / 2, text='暂无数据', fill=COLORS['muted'], font=('Segoe UI', 10)
            )
            return

        paid_row = next((row for row in self.rows if row['key'] == 'paid_amount'), self.rows[-1])
        paid_ratio = min(max(float(paid_row.get('ratio', 0) or 0), 0), 1)
        gauge_size = min(126, height - 22, max(88, width * 0.43))
        left = 14
        top = max(12, (height - gauge_size) / 2 - 6)
        self.canvas.create_arc(
            left, top, left + gauge_size, top + gauge_size,
            start=180, extent=180, style=tk.ARC, outline='#E5E5EA', width=15,
        )
        self.canvas.create_arc(
            left, top, left + gauge_size, top + gauge_size,
            start=180, extent=180 * paid_ratio, style=tk.ARC,
            outline=COLORS['primary'], width=15,
        )
        center_x = left + gauge_size / 2
        center_y = top + gauge_size * 0.68
        self.canvas.create_text(
            center_x, center_y - 5, text=f'{paid_ratio * 100:.1f}%', fill=COLORS['text'],
            font=('Segoe UI Semibold', 18),
        )
        self.canvas.create_text(
            center_x, center_y + 17, text='付款完成度', fill=COLORS['muted'], font=('Segoe UI', 9),
        )

        bar_left = left + gauge_size + 22
        bar_right = width - 18
        bar_width = max(bar_right - bar_left, 62)
        row_height = min(44, max(36, (height - 18) // len(self.rows)))
        top = max(8, (height - row_height * len(self.rows)) / 2)
        colors = (COLORS['accent'], '#34C759', '#FF9500')
        for index, row in enumerate(self.rows):
            y = top + index * row_height
            ratio = min(max(float(row.get('ratio', 0) or 0), 0), 1)
            self.canvas.create_text(
                bar_left, y + 3, text=row['label'], anchor='w', fill=COLORS['text'], font=('Segoe UI', 9),
            )
            self.canvas.create_text(
                bar_right, y + 3, text=f'{ratio * 100:.1f}%', anchor='e',
                fill=COLORS['muted'], font=('Segoe UI Semibold', 9),
            )
            self.canvas.create_rectangle(bar_left, y + 17, bar_right, y + 25, fill='#E5E5EA', outline='')
            self.canvas.create_rectangle(
                bar_left, y + 17, bar_left + bar_width * ratio, y + 25,
                fill=colors[index % len(colors)], outline='',
            )


class AmountComparisonChart(ttk.Frame):
    """Grouped amount columns with labels and a zero-safe empty state."""

    def __init__(self, parent):
        super().__init__(parent, style='Surface.TFrame')
        self.rows = []
        self.canvas = tk.Canvas(self, height=220, background=COLORS['surface'], highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Configure>', lambda _event: self.draw())

    def set_rows(self, rows):
        self.rows = list(rows)
        self.draw()

    def draw(self):
        self.canvas.delete('all')
        width = max(self.canvas.winfo_width(), 520)
        height = max(self.canvas.winfo_height(), 220)
        if not self.rows:
            self.canvas.create_text(width / 2, height / 2, text='暂无数据', fill=COLORS['muted'], font=('Segoe UI', 10))
            return
        left, right, top, bottom = 52, 24, 24, 46
        plot_width = max(width - left - right, 120)
        plot_height = max(height - top - bottom, 80)
        maximum = max((float(row.get('amount', 0) or 0) for row in self.rows), default=0)
        baseline = top + plot_height
        self.canvas.create_line(left, baseline, width - right, baseline, fill=COLORS['border'])
        if maximum <= 0:
            self.canvas.create_text(width / 2, baseline - plot_height / 2, text='暂无金额数据', fill=COLORS['muted'], font=('Segoe UI', 10))
            return
        colors = (COLORS['primary'], '#AF52DE', '#34C759', '#FF9500')
        slot = plot_width / len(self.rows)
        bar_width = min(72, max(26, slot * 0.42))
        for index, row in enumerate(self.rows):
            amount = max(float(row.get('amount', 0) or 0), 0)
            bar_height = plot_height * amount / maximum
            center = left + slot * (index + 0.5)
            x1 = center - bar_width / 2
            y1 = baseline - bar_height
            self.canvas.create_rectangle(x1, y1, center + bar_width / 2, baseline, fill=colors[index % len(colors)], outline='')
            self.canvas.create_text(center, max(top + 8, y1 - 10), text=format_metric_money(amount), fill=COLORS['text'], font=('Segoe UI Semibold', 9))
            self.canvas.create_text(center, baseline + 18, text=row['label'], fill=COLORS['text'], font=('Segoe UI', 9))


class MultiSelectDropdown(ttk.Frame):
    """Compact button that opens a multi-select checklist popup."""

    def __init__(self, parent, all_label, width=16, on_confirm=None):
        super().__init__(parent, style='Surface.TFrame')
        self.all_label = all_label
        self.options = []
        self.selected = []
        self.on_confirm = on_confirm
        self.text_var = tk.StringVar(value=all_label)
        self.button = ttk.Button(self, textvariable=self.text_var, command=self._open_popup, width=width)
        self.button.pack()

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

    def _update_text(self):
        if not self.selected:
            self.text_var.set(self.all_label)
        elif len(self.selected) == 1:
            self.text_var.set(self.selected[0])
        else:
            self.text_var.set(f'已选择 {len(self.selected)} 项')

    def _open_popup(self):
        popup = tk.Toplevel(self)
        popup.title(self.all_label)
        popup.transient(self.winfo_toplevel())
        popup.resizable(False, False)
        popup.grab_set()

        body = ttk.Frame(popup, padding=10)
        body.pack(fill=tk.BOTH, expand=True)
        checklist = ttk.Frame(body, style='Surface.TFrame')
        checklist.pack(fill=tk.BOTH, expand=True)
        canvas = tk.Canvas(
            checklist, width=280, height=min(max(len(self.options), 4), 10) * 30,
            background=COLORS['surface'], highlightthickness=0,
        )
        scrollbar = ttk.Scrollbar(checklist, orient=tk.VERTICAL, command=canvas.yview)
        options_frame = ttk.Frame(canvas, style='Surface.TFrame')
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
            row = ttk.Frame(options_frame, style='Surface.TFrame')
            row.pack(fill=tk.X, anchor='w', padx=4, pady=2)
            mark = tk.Canvas(
                row, width=18, height=18, background=COLORS['surface'],
                highlightthickness=0, cursor='hand2',
            )
            mark.pack(side=tk.LEFT, padx=(0, 6))
            label = ttk.Label(row, text=option, style='Surface.TLabel', cursor='hand2')
            label.pack(side=tk.LEFT, fill=tk.X, expand=True)
            mark_widgets[option] = mark

            def draw_mark(name=option):
                canvas_widget = mark_widgets[name]
                canvas_widget.delete('all')
                if check_vars[name].get():
                    canvas_widget.create_rectangle(
                        2, 2, 16, 16, fill=COLORS['primary'], outline=COLORS['primary'],
                    )
                    canvas_widget.create_line(
                        5, 9, 8, 13, 14, 6, fill='white', width=2,
                        capstyle=tk.ROUND, joinstyle=tk.ROUND,
                    )
                else:
                    canvas_widget.create_rectangle(
                        2, 2, 16, 16, fill=COLORS['surface'], outline=COLORS['border'],
                    )

            def toggle(_event=None, name=option):
                check_vars[name].set(not check_vars[name].get())
                draw_mark(name)

            mark.bind('<Button-1>', toggle)
            label.bind('<Button-1>', toggle)
            draw_mark()

        actions = ttk.Frame(body, style='Surface.TFrame')
        actions.pack(fill=tk.X, pady=(8, 0))
        def set_all(value):
            for option, check_var in check_vars.items():
                check_var.set(value)
                mark_widgets[option].delete('all')
                if value:
                    mark_widgets[option].create_rectangle(
                        2, 2, 16, 16, fill=COLORS['primary'], outline=COLORS['primary'],
                    )
                    mark_widgets[option].create_line(
                        5, 9, 8, 13, 14, 6, fill='white', width=2,
                        capstyle=tk.ROUND, joinstyle=tk.ROUND,
                    )
                else:
                    mark_widgets[option].create_rectangle(
                        2, 2, 16, 16, fill=COLORS['surface'], outline=COLORS['border'],
                    )

        ttk.Button(
            actions, text='全选',
            command=lambda: set_all(True),
        ).pack(side=tk.LEFT)
        ttk.Button(
            actions, text='清空',
            command=lambda: set_all(False),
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

        ttk.Button(actions, text='取消', command=cancel).pack(side=tk.RIGHT)
        ttk.Button(actions, text='确定', command=confirm, style='Primary.TButton').pack(side=tk.RIGHT, padx=(4, 0))
        popup.protocol('WM_DELETE_WINDOW', cancel)


class DashboardView:
    def __init__(self, parent):
        self.parent = parent
        self.metric_values = {}
        self.global_project_period_keyword = ''
        self._setup_ui()
        self.load_filter_options()
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=(0, 0, 0, 4))
        main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)

        filters = ttk.Frame(main, style='Surface.TFrame', padding=(12, 10))
        filters.grid(row=0, column=0, sticky='ew')
        ttk.Label(filters, text='统计口径', style='Surface.TLabel').pack(side=tk.LEFT)
        self.statistics_scope_var = tk.StringVar(value='项目分期口径')
        self.statistics_scope_combo = ttk.Combobox(
            filters,
            textvariable=self.statistics_scope_var,
            values=('合同口径', '项目分期口径'),
            state='readonly',
            width=14,
        )
        self.statistics_scope_combo.pack(side=tk.LEFT, padx=(4, 12))
        self.statistics_scope_combo.bind('<<ComboboxSelected>>', self._on_statistics_scope_selected)
        ttk.Label(filters, text='项目名称', style='Surface.TLabel').pack(side=tk.LEFT)
        self.project_filter = MultiSelectDropdown(
            filters, '全部项目名称', width=18, on_confirm=self._on_project_selected,
        )
        self.project_filter.pack(side=tk.LEFT, padx=(6, 14))

        ttk.Label(filters, text='分期名称', style='Surface.TLabel').pack(side=tk.LEFT)
        self.period_filter = MultiSelectDropdown(filters, '全部分期名称', width=14)
        self.period_filter.pack(side=tk.LEFT, padx=(6, 14))

        ttk.Label(filters, text='履约状态', style='Surface.TLabel').pack(side=tk.LEFT)
        self.performance_filter = MultiSelectDropdown(filters, '全部履约状态', width=14)
        self.performance_filter.pack(side=tk.LEFT, padx=(6, 14))

        ttk.Label(filters, text='结算状态', style='Surface.TLabel').pack(side=tk.LEFT)
        self.settlement_filter = MultiSelectDropdown(filters, '全部结算状态', width=14)
        self.settlement_filter.pack(side=tk.LEFT, padx=(6, 14))
        ttk.Button(filters, text='查询', command=self.refresh, style='Primary.TButton').pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(filters, text='重置', command=self.reset_filters).pack(side=tk.LEFT, padx=4)
        ttk.Button(filters, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=4)

        metrics = ttk.Frame(main)
        metrics.grid(row=1, column=0, sticky='ew', pady=(10, 0))
        metric_defs = (
            ('contract_count', '合同数量'),
            ('settled_contract_count', '已结算合同数量'),
            ('contract_amount_origin', '原始合同金额'),
            ('contract_amount_dynamic', '动态合同金额'),
            ('change_amount', '变更签证金额'),
            ('settlement_amount', '结算金额'),
            ('output_amount_confirmed', '确认产值'),
            ('paid_amount', '已付款金额'),
        )
        for column in range(len(metric_defs)):
            metrics.columnconfigure(column, weight=1, uniform='dashboard_metric')
        for column, (key, title) in enumerate(metric_defs):
            card = ttk.Frame(metrics, style='Metric.TFrame', padding=(12, 9))
            card.grid(
                row=0,
                column=column,
                sticky='nsew',
                padx=(0 if column == 0 else 4, 0 if column == len(metric_defs) - 1 else 4),
            )
            ttk.Label(card, text=title, style='MetricTitle.TLabel').pack(anchor='w')
            value_var = tk.StringVar(value='0')
            ttk.Label(card, textvariable=value_var, style='MetricValue.TLabel').pack(anchor='w', pady=(4, 0))
            self.metric_values[key] = value_var

        charts = ttk.Frame(main)
        charts.grid(row=2, column=0, sticky='nsew', pady=(10, 0))
        for column in range(3):
            charts.columnconfigure(column, weight=1, uniform='dashboard_chart')
        charts.rowconfigure(0, weight=1)
        performance_frame = ttk.LabelFrame(charts, text='履约状态分布', padding=8)
        performance_frame.grid(row=0, column=0, sticky='nsew', padx=(0, 5))
        self.performance_chart = DonutChart(
            performance_frame,
            (COLORS['primary'], '#34C759', '#FF9500', '#AF52DE'),
        )
        self.performance_chart.pack(fill=tk.BOTH, expand=True)
        settlement_frame = ttk.LabelFrame(charts, text='结算状态分布', padding=8)
        settlement_frame.grid(row=0, column=1, sticky='nsew', padx=5)
        self.settlement_chart = DonutChart(
            settlement_frame,
            (COLORS['muted'], '#FF9500', '#34C759'),
        )
        self.settlement_chart.pack(fill=tk.BOTH, expand=True)
        progress_frame = ttk.LabelFrame(charts, text='金额进度', padding=8)
        progress_frame.grid(row=0, column=2, sticky='nsew', padx=(5, 0))
        self.progress_chart = ProgressGaugeChart(progress_frame)
        self.progress_chart.pack(fill=tk.BOTH, expand=True)
        amount_frame = ttk.LabelFrame(charts, text='合同金额对比', padding=8)
        amount_frame.grid(row=1, column=0, columnspan=3, sticky='nsew', pady=(10, 0))
        self.amount_chart = AmountComparisonChart(amount_frame)
        self.amount_chart.pack(fill=tk.BOTH, expand=True)
        charts.rowconfigure(1, weight=1)

    def load_filter_options(self):
        self.project_filter.set_options(db.get_project_names())
        self._load_period_options()

        self.performance_filter.set_options(PERFORMANCE_STATUS_LABELS.values())
        self.settlement_filter.set_options(SETTLEMENT_STATUS_LABELS.values())
        self._update_period_filter_state()

    def _on_statistics_scope_selected(self, _event=None):
        self._update_period_filter_state()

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

    def reset_filters(self):
        self.statistics_scope_var.set('项目分期口径')
        self.project_filter.clear()
        self._update_period_filter_state()
        self.performance_filter.clear()
        self.settlement_filter.clear()
        self.refresh()

    def refresh(self):
        try:
            data = get_dashboard_data(
                project_name=self.project_filter.get_selected() or None,
                period_name=self.period_filter.get_selected() or None,
                performance_status=self._status_values(self.performance_filter, PERFORMANCE_STATUS_LABELS),
                settlement_status=self._status_values(self.settlement_filter, SETTLEMENT_STATUS_LABELS),
                statistics_scope='contract' if self.statistics_scope_var.get() == '合同口径' else 'project_period',
                project_period_keyword=self.global_project_period_keyword,
            )
        except Exception as exc:
            messagebox.showerror('看板刷新失败', str(exc))
            return
        self._render(data)

    def set_global_search_keyword(self, keyword):
        """Refresh dashboard data for the project or period keyword in the app toolbar."""
        self.global_project_period_keyword = str(keyword or '').strip()
        self.refresh()

    @staticmethod
    def _status_values(filter_widget, labels):
        reverse = {label: value for value, label in labels.items()}
        values = [reverse[label] for label in filter_widget.get_selected() if label in reverse]
        return values or None

    def _render(self, data):
        metrics = data['metrics']
        self.metric_values['contract_count'].set(str(metrics['contract_count']))
        self.metric_values['settled_contract_count'].set(str(metrics['settled_contract_count']))
        for key in (
            'contract_amount_origin', 'contract_amount_dynamic', 'settlement_amount',
            'change_amount', 'output_amount_confirmed', 'paid_amount',
        ):
            self.metric_values[key].set(format_metric_money(metrics[key]))

        self.performance_chart.set_rows(data['performance_distribution'])
        self.settlement_chart.set_rows(data['settlement_distribution'])
        self.progress_chart.set_rows(data['progress'])
        self.amount_chart.set_rows(data['amount_comparison'])
