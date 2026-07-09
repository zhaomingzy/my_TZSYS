# ============================================================
# 产值付款台账 - 双口径付款申请记录
# ============================================================

import os
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import create_attachment_record
from src.models.db_manager import db


PAYMENT_STATUS = {'待审核': 0, '审核中': 1, '已付款': 2, '已驳回': 3}
PAYMENT_STATUS_LABELS = {value: key for key, value in PAYMENT_STATUS.items()}


def format_money(value):
    return f'{float(value or 0):,.2f}'


def format_project_period(row):
    project_period = row.get('project_name') or ''
    if row.get('period_name'):
        project_period = f'{project_period} / {row["period_name"]}'
    if row.get('project_period_code'):
        project_period = f'{project_period} [{row["project_period_code"]}]'
    return project_period


def parse_contract_id(contract_text):
    if not contract_text:
        return None
    try:
        return int(contract_text.split('ID:')[-1].rstrip(')'))
    except (ValueError, IndexError):
        return None


def parse_non_negative_amount(value, field_name):
    text = str(value or '').strip()
    if text == '':
        return 0.0
    try:
        amount = float(text)
    except ValueError as exc:
        raise ValueError(f'{field_name}必须是数字') from exc
    if amount < 0:
        raise ValueError(f'{field_name}不能为负数')
    return amount


def get_contract_options(database):
    rows = database.execute_query(
        '''
        SELECT c.contract_id, c.contract_no, c.contract_name, c.project_period_id,
               p.project_name, p.period_name, p.project_period_code
        FROM contract_master c
        JOIN project_period p ON p.project_period_id = c.project_period_id
        ORDER BY c.contract_no, c.contract_id
        '''
    )
    options = []
    for row in rows:
        period_name = format_project_period(row)
        options.append({
            'id': row['contract_id'],
            'label': (
                f'{row["contract_no"]} - {row["contract_name"]} / '
                f'{period_name} (ID:{row["contract_id"]})'
            ),
            'row': row,
        })
    return options


def get_contract(database, contract_id):
    rows = database.execute_query(
        'SELECT contract_id, project_period_id FROM contract_master WHERE contract_id = ?',
        (contract_id,),
    )
    return rows[0] if rows else None


def get_payment_rows(database):
    return database.execute_query(
        '''
        SELECT pay.payment_application_id, pay.contract_id, pay.project_period_id,
               pay.payment_batch_no,
               pay.before_payment_confirmed_output_amount,
               pay.before_payment_paid_amount,
               pay.current_application_amount,
               pay.current_confirmed_output_amount,
               pay.payment_date, pay.payment_method, pay.payment_status,
               pay.file_id, pay.remark, pay.updated_at,
               c.contract_no, c.contract_name,
               p.project_name, p.period_name, p.project_period_code
        FROM contract_payment pay
        JOIN contract_master c ON c.contract_id = pay.contract_id
        JOIN project_period p ON p.project_period_id = pay.project_period_id
        ORDER BY pay.payment_application_id DESC
        '''
    )


def get_payment(database, payment_application_id):
    rows = database.execute_query(
        'SELECT * FROM contract_payment WHERE payment_application_id = ?',
        (payment_application_id,),
    )
    return rows[0] if rows else None


def validate_payment_values(values):
    contract_id = values.get('contract_id')
    if not contract_id:
        raise ValueError('请选择合同')

    status = int(values.get('payment_status', 0))
    if status not in PAYMENT_STATUS_LABELS:
        raise ValueError('付款状态无效')

    return {
        'contract_id': int(contract_id),
        'payment_batch_no': (values.get('payment_batch_no') or '').strip(),
        'before_payment_confirmed_output_amount': parse_non_negative_amount(
            values.get('before_payment_confirmed_output_amount'),
            '本期付款前累计已确认产值',
        ),
        'before_payment_paid_amount': parse_non_negative_amount(
            values.get('before_payment_paid_amount'),
            '本期付款前累计已付款',
        ),
        'current_application_amount': parse_non_negative_amount(
            values.get('current_application_amount'),
            '本条申请付款金额',
        ),
        'current_confirmed_output_amount': parse_non_negative_amount(
            values.get('current_confirmed_output_amount'),
            '本条确认产值金额',
        ),
        'payment_date': (values.get('payment_date') or '').strip(),
        'payment_method': (values.get('payment_method') or '').strip(),
        'payment_status': status,
        'file_id': values.get('file_id'),
        'remark': (values.get('remark') or '').strip(),
    }


def save_contract_payment(database, values, payment_application_id=None):
    data = validate_payment_values(values)
    contract = get_contract(database, data['contract_id'])
    if not contract:
        raise ValueError('合同不存在')
    project_period_id = contract['project_period_id']

    params = (
        data['contract_id'],
        project_period_id,
        data['payment_batch_no'],
        data['before_payment_confirmed_output_amount'],
        data['before_payment_paid_amount'],
        data['current_application_amount'],
        data['current_confirmed_output_amount'],
        data['payment_date'],
        data['payment_method'],
        data['payment_status'],
        data['file_id'],
        data['remark'],
    )
    if payment_application_id is None:
        payment_application_id = database.execute_write(
            '''
            INSERT INTO contract_payment (
                contract_id, project_period_id, payment_batch_no,
                before_payment_confirmed_output_amount, before_payment_paid_amount,
                current_application_amount, current_confirmed_output_amount,
                payment_date, payment_method, payment_status, file_id, remark
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            params,
        )
        database.refresh_contract_rollups(data['contract_id'])
        return payment_application_id

    database.execute_write(
        '''
        UPDATE contract_payment
        SET contract_id = ?, project_period_id = ?, payment_batch_no = ?,
            before_payment_confirmed_output_amount = ?,
            before_payment_paid_amount = ?,
            current_application_amount = ?,
            current_confirmed_output_amount = ?,
            payment_date = ?, payment_method = ?, payment_status = ?,
            file_id = ?, remark = ?, updated_at = CURRENT_TIMESTAMP
        WHERE payment_application_id = ?
        ''',
        params + (payment_application_id,),
    )
    database.refresh_contract_rollups(data['contract_id'])
    return payment_application_id


def delete_contract_payment(database, payment_application_id):
    rows = database.execute_query(
        'SELECT contract_id FROM contract_payment WHERE payment_application_id = ?',
        (payment_application_id,),
    )
    database.execute_write(
        'DELETE FROM contract_payment WHERE payment_application_id = ?',
        (payment_application_id,),
    )
    if rows:
        database.refresh_contract_rollups(rows[0]['contract_id'])


def refresh_contract_payment_summary(database, contract_id=None):
    return database.refresh_contract_rollups(contract_id)


class ContractPaymentView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.file_path = None
        self.file_id = None
        self._contract_options = []
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        form_frame = ttk.LabelFrame(main, text='产值付款申请', padding=10)
        form_frame.pack(fill=tk.X, pady=(0, 10))

        grid = ttk.Frame(form_frame)
        grid.pack(fill=tk.X)

        ttk.Label(grid, text='合同:').grid(row=0, column=0, sticky=tk.E, padx=3, pady=2)
        self.contract_combo = ttk.Combobox(grid, width=52, state='readonly')
        self.contract_combo.grid(row=0, column=1, columnspan=3, sticky=tk.EW, padx=3, pady=2)

        self.fields = {}
        field_defs = [
            ('付款批次/期次', 'payment_batch_no', 1, 0),
            ('本期付款前累计已确认产值', 'before_payment_confirmed_output_amount', 1, 1),
            ('本期付款前累计已付款', 'before_payment_paid_amount', 2, 0),
            ('本条申请付款金额', 'current_application_amount', 2, 1),
            ('本条确认产值金额', 'current_confirmed_output_amount', 3, 0),
            ('付款日期', 'payment_date', 3, 1),
            ('付款方式', 'payment_method', 4, 0),
            ('备注', 'remark', 5, 0),
        ]
        for label, key, row, col in field_defs:
            ttk.Label(grid, text=f'{label}:').grid(row=row, column=col * 2, sticky=tk.E, padx=3, pady=2)
            width = 52 if key == 'remark' else 22
            entry = ttk.Entry(grid, width=width)
            columnspan = 3 if key == 'remark' else 1
            entry.grid(row=row, column=col * 2 + 1, columnspan=columnspan, sticky=tk.EW, padx=3, pady=2)
            self.fields[key] = entry

        ttk.Label(grid, text='付款状态:').grid(row=4, column=2, sticky=tk.E, padx=3, pady=2)
        self.status_combo = ttk.Combobox(grid, width=20, state='readonly', values=tuple(PAYMENT_STATUS.keys()))
        self.status_combo.set('待审核')
        self.status_combo.grid(row=4, column=3, sticky=tk.W, padx=3, pady=2)

        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)

        file_frame = ttk.Frame(form_frame)
        file_frame.pack(fill=tk.X, pady=(6, 0))
        self.file_label = ttk.Label(file_frame, text='未选择附件')
        self.file_label.pack(side=tk.LEFT)
        ttk.Button(file_frame, text='选择附件', command=self.browse_file).pack(side=tk.LEFT, padx=5)

        button_frame = ttk.Frame(form_frame)
        button_frame.pack(fill=tk.X, pady=(6, 0))
        ttk.Button(button_frame, text='新增', command=self.on_add).pack(side=tk.LEFT, padx=2)
        ttk.Button(button_frame, text='保存', command=self.on_save).pack(side=tk.LEFT, padx=2)
        ttk.Button(button_frame, text='编辑', command=self.on_edit).pack(side=tk.LEFT, padx=2)
        ttk.Button(button_frame, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=2)
        ttk.Button(button_frame, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=2)

        list_frame = ttk.LabelFrame(main, text='产值付款记录', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        columns = (
            'payment_application_id', 'contract_no', 'contract_name',
            'project_period', 'payment_batch_no', 'before_confirmed',
            'before_paid', 'current_application', 'current_confirmed',
            'payment_date', 'payment_status',
        )
        headers = (
            'ID', '合同编号', '合同名称', '项目分期', '批次/期次',
            '付款前累计确认产值', '付款前累计已付款', '本条申请付款',
            '本条确认产值', '付款日期', '状态',
        )
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=12)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for col, header_text in zip(columns, headers):
            self.tree.heading(col, text=header_text)
            self.tree.column(col, width=110, anchor=tk.W)
        self.tree.column('payment_application_id', width=60, anchor=tk.CENTER)
        self.tree.column('contract_name', width=170)
        self.tree.column('project_period', width=160)
        self.tree.column('payment_status', width=80, anchor=tk.CENTER)

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)

    def refresh(self):
        self.load_contracts()
        selected_id = self.current_id
        for item in self.tree.get_children():
            self.tree.delete(item)

        for row in get_payment_rows(db):
            item_id = str(row['payment_application_id'])
            self.tree.insert(
                '',
                tk.END,
                iid=item_id,
                values=(
                    row['payment_application_id'],
                    row['contract_no'],
                    row['contract_name'],
                    format_project_period(row),
                    row['payment_batch_no'] or '',
                    format_money(row['before_payment_confirmed_output_amount']),
                    format_money(row['before_payment_paid_amount']),
                    format_money(row['current_application_amount']),
                    format_money(row['current_confirmed_output_amount']),
                    row['payment_date'] or '',
                    PAYMENT_STATUS_LABELS.get(row['payment_status'], '?'),
                ),
            )

        if selected_id and self.tree.exists(str(selected_id)):
            self.tree.selection_set(str(selected_id))
            self.tree.focus(str(selected_id))

    def load_contracts(self, selected_id=None):
        self._contract_options = get_contract_options(db)
        values = [option['label'] for option in self._contract_options]
        self.contract_combo['values'] = values
        if selected_id is not None:
            for option in self._contract_options:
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
        self.contract_combo.set('')
        for entry in self.fields.values():
            entry.delete(0, tk.END)
        self.status_combo.set('待审核')
        self.file_path = None
        self.file_id = None
        self.file_label.config(text='未选择附件')

    def on_add(self):
        self.current_id = None
        self.clear_form()
        self.load_contracts()

    def on_edit(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条付款记录')

    def on_select(self, event):
        selection = self.tree.selection()
        if not selection:
            return
        self.current_id = int(self.tree.item(selection[0])['values'][0])
        row = get_payment(db, self.current_id)
        if not row:
            return

        self.clear_form()
        self.load_contracts(row['contract_id'])
        for key, entry in self.fields.items():
            value = row.get(key)
            entry.insert(0, '' if value is None else str(value))
        self.status_combo.set(PAYMENT_STATUS_LABELS.get(row['payment_status'], '待审核'))
        self.file_id = row.get('file_id')
        if self.file_id:
            self.file_label.config(text=f'已选: {self.file_id}')

    def collect_form_values(self):
        values = {key: entry.get() for key, entry in self.fields.items()}
        values['contract_id'] = parse_contract_id(self.contract_combo.get())
        values['payment_status'] = PAYMENT_STATUS.get(self.status_combo.get(), 0)
        values['file_id'] = None if self.file_path else self.file_id
        return values

    def on_save(self):
        try:
            saved_id = save_contract_payment(db, self.collect_form_values(), self.current_id)
            if self.file_path:
                attachment = create_attachment_record(
                    self.file_path,
                    related_table='contract_payment',
                    related_id=saved_id,
                    description='产值付款附件',
                )
                self.file_id = str(attachment['attachment_id'])
                db.execute_write(
                    '''
                    UPDATE contract_payment
                    SET file_id = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE payment_application_id = ?
                    ''',
                    (self.file_id, saved_id),
                )
            self.current_id = saved_id
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc))
            return
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}')
            return

        messagebox.showinfo('成功', '产值付款记录已保存')
        self.refresh()

    def on_delete(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条付款记录')
            return
        if not messagebox.askyesno('确认删除', '确定删除选中的产值付款记录？'):
            return
        try:
            delete_contract_payment(db, self.current_id)
        except sqlite3.IntegrityError as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        self.current_id = None
        self.clear_form()
        self.refresh()
        messagebox.showinfo('成功', '产值付款记录已删除')
