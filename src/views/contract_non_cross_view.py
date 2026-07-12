# ============================================================
# 非跨期合同台账 - 合同主档之上的业务视图
# ============================================================

import tkinter as tk
from tkinter import ttk, messagebox

from src.models.db_manager import db
from src.views.ui_theme import add_horizontal_scrollbar, autofit_treeview_columns


MONEY_COLUMNS = (
    'calculated_settlement_amount',
    'calculated_output_amount',
    'calculated_confirmed_output_amount',
    'calculated_paid_amount',
    'change_amount',
    'supplement_amount',
)


def ensure_non_cross_record(database, contract_id):
    """Create the business ledger row for one non-cross-period contract if missing."""
    database.execute_write(
        '''
        UPDATE contract_non_cross
        SET project_period_id = (
                SELECT c.project_period_id
                FROM contract_master c
                WHERE c.contract_id = contract_non_cross.contract_id
            ),
            updated_at = CURRENT_TIMESTAMP
        WHERE contract_id = ?
          AND EXISTS (
              SELECT 1
              FROM contract_master c
              WHERE c.contract_id = contract_non_cross.contract_id
                AND COALESCE(c.is_cross_period, 0) = 0
                AND c.project_period_id != contract_non_cross.project_period_id
          )
        ''',
        (contract_id,),
    )
    database.execute_write(
        '''
        INSERT INTO contract_non_cross (contract_id, project_period_id)
        SELECT c.contract_id, c.project_period_id
        FROM contract_master c
        WHERE c.contract_id = ?
          AND COALESCE(c.is_cross_period, 0) = 0
          AND NOT EXISTS (
              SELECT 1
              FROM contract_non_cross n
              WHERE n.contract_id = c.contract_id
          )
        ''',
        (contract_id,),
    )
    rows = database.execute_query(
        '''
        SELECT non_cross_id
        FROM contract_non_cross
        WHERE contract_id = ?
        ''',
        (contract_id,),
    )
    return rows[0]['non_cross_id'] if rows else None


def ensure_all_non_cross_records(database):
    """Backfill missing ledger rows for all contracts marked as non-cross-period."""
    database.execute_write(
        '''
        UPDATE contract_non_cross
        SET project_period_id = (
                SELECT c.project_period_id
                FROM contract_master c
                WHERE c.contract_id = contract_non_cross.contract_id
            ),
            updated_at = CURRENT_TIMESTAMP
        WHERE EXISTS (
            SELECT 1
            FROM contract_master c
            WHERE c.contract_id = contract_non_cross.contract_id
              AND COALESCE(c.is_cross_period, 0) = 0
              AND c.project_period_id != contract_non_cross.project_period_id
        )
        '''
    )
    before = database.execute_query(
        'SELECT COUNT(*) AS cnt FROM contract_non_cross'
    )[0]['cnt']
    database.execute_write(
        '''
        INSERT INTO contract_non_cross (contract_id, project_period_id)
        SELECT c.contract_id, c.project_period_id
        FROM contract_master c
        LEFT JOIN contract_non_cross n ON n.contract_id = c.contract_id
        WHERE COALESCE(c.is_cross_period, 0) = 0
          AND n.non_cross_id IS NULL
        '''
    )
    after = database.execute_query(
        'SELECT COUNT(*) AS cnt FROM contract_non_cross'
    )[0]['cnt']
    return after - before


def get_non_cross_rows(database):
    return database.execute_query(
        '''
        SELECT
            n.non_cross_id,
            c.contract_id,
            n.project_period_id,
            c.contract_no,
            c.contract_name,
            p.project_name,
            p.period_name,
            c.contract_amount_origin,
            n.supplement_amount,
            n.change_amount,
            n.calculated_settlement_amount,
            n.calculated_output_amount,
            n.calculated_confirmed_output_amount,
            n.calculated_paid_amount,
            n.updated_at
        FROM contract_non_cross n
        JOIN contract_master c ON c.contract_id = n.contract_id
        JOIN project_period p ON p.project_period_id = n.project_period_id
        WHERE COALESCE(c.is_cross_period, 0) = 0
        ORDER BY n.non_cross_id DESC
        '''
    )


def format_money(value):
    return f'{float(value or 0):,.2f}'


class ContractNonCrossView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        header = ttk.Frame(main)
        header.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(
            header,
            text='非跨期合同台账',
            font=('Microsoft YaHei', 13, 'bold'),
        ).pack(side=tk.LEFT)
        ttk.Button(header, text='补齐非跨期记录', command=self.on_backfill).pack(side=tk.RIGHT, padx=2)
        ttk.Button(header, text='刷新', command=self.refresh).pack(side=tk.RIGHT, padx=2)

        list_frame = ttk.LabelFrame(main, text='业务视图与金额汇总', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        columns = (
            'non_cross_id',
            'contract_no',
            'contract_name',
            'project_period',
            'origin_amount',
            'supplement_amount',
            'change_amount',
            'settlement_amount',
            'output_amount',
            'confirmed_output_amount',
            'paid_amount',
        )
        headers = (
            '台账ID',
            '合同编号',
            '合同名称',
            '项目分期',
            '原始金额',
            '补充金额',
            '变更金额',
            '结算金额',
            '产值金额',
            '确认产值',
            '已付金额',
        )

        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=14)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for col, header_text in zip(columns, headers):
            self.tree.heading(col, text=header_text)
            self.tree.column(col, width=105, anchor=tk.W)
        self.tree.column('non_cross_id', width=70, anchor=tk.CENTER)
        self.tree.column('contract_name', width=180)
        self.tree.column('project_period', width=160)
        self.tree['displaycolumns'] = tuple(
            column for column in columns if column != 'non_cross_id'
        )

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scrollbar.set)
        add_horizontal_scrollbar(list_frame, self.tree)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)

        detail_frame = ttk.LabelFrame(main, text='选中记录', padding=8)
        detail_frame.pack(fill=tk.X, pady=(8, 0))
        self.detail_text = tk.StringVar(value='请选择一条非跨期台账记录')
        ttk.Label(detail_frame, textvariable=self.detail_text, justify=tk.LEFT).pack(anchor=tk.W)

    def refresh(self):
        ensure_all_non_cross_records(db)
        for item in self.tree.get_children():
            self.tree.delete(item)

        for row in get_non_cross_rows(db):
            project_period = row['project_name']
            if row['period_name']:
                project_period = f'{project_period} / {row["period_name"]}'
            self.tree.insert(
                '',
                tk.END,
                values=(
                    row['non_cross_id'],
                    row['contract_no'],
                    row['contract_name'],
                    project_period,
                    format_money(row['contract_amount_origin']),
                    format_money(row['supplement_amount']),
                    format_money(row['change_amount']),
                    format_money(row['calculated_settlement_amount']),
                    format_money(row['calculated_output_amount']),
                    format_money(row['calculated_confirmed_output_amount']),
                    format_money(row['calculated_paid_amount']),
                ),
            )
        autofit_treeview_columns(self.tree)

    def on_backfill(self):
        created = ensure_all_non_cross_records(db)
        self.refresh()
        messagebox.showinfo('完成', f'已补齐 {created} 条非跨期台账记录')

    def on_select(self, event):
        selection = self.tree.selection()
        if not selection:
            return
        values = self.tree.item(selection[0])['values']
        self.current_id = values[0]
        rows = db.execute_query(
            '''
            SELECT n.*, c.contract_no, c.contract_name, c.contract_amount_origin,
                   p.project_name, p.period_name
            FROM contract_non_cross n
            JOIN contract_master c ON c.contract_id = n.contract_id
            JOIN project_period p ON p.project_period_id = n.project_period_id
            WHERE n.non_cross_id = ?
            ''',
            (self.current_id,),
        )
        if not rows:
            self.detail_text.set('选中记录不存在，请刷新')
            return
        row = rows[0]
        period_name = row['project_name']
        if row['period_name']:
            period_name = f'{period_name} / {row["period_name"]}'
        self.detail_text.set(
            f'合同: {row["contract_no"]} - {row["contract_name"]}\n'
            f'项目分期: {period_name}\n'
            f'金额来源: 当前显示 contract_non_cross 表内汇总字段；补充、变更、结算、付款模块完成后再接自动汇总。'
        )
