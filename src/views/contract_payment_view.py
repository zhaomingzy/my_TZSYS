# ============================================================
# 产值付款台账 - 双口径付款申请记录
# ============================================================

import os
import sqlite3
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import create_attachment_record
from src.models.db_manager import db
from src.views.ui_theme import add_horizontal_scrollbar, autofit_treeview_columns


PAYMENT_STATUS = {'待审核': 0, '审核中': 1, '已付款': 2, '已驳回': 3}
PAYMENT_STATUS_LABELS = {value: key for key, value in PAYMENT_STATUS.items()}

LIST_COLUMNS = (
    'payment_application_id',
    'contract_no',
    'contract_name',
    'project_period',
    'payment_batch_no',
    'before_payment_confirmed_output_amount',
    'before_payment_paid_amount',
    'current_application_amount',
    'current_confirmed_output_amount',
    'payment_date',
    'payment_status_label',
    'updated_at',
)
LIST_HEADERS = (
    'ID',
    '合同编号',
    '合同名称',
    '项目分期',
    '批次/期次',
    '付款前累计确认产值',
    '付款前累计已付款',
    '本条申请付款',
    '本条确认产值',
    '付款日期',
    '状态',
    '更新时间',
)
NUMERIC_LIST_COLUMNS = {
    'payment_application_id',
    'before_payment_confirmed_output_amount',
    'before_payment_paid_amount',
    'current_application_amount',
    'current_confirmed_output_amount',
}
DATE_LIST_COLUMNS = {'payment_date', 'updated_at'}
DETAIL_AMOUNT_KEYS = {
    'before_payment_confirmed_output_amount',
    'before_payment_paid_amount',
    'current_application_amount',
    'current_confirmed_output_amount',
    'contract_paid_amount',
    'contract_output_amount_confirmed',
}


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


def parse_sort_datetime(value):
    if not value:
        return datetime.min
    text = str(value)
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(text[:19 if ' ' in fmt else 10], fmt)
        except ValueError:
            continue
    return datetime.min


def payment_list_values(row, columns=LIST_COLUMNS):
    values = []
    for column in columns:
        if column == 'project_period':
            values.append(format_project_period(row))
        elif column == 'payment_status_label':
            values.append(PAYMENT_STATUS_LABELS.get(row.get('payment_status'), '?'))
        elif column in NUMERIC_LIST_COLUMNS and column != 'payment_application_id':
            values.append(format_money(row.get(column)))
        else:
            values.append('' if row.get(column) is None else row.get(column))
    return tuple(values)


def sort_payment_rows(rows, column, descending=False):
    def sort_key(row):
        if column == 'project_period':
            return format_project_period(row)
        if column == 'payment_status_label':
            return PAYMENT_STATUS_LABELS.get(row.get('payment_status'), '')
        if column in NUMERIC_LIST_COLUMNS:
            return float(row.get(column) or 0)
        if column in DATE_LIST_COLUMNS:
            return parse_sort_datetime(row.get(column))
        return str(row.get(column) or '').lower()

    return sorted(rows, key=sort_key, reverse=descending)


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
               pay.file_id, pay.remark, pay.created_at, pay.updated_at,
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


def get_payment_detail(database, payment_application_id):
    rows = database.execute_query(
        '''
        SELECT pay.payment_application_id, pay.contract_id, pay.project_period_id,
               pay.payment_batch_no,
               pay.before_payment_confirmed_output_amount,
               pay.before_payment_paid_amount,
               pay.current_application_amount,
               pay.current_confirmed_output_amount,
               pay.payment_date, pay.payment_method, pay.payment_status,
               pay.file_id, pay.remark, pay.created_at, pay.updated_at,
               c.contract_no, c.contract_name,
               c.paid_amount AS contract_paid_amount,
               c.output_amount_confirmed AS contract_output_amount_confirmed,
               p.project_name, p.period_name, p.project_period_code,
               a.file_name AS attachment_name,
               a.file_path AS attachment_path,
               a.uploaded_at AS attachment_uploaded_at
        FROM contract_payment pay
        JOIN contract_master c ON c.contract_id = pay.contract_id
        JOIN project_period p ON p.project_period_id = pay.project_period_id
        LEFT JOIN attachment a ON CAST(a.attachment_id AS TEXT) = pay.file_id
        WHERE pay.payment_application_id = ?
        ''',
        (payment_application_id,),
    )
    if not rows:
        return None
    row = rows[0]
    row['project_period'] = format_project_period(row)
    row['payment_status_label'] = PAYMENT_STATUS_LABELS.get(row.get('payment_status'), '?')
    return row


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

    old_rows = database.execute_query(
        'SELECT contract_id FROM contract_payment WHERE payment_application_id = ?',
        (payment_application_id,),
    )
    old_contract_id = old_rows[0]['contract_id'] if old_rows else None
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
    if old_contract_id and old_contract_id != data['contract_id']:
        database.refresh_contract_rollups(old_contract_id)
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


class PaymentEntryDialog:
    def __init__(self, parent, on_saved, payment_application_id=None):
        self.parent = parent
        self.on_saved = on_saved
        self.payment_application_id = payment_application_id
        self.file_path = None
        self.file_id = None
        self.contract_options = get_contract_options(db)

        self.window = tk.Toplevel(parent)
        self.window.title('修改产值付款' if payment_application_id else '新建产值付款')
        self.window.geometry('720x380')
        self.window.transient(parent)
        self.window.grab_set()

        self._setup_ui()
        if payment_application_id:
            self.load_payment(payment_application_id)
        elif self.contract_options:
            self.contract_combo.current(0)

    def _setup_ui(self):
        main = ttk.Frame(self.window, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        ttk.Label(main, text='合同:').grid(row=0, column=0, sticky=tk.E, padx=4, pady=4)
        self.contract_combo = ttk.Combobox(
            main,
            values=[option['label'] for option in self.contract_options],
            state='readonly',
            width=62,
        )
        self.contract_combo.grid(row=0, column=1, columnspan=3, sticky=tk.EW, padx=4, pady=4)

        self.fields = {}
        field_defs = [
            ('付款批次/期次', 'payment_batch_no', 1, 0),
            ('本期付款前累计已确认产值', 'before_payment_confirmed_output_amount', 1, 1),
            ('本期付款前累计已付款', 'before_payment_paid_amount', 2, 0),
            ('本条申请付款金额', 'current_application_amount', 2, 1),
            ('本条确认产值金额', 'current_confirmed_output_amount', 3, 0),
            ('付款日期', 'payment_date', 3, 1),
            ('付款方式', 'payment_method', 4, 0),
        ]
        for label, key, row, col in field_defs:
            ttk.Label(main, text=f'{label}:').grid(row=row, column=col * 2, sticky=tk.E, padx=4, pady=4)
            entry = ttk.Entry(main, width=24)
            entry.grid(row=row, column=col * 2 + 1, sticky=tk.EW, padx=4, pady=4)
            self.fields[key] = entry

        ttk.Label(main, text='付款状态:').grid(row=4, column=2, sticky=tk.E, padx=4, pady=4)
        self.status_combo = ttk.Combobox(main, values=tuple(PAYMENT_STATUS.keys()), state='readonly', width=22)
        self.status_combo.set('待审核')
        self.status_combo.grid(row=4, column=3, sticky=tk.W, padx=4, pady=4)

        ttk.Label(main, text='备注:').grid(row=5, column=0, sticky=tk.NE, padx=4, pady=4)
        self.remark_text = tk.Text(main, height=4, wrap=tk.WORD)
        self.remark_text.grid(row=5, column=1, columnspan=3, sticky=tk.EW, padx=4, pady=4)

        file_frame = ttk.Frame(main)
        file_frame.grid(row=6, column=0, columnspan=4, sticky=tk.EW, pady=(8, 0))
        self.file_label = ttk.Label(file_frame, text='未选择附件')
        self.file_label.pack(side=tk.LEFT)
        ttk.Button(file_frame, text='选择附件', command=self.browse_file).pack(side=tk.LEFT, padx=8)

        button_frame = ttk.Frame(main)
        button_frame.grid(row=7, column=0, columnspan=4, sticky=tk.E, pady=(14, 0))
        ttk.Button(button_frame, text='取消', command=self.window.destroy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(button_frame, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=4)

        main.columnconfigure(1, weight=1)
        main.columnconfigure(3, weight=1)

    def load_payment(self, payment_application_id):
        row = get_payment(db, payment_application_id)
        if not row:
            messagebox.showerror('错误', '付款记录不存在或已被删除', parent=self.window)
            self.window.destroy()
            return
        self.select_contract(row['contract_id'])
        for key, entry in self.fields.items():
            entry.delete(0, tk.END)
            entry.insert(0, '' if row.get(key) is None else str(row.get(key)))
        self.status_combo.set(PAYMENT_STATUS_LABELS.get(row.get('payment_status'), '待审核'))
        self.remark_text.delete('1.0', tk.END)
        self.remark_text.insert('1.0', row.get('remark') or '')
        self.file_id = row.get('file_id')
        if self.file_id:
            self.file_label.config(text=f'已选: {self.file_id}')

    def select_contract(self, contract_id):
        for index, option in enumerate(self.contract_options):
            if option['id'] == contract_id:
                self.contract_combo.current(index)
                return

    def browse_file(self):
        path = filedialog.askopenfilename(parent=self.window)
        if path:
            self.file_path = path
            self.file_label.config(text=f'已选: {os.path.basename(path)}')

    def collect_values(self):
        values = {key: entry.get() for key, entry in self.fields.items()}
        values['contract_id'] = parse_contract_id(self.contract_combo.get())
        values['payment_status'] = PAYMENT_STATUS.get(self.status_combo.get(), 0)
        values['remark'] = self.remark_text.get('1.0', tk.END).strip()
        values['file_id'] = None if self.file_path else self.file_id
        return values

    def on_save(self):
        try:
            saved_id = save_contract_payment(db, self.collect_values(), self.payment_application_id)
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
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc), parent=self.window)
            return
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}', parent=self.window)
            return

        self.on_saved(saved_id)
        self.window.destroy()


class ContractPaymentView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.detail_vars = {}
        self.sort_column = 'payment_application_id'
        self.sort_descending = True
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        detail_frame = ttk.LabelFrame(main, text='产值付款详情', padding=10)
        detail_frame.pack(fill=tk.X, pady=(0, 10))
        self.build_detail_fields(detail_frame)

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(actions, text='新建', command=self.open_new_payment).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(actions, text='修改', command=self.open_edit_payment).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=4)

        list_frame = ttk.LabelFrame(main, text='产值付款清单', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        self.tree = ttk.Treeview(list_frame, columns=LIST_COLUMNS, show='headings', height=12, style='Payment.Treeview')
        for col, header_text in zip(LIST_COLUMNS, LIST_HEADERS):
            self.tree.heading(col, text=header_text, command=lambda column=col: self.on_sort(column))
            self.tree.column(col, width=115, anchor=tk.W, stretch=False)
        style = ttk.Style(self.tree)
        style.configure('Payment.Treeview.Heading', relief='solid', borderwidth=1)
        self.tree.column('payment_application_id', width=60, anchor=tk.CENTER)
        self.tree.column('contract_name', width=180)
        self.tree.column('project_period', width=180)
        self.tree.column('updated_at', width=150)

        vertical_scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        vertical_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=vertical_scrollbar.set)
        add_horizontal_scrollbar(list_frame, self.tree)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)

    def build_detail_fields(self, parent):
        sections = [
            ('基础信息', [
                ('付款ID', 'payment_application_id'), ('合同编号', 'contract_no'), ('合同名称', 'contract_name'),
                ('项目分期', 'project_period'), ('付款批次/期次', 'payment_batch_no'), ('付款状态', 'payment_status_label'),
                ('付款日期', 'payment_date'), ('付款方式', 'payment_method'),
            ]),
            ('双口径金额', [
                ('付款前累计确认产值', 'before_payment_confirmed_output_amount'),
                ('付款前累计已付款', 'before_payment_paid_amount'),
                ('本条申请付款', 'current_application_amount'),
                ('本条确认产值', 'current_confirmed_output_amount'),
            ]),
            ('汇总结果', [
                ('合同累计已付款', 'contract_paid_amount'),
                ('合同累计确认产值', 'contract_output_amount_confirmed'),
            ]),
            ('附件与记录', [
                ('附件ID', 'file_id'), ('附件名称', 'attachment_name'), ('附件路径', 'attachment_path'),
                ('附件上传时间', 'attachment_uploaded_at'), ('创建时间', 'created_at'), ('更新时间', 'updated_at'),
            ]),
        ]

        row_offset = 0
        for title, fields in sections:
            ttk.Label(parent, text=title).grid(row=row_offset, column=0, sticky=tk.W, pady=(4, 1))
            for index, (label, key) in enumerate(fields):
                row = row_offset + 1 + index // 4
                col = (index % 4) * 2
                ttk.Label(parent, text=f'{label}:').grid(row=row, column=col, sticky=tk.E, padx=4, pady=2)
                value = tk.StringVar(value='')
                self.detail_vars[key] = value
                ttk.Entry(parent, textvariable=value, state='readonly', width=18).grid(
                    row=row,
                    column=col + 1,
                    sticky=tk.EW,
                    padx=4,
                    pady=2,
                )
            row_offset += 1 + (len(fields) + 3) // 4

        ttk.Label(parent, text='备注:').grid(row=row_offset, column=0, sticky=tk.NE, padx=4, pady=3)
        remark_frame = ttk.Frame(parent)
        remark_frame.grid(row=row_offset, column=1, columnspan=7, sticky=tk.EW, padx=4, pady=3)
        self.remark_text = tk.Text(remark_frame, height=3, wrap=tk.WORD, relief=tk.SOLID, borderwidth=1)
        self.remark_text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        remark_scrollbar = ttk.Scrollbar(remark_frame, orient=tk.VERTICAL, command=self.remark_text.yview)
        remark_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.remark_text.configure(yscrollcommand=remark_scrollbar.set, state=tk.DISABLED)

        for col in (0, 2, 4, 6):
            parent.columnconfigure(col, minsize=95)
        for col in (1, 3, 5, 7):
            parent.columnconfigure(col, weight=1, minsize=130)

    def refresh(self, selected_id=None):
        refresh_contract_payment_summary(db)
        target_id = selected_id if selected_id is not None else self.current_id
        for item in self.tree.get_children():
            self.tree.delete(item)

        rows = sort_payment_rows(get_payment_rows(db), self.sort_column, self.sort_descending)
        for column, header in zip(LIST_COLUMNS, LIST_HEADERS):
            suffix = ''
            if column == self.sort_column:
                suffix = ' [降]' if self.sort_descending else ' [升]'
            self.tree.heading(column, text=header + suffix)

        selected_item = None
        for row in rows:
            item_id = self.tree.insert('', tk.END, values=payment_list_values(row))
            if row['payment_application_id'] == target_id:
                selected_item = item_id
        autofit_treeview_columns(self.tree)

        if selected_item:
            self.tree.selection_set(selected_item)
            self.tree.focus(selected_item)
            self.on_select(None)
        else:
            self.clear_detail()

    def on_sort(self, column):
        if self.sort_column == column:
            self.sort_descending = not self.sort_descending
        else:
            self.sort_column = column
            self.sort_descending = column in NUMERIC_LIST_COLUMNS or column in DATE_LIST_COLUMNS
        self.refresh()

    def on_select(self, _event):
        selected = self.tree.selection()
        if not selected:
            return
        self.current_id = int(self.tree.item(selected[0])['values'][0])
        detail = get_payment_detail(db, self.current_id)
        if not detail:
            self.clear_detail()
            return

        for key, variable in self.detail_vars.items():
            value = detail.get(key)
            if key in DETAIL_AMOUNT_KEYS:
                variable.set(format_money(value))
            else:
                variable.set('' if value is None else str(value))
        self.set_remark(detail.get('remark'))

    def set_remark(self, value):
        self.remark_text.configure(state=tk.NORMAL)
        self.remark_text.delete('1.0', tk.END)
        self.remark_text.insert('1.0', value or '')
        self.remark_text.configure(state=tk.DISABLED)

    def clear_detail(self):
        self.current_id = None
        for variable in self.detail_vars.values():
            variable.set('')
        self.set_remark('')

    def open_new_payment(self):
        PaymentEntryDialog(self.parent, lambda payment_id: self.refresh(payment_id))

    def open_edit_payment(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条付款记录')
            return
        PaymentEntryDialog(
            self.parent,
            lambda payment_id: self.refresh(payment_id),
            payment_application_id=self.current_id,
        )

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
        self.refresh()
        messagebox.showinfo('成功', '产值付款记录已删除')
