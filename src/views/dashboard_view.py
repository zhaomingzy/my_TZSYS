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


class DashboardView:
    def __init__(self, parent):
        self.parent = parent
        self.performance_label_to_value = {'全部履约状态': None}
        self.settlement_label_to_value = {'全部结算状态': None}
        self.metric_values = {}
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
        ttk.Combobox(
            filters,
            textvariable=self.statistics_scope_var,
            values=('合同口径', '项目分期口径'),
            state='readonly',
            width=14,
        ).pack(side=tk.LEFT, padx=(4, 12))
        ttk.Label(filters, text='项目名称', style='Surface.TLabel').pack(side=tk.LEFT)
        self.project_var = tk.StringVar(value='全部项目名称')
        self.project_combo = ttk.Combobox(filters, textvariable=self.project_var, state='readonly', width=18)
        self.project_combo.pack(side=tk.LEFT, padx=(6, 14))
        self.project_combo.bind('<<ComboboxSelected>>', self._on_project_selected)

        ttk.Label(filters, text='分期名称', style='Surface.TLabel').pack(side=tk.LEFT)
        self.period_var = tk.StringVar(value='全部分期名称')
        self.period_combo = ttk.Combobox(filters, textvariable=self.period_var, state='readonly', width=14)
        self.period_combo.pack(side=tk.LEFT, padx=(6, 14))

        ttk.Label(filters, text='履约状态', style='Surface.TLabel').pack(side=tk.LEFT)
        self.performance_var = tk.StringVar(value='全部履约状态')
        self.performance_combo = ttk.Combobox(filters, textvariable=self.performance_var, state='readonly', width=14)
        self.performance_combo.pack(side=tk.LEFT, padx=(6, 14))

        ttk.Label(filters, text='结算状态', style='Surface.TLabel').pack(side=tk.LEFT)
        self.settlement_var = tk.StringVar(value='全部结算状态')
        self.settlement_combo = ttk.Combobox(filters, textvariable=self.settlement_var, state='readonly', width=14)
        self.settlement_combo.pack(side=tk.LEFT, padx=(6, 14))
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

    def load_filter_options(self):
        self.project_combo['values'] = ('全部项目名称', *db.get_project_names())
        self._load_period_options()

        for value, label in PERFORMANCE_STATUS_LABELS.items():
            self.performance_label_to_value[label] = value
        self.performance_combo['values'] = tuple(self.performance_label_to_value)
        for value, label in SETTLEMENT_STATUS_LABELS.items():
            self.settlement_label_to_value[label] = value
        self.settlement_combo['values'] = tuple(self.settlement_label_to_value)

    def _load_period_options(self):
        project_name = self.project_var.get()
        period_names = []
        if project_name != '全部项目名称':
            period_names = list(dict.fromkeys(
                row['period_name']
                for row in db.get_project_periods(
                    include_inactive=True,
                    project_name=project_name,
                )
                if row['period_name']
            ))
        self.period_var.set('全部分期名称')
        self.period_combo['values'] = ('全部分期名称', *period_names)

    def _on_project_selected(self, _event):
        self._load_period_options()

    def reset_filters(self):
        self.statistics_scope_var.set('项目分期口径')
        self.project_var.set('全部项目名称')
        self._load_period_options()
        self.performance_var.set('全部履约状态')
        self.settlement_var.set('全部结算状态')
        self.refresh()

    def refresh(self):
        try:
            data = get_dashboard_data(
                project_name=(
                    None if self.project_var.get() == '全部项目名称'
                    else self.project_var.get()
                ),
                period_name=(
                    None if self.period_var.get() == '全部分期名称'
                    else self.period_var.get()
                ),
                performance_status=self.performance_label_to_value.get(self.performance_var.get()),
                settlement_status=self.settlement_label_to_value.get(self.settlement_var.get()),
                statistics_scope='contract' if self.statistics_scope_var.get() == '合同口径' else 'project_period',
            )
        except Exception as exc:
            messagebox.showerror('看板刷新失败', str(exc))
            return
        self._render(data)

    def _render(self, data):
        metrics = data['metrics']
        self.metric_values['contract_count'].set(str(metrics['contract_count']))
        self.metric_values['settled_contract_count'].set(str(metrics['settled_contract_count']))
        for key in (
            'contract_amount_origin', 'contract_amount_dynamic', 'settlement_amount',
            'output_amount_confirmed', 'paid_amount',
        ):
            self.metric_values[key].set(format_metric_money(metrics[key]))

        self.performance_chart.set_rows(data['performance_distribution'])
        self.settlement_chart.set_rows(data['settlement_distribution'])
        self.progress_chart.set_rows(data['progress'])
