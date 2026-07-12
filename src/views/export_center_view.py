import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from src.models.db_manager import db
from src.utils.export_utils import export_selected_fields_to_csv
from src.views.date_picker import DatePickerEntry
from src.views.ui_theme import autofit_treeview_columns


PERFORMANCE_STATUS_OPTIONS = (
    ('全部', 'all'),
    ('履行中', '0'),
    ('履约结束', '1'),
    ('违约结束', '2'),
    ('已终止', '3'),
)
SETTLEMENT_STATUS_OPTIONS = (
    ('全部', 'all'),
    ('未结算', '0'),
    ('结算中', '1'),
    ('已结算', '2'),
    ('无需结算', '3'),
)
CROSS_PERIOD_OPTIONS = (
    ('全部', 'all'),
    ('否', '0'),
    ('是', '1'),
)


def option_value(options, label):
    for option_label, value in options:
        if option_label == label:
            return value
    return 'all'


class ExportCenterView:
    def __init__(self, parent):
        self.parent = parent
        self.field_catalog = db.get_contract_export_field_catalog()
        self.project_period_rows = db.get_project_periods()
        self.period_label_to_id = {}
        self.field_vars = {}
        self.preview_fields = []
        self.preview_rows = []
        self._setup_ui()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(2, weight=1)

        config_frame = ttk.LabelFrame(main, text='导出配置', padding=10)
        config_frame.grid(row=0, column=0, sticky='ew')
        config_frame.columnconfigure(1, weight=1)
        config_frame.columnconfigure(3, weight=1)
        config_frame.columnconfigure(5, weight=1)

        ttk.Label(config_frame, text='数据集:').grid(row=0, column=0, sticky=tk.E, padx=4, pady=4)
        self.dataset_combo = ttk.Combobox(
            config_frame,
            values=('合同汇总',),
            state='readonly',
            width=18,
        )
        self.dataset_combo.set('合同汇总')
        self.dataset_combo.grid(row=0, column=1, sticky=tk.W, padx=4, pady=4)

        ttk.Label(config_frame, text='统计口径:').grid(row=3, column=0, sticky=tk.E, padx=4, pady=4)
        self.statistics_scope_var = tk.StringVar(value='项目分期口径')
        ttk.Combobox(
            config_frame,
            textvariable=self.statistics_scope_var,
            values=('合同口径', '项目分期口径'),
            state='readonly',
            width=16,
        ).grid(row=3, column=1, sticky=tk.W, padx=4, pady=4)

        ttk.Label(config_frame, text='合同关键词:').grid(row=0, column=2, sticky=tk.E, padx=4, pady=4)
        self.contract_keyword_var = tk.StringVar()
        ttk.Entry(config_frame, textvariable=self.contract_keyword_var, width=24).grid(
            row=0,
            column=3,
            sticky='ew',
            padx=4,
            pady=4,
        )

        ttk.Label(config_frame, text='项目:').grid(row=0, column=4, sticky=tk.E, padx=4, pady=4)
        project_names = sorted({row['project_name'] for row in self.project_period_rows})
        self.project_var = tk.StringVar(value='全部项目')
        self.project_combo = ttk.Combobox(
            config_frame,
            textvariable=self.project_var,
            values=['全部项目', *project_names],
            state='readonly',
            width=24,
        )
        self.project_combo.grid(row=0, column=5, sticky='ew', padx=4, pady=4)
        self.project_combo.bind('<<ComboboxSelected>>', self._on_project_selected)

        ttk.Label(config_frame, text='分期:').grid(row=1, column=0, sticky=tk.E, padx=4, pady=4)
        self.period_var = tk.StringVar(value='全部分期')
        self.period_combo = ttk.Combobox(
            config_frame,
            textvariable=self.period_var,
            state='readonly',
            width=24,
        )
        self.period_combo.grid(row=1, column=1, sticky='ew', padx=4, pady=4)
        self._refresh_period_options()

        ttk.Label(config_frame, text='是否跨期:').grid(row=1, column=2, sticky=tk.E, padx=4, pady=4)
        self.cross_var = tk.StringVar(value='全部')
        ttk.Combobox(
            config_frame,
            textvariable=self.cross_var,
            values=[label for label, _ in CROSS_PERIOD_OPTIONS],
            state='readonly',
            width=16,
        ).grid(row=1, column=3, sticky=tk.W, padx=4, pady=4)

        ttk.Label(config_frame, text='履约状态:').grid(row=1, column=4, sticky=tk.E, padx=4, pady=4)
        self.performance_var = tk.StringVar(value='全部')
        ttk.Combobox(
            config_frame,
            textvariable=self.performance_var,
            values=[label for label, _ in PERFORMANCE_STATUS_OPTIONS],
            state='readonly',
            width=16,
        ).grid(row=1, column=5, sticky=tk.W, padx=4, pady=4)

        ttk.Label(config_frame, text='结算状态:').grid(row=2, column=0, sticky=tk.E, padx=4, pady=4)
        self.settlement_var = tk.StringVar(value='全部')
        ttk.Combobox(
            config_frame,
            textvariable=self.settlement_var,
            values=[label for label, _ in SETTLEMENT_STATUS_OPTIONS],
            state='readonly',
            width=16,
        ).grid(row=2, column=1, sticky=tk.W, padx=4, pady=4)

        ttk.Label(config_frame, text='签约日期从:').grid(row=2, column=2, sticky=tk.E, padx=4, pady=4)
        self.sign_date_from_var = tk.StringVar()
        DatePickerEntry(config_frame, textvariable=self.sign_date_from_var, width=14).grid(
            row=2, column=3, sticky='ew', padx=4, pady=4
        )

        ttk.Label(config_frame, text='签约日期至:').grid(row=2, column=4, sticky=tk.E, padx=4, pady=4)
        self.sign_date_to_var = tk.StringVar()
        DatePickerEntry(config_frame, textvariable=self.sign_date_to_var, width=14).grid(
            row=2, column=5, sticky='ew', padx=4, pady=4
        )

        field_frame = ttk.LabelFrame(main, text='字段选择', padding=10)
        field_frame.grid(row=1, column=0, sticky='ew', pady=(10, 0))
        for index, field in enumerate(self.field_catalog):
            var = tk.BooleanVar(value=field['default'])
            self.field_vars[field['key']] = var
            ttk.Checkbutton(
                field_frame,
                text=field['label'],
                variable=var,
            ).grid(row=index // 5, column=index % 5, sticky=tk.W, padx=8, pady=3)

        preview_frame = ttk.LabelFrame(main, text='预览清单', padding=8)
        preview_frame.grid(row=2, column=0, sticky='nsew', pady=(10, 0))
        preview_frame.columnconfigure(0, weight=1)
        preview_frame.rowconfigure(1, weight=1)

        action_frame = ttk.Frame(preview_frame)
        action_frame.grid(row=0, column=0, sticky='ew', pady=(0, 8))
        self.summary_var = tk.StringVar(value='尚未生成预览')
        ttk.Label(action_frame, textvariable=self.summary_var).pack(side=tk.LEFT)
        ttk.Button(action_frame, text='生成预览', command=self.on_preview).pack(side=tk.RIGHT, padx=4)
        ttk.Button(action_frame, text='导出 CSV', command=self.on_export).pack(side=tk.RIGHT, padx=4)

        self.tree_container = ttk.Frame(preview_frame)
        self.tree_container.grid(row=1, column=0, sticky='nsew')
        self.tree_container.columnconfigure(0, weight=1)
        self.tree_container.rowconfigure(0, weight=1)
        self.preview_tree = None
        self._create_preview_tree([])

        rule_text = (
            '口径: 动态金额=原始金额+影响原金额的补充合同+全部变更；'
            '结算金额按结算记录合计；确认产值按本次确认产值合计；'
            '累计实付款金额按本条实付款金额合计。'
        )
        ttk.Label(main, text=rule_text, style='PageHint.TLabel').grid(row=3, column=0, sticky='ew', pady=(8, 0))

    def _create_preview_tree(self, fields):
        for child in self.tree_container.winfo_children():
            child.destroy()
        columns = [field['key'] for field in fields]
        self.preview_tree = ttk.Treeview(
            self.tree_container,
            columns=columns,
            show='headings',
            height=12,
        )
        self.preview_tree.grid(row=0, column=0, sticky='nsew')
        scrollbar = ttk.Scrollbar(
            self.tree_container,
            orient=tk.VERTICAL,
            command=self.preview_tree.yview,
        )
        scrollbar.grid(row=0, column=1, sticky='ns')
        horizontal_scrollbar = ttk.Scrollbar(
            self.tree_container,
            orient=tk.HORIZONTAL,
            command=self.preview_tree.xview,
        )
        horizontal_scrollbar.grid(row=1, column=0, sticky='ew')
        self.preview_tree.configure(
            yscrollcommand=scrollbar.set,
            xscrollcommand=horizontal_scrollbar.set,
        )
        for field in fields:
            self.preview_tree.heading(field['key'], text=field['label'])
            self.preview_tree.column(field['key'], width=110, anchor=tk.W)

    def selected_field_keys(self):
        return [
            field['key']
            for field in self.field_catalog
            if self.field_vars[field['key']].get()
        ]

    def _on_project_selected(self, _event=None):
        self._refresh_period_options()

    def _refresh_period_options(self):
        selected_project = self.project_var.get()
        rows = self.project_period_rows
        if selected_project != '全部项目':
            rows = [row for row in rows if row['project_name'] == selected_project]

        self.period_label_to_id = {}
        labels = ['全部分期']
        for row in rows:
            period_name = row['period_name'] or '未命名分期'
            code_text = f' [{row["project_period_code"]}]' if row['project_period_code'] else ''
            if selected_project == '全部项目':
                label = f'{row["project_name"]} / {period_name}{code_text}'
            else:
                label = f'{period_name}{code_text}'
            if label in self.period_label_to_id:
                label = f'{label} (ID:{row["project_period_id"]})'
            self.period_label_to_id[label] = row['project_period_id']
            labels.append(label)

        self.period_combo.configure(values=labels)
        self.period_var.set('全部分期')

    def collect_filters(self):
        selected_project = self.project_var.get()
        return {
            'contract_keyword': self.contract_keyword_var.get(),
            'statistics_scope': 'contract' if self.statistics_scope_var.get() == '合同口径' else 'project_period',
            'project_name': '' if selected_project == '全部项目' else selected_project,
            'project_period_id': self.period_label_to_id.get(self.period_var.get(), 'all'),
            'sign_date_from': self.sign_date_from_var.get(),
            'sign_date_to': self.sign_date_to_var.get(),
            'is_cross_period': option_value(CROSS_PERIOD_OPTIONS, self.cross_var.get()),
            'performance_status': option_value(PERFORMANCE_STATUS_OPTIONS, self.performance_var.get()),
            'settlement_status': option_value(SETTLEMENT_STATUS_OPTIONS, self.settlement_var.get()),
        }

    def on_preview(self):
        try:
            preview = db.build_contract_export_preview(
                self.selected_field_keys(),
                self.collect_filters(),
            )
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc))
            return
        except Exception as exc:
            messagebox.showerror('错误', f'生成预览失败: {exc}')
            return

        self.preview_fields = preview['fields']
        self.preview_rows = preview['rows']
        self._create_preview_tree(self.preview_fields)
        for row in self.preview_rows:
            self.preview_tree.insert(
                '',
                tk.END,
                values=[row.get(field['key'], '') for field in self.preview_fields],
            )
        autofit_treeview_columns(self.preview_tree)
        self.summary_var.set(f'预览 {len(self.preview_rows)} 条记录，{len(self.preview_fields)} 个字段')

    def on_export(self):
        if not self.preview_fields:
            messagebox.showwarning('提示', '请先生成预览，再导出 CSV')
            return
        path = filedialog.asksaveasfilename(
            title='导出合同汇总',
            defaultextension='.csv',
            filetypes=[('CSV 文件', '*.csv'), ('所有文件', '*.*')],
            initialfile='contract_summary_export.csv',
        )
        if not path:
            return
        try:
            count = export_selected_fields_to_csv(path, self.preview_rows, self.preview_fields)
        except Exception as exc:
            messagebox.showerror('错误', f'导出失败: {exc}')
            return
        messagebox.showinfo('完成', f'已导出 {count} 条预览记录')
