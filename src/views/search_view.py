import tkinter as tk
from tkinter import ttk

from src.models.db_manager import db
from src.views.dialog_positioning import create_centered_toplevel
from src.views.ui_theme import add_horizontal_scrollbar, autofit_treeview_columns


def format_money(value):
    return f'{float(value or 0):,.2f}'


class SearchResultWindow:
    def __init__(self, parent, keyword):
        self.window = create_centered_toplevel(parent)
        self.window.title(f'搜索结果 - {keyword}')
        self.window.geometry('980x420')
        self.keyword = keyword
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        frame = ttk.Frame(self.window, padding=10)
        frame.pack(fill=tk.BOTH, expand=True)

        self.summary_var = tk.StringVar(value='正在搜索...')
        ttk.Label(frame, textvariable=self.summary_var).pack(anchor=tk.W, pady=(0, 8))

        columns = (
            'contract_id',
            'contract_no',
            'contract_name',
            'project_period',
            'origin_amount',
            'dynamic_amount',
            'settlement_amount',
            'output_amount',
            'paid_amount',
        )
        headers = (
            'ID',
            '合同编号',
            '合同名称',
            '项目分期',
            '签约金额',
            '动态金额',
            '结算金额',
            '确认产值',
            '已付金额',
        )
        self.tree = ttk.Treeview(frame, columns=columns, show='headings', height=14)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for col, header_text in zip(columns, headers):
            self.tree.heading(col, text=header_text)
            self.tree.column(col, width=105, anchor=tk.W)
        self.tree.column('contract_id', width=60, anchor=tk.CENTER)
        self.tree.column('contract_name', width=180)
        self.tree.column('project_period', width=170)
        self.tree['displaycolumns'] = tuple(
            column for column in columns if column != 'contract_id'
        )

        scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scrollbar.set)
        add_horizontal_scrollbar(frame, self.tree)

    def refresh(self):
        for item in self.tree.get_children():
            self.tree.delete(item)

        rows = db.search_contracts(self.keyword)
        for row in rows:
            project_period = row['project_name']
            if row['period_name']:
                project_period = f'{project_period} / {row["period_name"]}'
            self.tree.insert(
                '',
                tk.END,
                values=(
                    row['contract_id'],
                    row['contract_no'],
                    row['contract_name'],
                    project_period,
                    format_money(row['contract_amount_origin']),
                    format_money(row['contract_amount_dynamic']),
                    format_money(row['settlement_amount']),
                    format_money(row['output_amount_confirmed']),
                    format_money(row['paid_amount']),
                ),
            )
        autofit_treeview_columns(self.tree)
        self.summary_var.set(f'关键词 "{self.keyword}" 找到 {len(rows)} 条合同记录')
