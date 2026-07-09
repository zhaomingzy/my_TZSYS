# ============================================================
# 结算台账 - 合同结算记录最小闭环
# ============================================================

import os
import re
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import create_attachment_record
from src.models.db_manager import db


SETTLEMENT_STATUS = {'未结算': 0, '结算中': 1, '已结算': 2}
SETTLEMENT_STATUS_LABELS = {value: key for key, value in SETTLEMENT_STATUS.items()}
DATE_PATTERN = re.compile(r'^\d{4}[-/]\d{1,2}[-/]\d{1,2}$')


def parse_contract_id(contract_text):
    if not contract_text:
        return None
    try:
        return int(contract_text.split('ID:')[-1].rstrip(')'))
    except (ValueError, IndexError):
        return None


def parse_settlement_amount(amount_text):
    try:
        amount = float((amount_text or '').strip() or 0)
    except ValueError as exc:
        raise ValueError('结算金额必须是数字') from exc
    if amount < 0:
        raise ValueError('结算金额不能为负数')
    return amount


def is_basic_date_text(date_text):
    if not date_text:
        return True
    return bool(DATE_PATTERN.match(date_text.strip()))


def format_money(value):
    return f'{float(value or 0):,.2f}'


def get_contract_options(database=db):
    rows = database.execute_query(
        '''
        SELECT
            c.contract_id,
            c.contract_no,
            c.contract_name,
            c.project_period_id,
            p.project_name,
            p.period_name
        FROM contract_master c
        JOIN project_period p ON p.project_period_id = c.project_period_id
        ORDER BY c.contract_no, c.contract_id
        '''
    )
    options = []
    for row in rows:
        period_name = row['project_name']
        if row['period_name']:
            period_name = f'{period_name} / {row["period_name"]}'
        options.append(
            {
                'id': row['contract_id'],
                'project_period_id': row['project_period_id'],
                'label': (
                    f'{row["contract_no"]} - {row["contract_name"]}'
                    f' | {period_name} (ID:{row["contract_id"]})'
                ),
                'row': row,
            }
        )
    return options


def get_contract_project_period_id(database, contract_id):
    rows = database.execute_query(
        'SELECT project_period_id FROM contract_master WHERE contract_id = ?',
        (contract_id,),
    )
    return rows[0]['project_period_id'] if rows else None


def get_settlement_rows(database=db):
    return database.execute_query(
        '''
        SELECT
            s.settlement_id,
            s.contract_id,
            s.project_period_id,
            s.settlement_no,
            s.settlement_name,
            s.settlement_amount,
            s.settlement_date,
            s.settlement_status,
            s.settlement_basis,
            s.file_id,
            s.remark,
            c.contract_no,
            c.contract_name,
            p.project_name,
            p.period_name
        FROM contract_settlement s
        JOIN contract_master c ON c.contract_id = s.contract_id
        JOIN project_period p ON p.project_period_id = s.project_period_id
        ORDER BY s.settlement_id DESC
        '''
    )


def save_settlement(database, values, settlement_id=None):
    project_period_id = get_contract_project_period_id(database, values['contract_id'])
    if project_period_id is None:
        raise sqlite3.IntegrityError('contract_id does not exist')

    params = (
        values['contract_id'],
        project_period_id,
        values.get('settlement_no', ''),
        values.get('settlement_name', ''),
        values.get('settlement_amount', 0),
        values.get('settlement_date', ''),
        values.get('settlement_status', 0),
        values.get('settlement_basis', ''),
        values.get('file_id'),
        values.get('remark', ''),
    )

    if settlement_id:
        database.execute_write(
            '''
            UPDATE contract_settlement
            SET contract_id = ?, project_period_id = ?, settlement_no = ?,
                settlement_name = ?, settlement_amount = ?, settlement_date = ?,
                settlement_status = ?, settlement_basis = ?, file_id = ?,
                remark = ?, updated_at = CURRENT_TIMESTAMP
            WHERE settlement_id = ?
            ''',
            params + (settlement_id,),
        )
        database.refresh_contract_rollups(values['contract_id'])
        return settlement_id

    settlement_id = database.execute_write(
        '''
        INSERT INTO contract_settlement (
            contract_id, project_period_id, settlement_no, settlement_name,
            settlement_amount, settlement_date, settlement_status,
            settlement_basis, file_id, remark
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ''',
        params,
    )
    database.refresh_contract_rollups(values['contract_id'])
    return settlement_id


def delete_settlement(database, settlement_id):
    rows = database.execute_query(
        'SELECT contract_id FROM contract_settlement WHERE settlement_id = ?',
        (settlement_id,),
    )
    database.execute_write(
        'DELETE FROM contract_settlement WHERE settlement_id = ?',
        (settlement_id,),
    )
    if rows:
        database.refresh_contract_rollups(rows[0]['contract_id'])


def calculate_contract_settlement_total(database, contract_id):
    rows = database.execute_query(
        '''
        SELECT COALESCE(SUM(settlement_amount), 0) AS total_amount
        FROM contract_settlement
        WHERE contract_id = ?
        ''',
        (contract_id,),
    )
    return float(rows[0]['total_amount'] or 0)


class ContractSettlementView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.file_path = None
        self.file_id = None
        self.contract_options = []
        self.fields = {}
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        form_frame = ttk.LabelFrame(main, text='结算信息', padding=10)
        form_frame.pack(fill=tk.X, pady=(0, 10))

        grid = ttk.Frame(form_frame)
        grid.pack(fill=tk.X)

        field_defs = [
            ('合同选择', 0, 0), ('结算编号', 0, 1), ('结算名称', 0, 2),
            ('结算金额', 1, 0), ('结算日期', 1, 1), ('结算状态', 1, 2),
            ('结算依据', 2, 0), ('备注', 2, 1),
        ]
        for label_text, row, col in field_defs:
            ttk.Label(grid, text=label_text + ':').grid(
                row=row, column=col * 2, sticky=tk.E, padx=3, pady=2
            )

        self.contract_combo = ttk.Combobox(grid, width=34, state='readonly')
        self.contract_combo.grid(row=0, column=1, padx=3, pady=2, sticky=tk.W)
        self.fields['合同选择'] = self.contract_combo

        for label, row, col in field_defs:
            if label in ('合同选择', '结算状态'):
                continue
            entry = ttk.Entry(grid, width=22)
            entry.grid(row=row, column=col * 2 + 1, padx=3, pady=2, sticky=tk.W)
            self.fields[label] = entry

        self.status_combo = ttk.Combobox(grid, width=20, state='readonly')
        self.status_combo['values'] = tuple(SETTLEMENT_STATUS.keys())
        self.status_combo.set('未结算')
        self.status_combo.grid(row=1, column=5, padx=3, pady=2, sticky=tk.W)
        self.fields['结算状态'] = self.status_combo

        file_frame = ttk.Frame(form_frame)
        file_frame.pack(fill=tk.X, pady=(5, 0))
        self.file_label = ttk.Label(file_frame, text='未选择附件')
        self.file_label.pack(side=tk.LEFT)
        ttk.Button(file_frame, text='选择附件', command=self.browse_file).pack(side=tk.LEFT, padx=5)

        act_frame = ttk.Frame(form_frame)
        act_frame.pack(fill=tk.X, pady=(5, 0))
        ttk.Button(act_frame, text='新增', command=self.on_add).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='保存', command=self.on_save).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='编辑', command=self.on_edit).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=2)

        list_frame = ttk.LabelFrame(main, text='结算列表', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        columns = (
            'settlement_id',
            'settlement_no',
            'settlement_name',
            'contract_no',
            'contract_name',
            'project_period',
            'settlement_amount',
            'settlement_date',
            'settlement_status',
        )
        headers = (
            'ID',
            '结算编号',
            '结算名称',
            '原合同编号',
            '原合同名称',
            '项目分期',
            '结算金额',
            '结算日期',
            '状态',
        )
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=12)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for col, header_text in zip(columns, headers):
            self.tree.heading(col, text=header_text)
            self.tree.column(col, width=105, anchor=tk.W)
        self.tree.column('settlement_id', width=55, anchor=tk.CENTER)
        self.tree.column('settlement_name', width=150)
        self.tree.column('contract_name', width=170)
        self.tree.column('project_period', width=150)
        self.tree.column('settlement_amount', width=100, anchor=tk.E)

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)

    def refresh(self):
        current_contract = self.contract_combo.get() if hasattr(self, 'contract_combo') else ''
        self.load_contracts()
        if current_contract:
            self.contract_combo.set(current_contract)

        for item in self.tree.get_children():
            self.tree.delete(item)

        for row in get_settlement_rows(db):
            project_period = row['project_name']
            if row['period_name']:
                project_period = f'{project_period} / {row["period_name"]}'
            self.tree.insert(
                '',
                tk.END,
                values=(
                    row['settlement_id'],
                    row['settlement_no'],
                    row['settlement_name'],
                    row['contract_no'],
                    row['contract_name'],
                    project_period,
                    format_money(row['settlement_amount']),
                    row['settlement_date'],
                    SETTLEMENT_STATUS_LABELS.get(row['settlement_status'], '未结算'),
                ),
            )

    def load_contracts(self, selected_id=None):
        self.contract_options = get_contract_options(db)
        values = [option['label'] for option in self.contract_options]
        self.contract_combo['values'] = values
        if selected_id is not None:
            for option in self.contract_options:
                if option['id'] == selected_id:
                    self.contract_combo.set(option['label'])
                    return
        if values and not self.contract_combo.get():
            self.contract_combo.set(values[0])

    def browse_file(self):
        path = filedialog.askopenfilename()
        if path:
            self.file_path = path
            self.file_label.config(text=f'已选: {os.path.basename(path)}')

    def clear_form(self):
        for key, widget in self.fields.items():
            if isinstance(widget, ttk.Entry):
                widget.delete(0, tk.END)
            elif hasattr(widget, 'set'):
                widget.set('未结算' if key == '结算状态' else '')
        self.file_path = None
        self.file_id = None
        self.file_label.config(text='未选择附件')

    def on_add(self):
        self.current_id = None
        self.clear_form()
        self.load_contracts()

    def on_edit(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条记录')

    def on_select(self, event):
        selection = self.tree.selection()
        if not selection:
            return
        values = self.tree.item(selection[0])['values']
        self.current_id = values[0]
        rows = db.execute_query(
            'SELECT * FROM contract_settlement WHERE settlement_id = ?',
            (self.current_id,),
        )
        if not rows:
            return
        row = rows[0]
        self.clear_form()
        self.load_contracts(row['contract_id'])
        self.fields['结算编号'].insert(0, row['settlement_no'] or '')
        self.fields['结算名称'].insert(0, row['settlement_name'] or '')
        self.fields['结算金额'].insert(0, row['settlement_amount'] or '')
        self.fields['结算日期'].insert(0, row['settlement_date'] or '')
        self.fields['结算依据'].insert(0, row['settlement_basis'] or '')
        self.fields['备注'].insert(0, row['remark'] or '')
        self.status_combo.set(SETTLEMENT_STATUS_LABELS.get(row['settlement_status'], '未结算'))
        if row['file_id']:
            self.file_id = row['file_id']
            self.file_label.config(text=f'已选: {row["file_id"]}')

    def on_save(self):
        contract_id = parse_contract_id(self.contract_combo.get())
        if not contract_id:
            messagebox.showwarning('提示', '请选择合同')
            return

        settlement_no = self.fields['结算编号'].get().strip()
        settlement_name = self.fields['结算名称'].get().strip()
        if not settlement_no or not settlement_name:
            messagebox.showwarning('提示', '结算编号和结算名称不能为空')
            return

        try:
            amount = parse_settlement_amount(self.fields['结算金额'].get())
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc))
            return

        settlement_date = self.fields['结算日期'].get().strip()
        if not is_basic_date_text(settlement_date):
            if not messagebox.askyesno('日期格式提醒', '建议使用 YYYY-MM-DD 格式，是否继续保存？'):
                return

        file_id = None if self.file_path else self.file_id
        values = {
            'contract_id': contract_id,
            'settlement_no': settlement_no,
            'settlement_name': settlement_name,
            'settlement_amount': amount,
            'settlement_date': settlement_date,
            'settlement_status': SETTLEMENT_STATUS.get(self.status_combo.get(), 0),
            'settlement_basis': self.fields['结算依据'].get().strip(),
            'file_id': file_id,
            'remark': self.fields['备注'].get().strip(),
        }

        try:
            self.current_id = save_settlement(db, values, self.current_id)
            if self.file_path:
                attachment = create_attachment_record(
                    self.file_path,
                    related_table='contract_settlement',
                    related_id=self.current_id,
                    description='结算台账附件',
                )
                self.file_id = str(attachment['attachment_id'])
                db.execute_write(
                    'UPDATE contract_settlement SET file_id = ?, updated_at = CURRENT_TIMESTAMP WHERE settlement_id = ?',
                    (self.file_id, self.current_id),
                )
            messagebox.showinfo('成功', '结算记录已保存')
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}')
            return

        self.refresh()

    def on_delete(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条记录')
            return
        if not messagebox.askyesno('确认', '确定删除这条结算记录？'):
            return
        try:
            delete_settlement(db, self.current_id)
        except Exception as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        messagebox.showinfo('成功', '已删除')
        self.current_id = None
        self.clear_form()
        self.refresh()
