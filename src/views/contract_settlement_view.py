# ============================================================
# 结算台账 - 只读详情 + 清单列表
# ============================================================

import os
import re
import sqlite3
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import create_attachment_record
from src.models.db_manager import db
from src.views.ui_theme import add_horizontal_scrollbar, autofit_treeview_columns


SETTLEMENT_STATUS = {'未结算': 0, '结算中': 1, '已结算': 2, '无需结算': 3}
SETTLEMENT_STATUS_LABELS = {value: key for key, value in SETTLEMENT_STATUS.items()}
DATE_PATTERN = re.compile(r'^\d{4}[-/]\d{1,2}[-/]\d{1,2}$')

LIST_COLUMNS = (
    'settlement_id',
    'settlement_no',
    'settlement_name',
    'contract_no',
    'contract_name',
    'project_period',
    'settlement_amount',
    'settlement_date',
    'updated_at',
)
LIST_HEADERS = (
    'ID',
    '结算编号',
    '结算名称',
    '原合同编号',
    '原合同名称',
    '项目分期',
    '结算金额',
    '结算日期',
    '更新时间',
)
NUMERIC_LIST_COLUMNS = {'settlement_id', 'settlement_amount'}
DATE_LIST_COLUMNS = {'settlement_date', 'created_at', 'updated_at'}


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


def parse_sort_datetime(value):
    text = str(value or '').strip()
    if not text:
        return None
    for candidate in (text, text.replace('/', '-')):
        try:
            return datetime.fromisoformat(candidate)
        except ValueError:
            pass
    return None


def sort_settlement_rows(rows, column, descending=False):
    def sort_key(row):
        value = row.get(column)
        if column in NUMERIC_LIST_COLUMNS:
            try:
                return (value is None, float(value or 0))
            except (TypeError, ValueError):
                return (True, 0)
        if column in DATE_LIST_COLUMNS:
            parsed = parse_sort_datetime(value)
            return (parsed is None, parsed or datetime.min, str(value or ''))
        return (value is None, str(value or '').casefold())

    return sorted(rows, key=sort_key, reverse=descending)


def settlement_list_values(row, columns=LIST_COLUMNS):
    values = []
    for column in columns:
        value = row.get(column)
        if column == 'settlement_amount':
            value = format_money(value)
        values.append('' if value is None else value)
    return tuple(values)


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


def sync_contract_settlement_status(database, contract_id):
    """A contract is settled whenever at least one settlement record exists."""
    rows = database.execute_query(
        'SELECT 1 FROM contract_settlement WHERE contract_id = ? LIMIT 1',
        (contract_id,),
    )
    master = database.execute_query(
        'SELECT settlement_required FROM contract_master WHERE contract_id = ?', (contract_id,)
    )
    master_status = (
        SETTLEMENT_STATUS['无需结算']
        if master and master[0]['settlement_required'] == 0
        else SETTLEMENT_STATUS['已结算'] if rows else SETTLEMENT_STATUS['未结算']
    )
    database.execute_write(
        'UPDATE contract_master SET settlement_status = ?, updated_at = CURRENT_TIMESTAMP WHERE contract_id = ?',
        (master_status, contract_id),
    )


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
            CASE s.settlement_status WHEN 0 THEN '未结算'
                WHEN 1 THEN '结算中' WHEN 2 THEN '已结算' WHEN 3 THEN '无需结算' ELSE '' END
                AS settlement_status_label,
            s.settlement_basis,
            s.file_id,
            s.remark,
            s.created_at,
            s.updated_at,
            c.contract_no,
            c.contract_name,
            COALESCE(p.project_name, '') AS project_name,
            COALESCE(p.period_name, '') AS period_name,
            COALESCE(p.project_name, '') ||
                CASE WHEN COALESCE(p.period_name, '') = ''
                    THEN '' ELSE ' / ' || p.period_name END
                AS project_period
        FROM contract_settlement s
        JOIN contract_master c ON c.contract_id = s.contract_id
        JOIN project_period p ON p.project_period_id = s.project_period_id
        ORDER BY s.settlement_id DESC
        '''
    )


def get_settlement_detail(database, settlement_id):
    rows = database.execute_query(
        '''
        SELECT
            s.*,
            CASE s.settlement_status WHEN 0 THEN '未结算'
                WHEN 1 THEN '结算中' WHEN 2 THEN '已结算' WHEN 3 THEN '无需结算' ELSE '' END
                AS settlement_status_label,
            c.contract_no,
            c.contract_name,
            c.contract_amount_origin,
            c.contract_amount_dynamic,
            c.settlement_amount AS contract_settlement_total,
            c.output_amount_confirmed,
            c.paid_amount,
            p.project_name,
            p.period_name,
            p.project_period_code,
            a.file_name AS attachment_name,
            a.file_path AS attachment_path,
            a.file_type AS attachment_type,
            a.file_size AS attachment_size,
            a.uploaded_at AS attachment_uploaded_at
        FROM contract_settlement s
        JOIN contract_master c ON c.contract_id = s.contract_id
        JOIN project_period p ON p.project_period_id = s.project_period_id
        LEFT JOIN attachment a
            ON a.attachment_id = CAST(s.file_id AS INTEGER)
           AND s.file_id GLOB '[0-9]*'
        WHERE s.settlement_id = ?
        ''',
        (settlement_id,),
    )
    return rows[0] if rows else None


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
        SETTLEMENT_STATUS['已结算'],
        values.get('settlement_basis', ''),
        values.get('file_id'),
        values.get('remark', ''),
    )

    old_contract_id = None
    if settlement_id:
        existing = database.execute_query(
            'SELECT contract_id FROM contract_settlement WHERE settlement_id = ?',
            (settlement_id,),
        )
        old_contract_id = existing[0]['contract_id'] if existing else None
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
    else:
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
    sync_contract_settlement_status(database, values['contract_id'])
    if old_contract_id and old_contract_id != values['contract_id']:
        database.refresh_contract_rollups(old_contract_id)
        sync_contract_settlement_status(database, old_contract_id)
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
        contract_id = rows[0]['contract_id']
        database.refresh_contract_rollups(contract_id)
        sync_contract_settlement_status(database, contract_id)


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


class SettlementEntryDialog:
    """结算源数据录入窗口；汇总值只在主页面展示。"""

    def __init__(self, parent, on_saved, settlement_id=None):
        self.parent = parent
        self.on_saved = on_saved
        self.settlement_id = settlement_id
        self.existing_file_id = None
        self.file_path = None
        self.contract_options = []

        self.window = tk.Toplevel(parent)
        self.window.title('修改结算台账' if settlement_id else '新建结算台账')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.minsize(760, 320)

        main = ttk.Frame(self.window, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        form = ttk.LabelFrame(main, text='结算源数据', padding=10)
        form.pack(fill=tk.X)
        self.fields = {}
        definitions = [
            ('合同选择', 0, 0), ('结算编号', 0, 1), ('结算名称', 0, 2),
            ('结算金额', 1, 0), ('结算日期', 1, 1),
        ]
        for label, row, col in definitions:
            ttk.Label(form, text=f'{label}:').grid(row=row, column=col * 2, sticky=tk.E, padx=4, pady=4)

        self.contract_combo = ttk.Combobox(form, width=30, state='readonly')
        self.contract_combo.grid(row=0, column=1, sticky=tk.EW, padx=4, pady=4)
        self.load_contracts()

        for label, row, col in definitions:
            if label == '合同选择':
                continue
            entry = ttk.Entry(form, width=22)
            entry.grid(row=row, column=col * 2 + 1, sticky=tk.EW, padx=4, pady=4)
            self.fields[label] = entry

        ttk.Label(form, text='结算依据:').grid(row=2, column=0, sticky=tk.NE, padx=4, pady=4)
        self.basis_text = tk.Text(form, height=4, width=40, wrap=tk.WORD, relief=tk.SOLID, borderwidth=1)
        self.basis_text.grid(row=2, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)
        ttk.Label(form, text='备注:').grid(row=3, column=0, sticky=tk.NE, padx=4, pady=4)
        self.remark_text = tk.Text(form, height=3, width=40, wrap=tk.WORD, relief=tk.SOLID, borderwidth=1)
        self.remark_text.grid(row=3, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)
        for col in (1, 3, 5):
            form.columnconfigure(col, weight=1)

        file_frame = ttk.Frame(main)
        file_frame.pack(fill=tk.X, pady=(10, 0))
        self.file_label = ttk.Label(file_frame, text='未选择结算附件')
        self.file_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(file_frame, text='选择附件', command=self.browse_file).pack(side=tk.LEFT, padx=4)

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X, pady=(12, 0))
        ttk.Button(actions, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=4)
        ttk.Button(actions, text='取消', command=self.window.destroy).pack(side=tk.RIGHT, padx=4)

        if self.settlement_id:
            self.load_existing_settlement()

    def load_contracts(self, selected_id=None):
        self.contract_options = get_contract_options(db)
        self.contract_combo['values'] = [option['label'] for option in self.contract_options]
        if selected_id is not None:
            for option in self.contract_options:
                if option['id'] == selected_id:
                    self.contract_combo.set(option['label'])
                    return
        if self.contract_options and not self.contract_combo.get():
            self.contract_combo.set(self.contract_options[0]['label'])

    def load_existing_settlement(self):
        row = get_settlement_detail(db, self.settlement_id)
        if not row:
            messagebox.showerror('错误', '未找到要修改的结算记录', parent=self.window)
            self.window.destroy()
            return
        self.load_contracts(row['contract_id'])
        values = {
            '结算编号': row['settlement_no'],
            '结算名称': row['settlement_name'],
            '结算金额': row['settlement_amount'],
            '结算日期': row['settlement_date'],
        }
        for label, value in values.items():
            self.fields[label].delete(0, tk.END)
            self.fields[label].insert(0, '' if value is None else str(value))
        self.basis_text.insert('1.0', row['settlement_basis'] or '')
        self.remark_text.insert('1.0', row['remark'] or '')
        self.existing_file_id = row['file_id']
        if self.existing_file_id:
            attachment = row['attachment_name'] or self.existing_file_id
            self.file_label.config(text=f'当前附件: {attachment}')

    def browse_file(self):
        path = filedialog.askopenfilename(parent=self.window)
        if path:
            self.file_path = path
            self.file_label.config(text=f'已选: {os.path.basename(path)}')

    def on_save(self):
        contract_id = parse_contract_id(self.contract_combo.get())
        settlement_no = self.fields['结算编号'].get().strip()
        settlement_name = self.fields['结算名称'].get().strip()
        if not contract_id:
            messagebox.showwarning('提示', '请选择合同', parent=self.window)
            return
        if not settlement_no or not settlement_name:
            messagebox.showwarning('提示', '结算编号和结算名称不能为空', parent=self.window)
            return
        try:
            settlement_amount = parse_settlement_amount(self.fields['结算金额'].get())
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc), parent=self.window)
            return
        settlement_date = self.fields['结算日期'].get().strip()
        if not is_basic_date_text(settlement_date):
            if not messagebox.askyesno('日期格式提醒', '建议使用 YYYY-MM-DD 格式，是否继续保存？', parent=self.window):
                return

        values = {
            'contract_id': contract_id,
            'settlement_no': settlement_no,
            'settlement_name': settlement_name,
            'settlement_amount': settlement_amount,
            'settlement_date': settlement_date,
            'settlement_status': SETTLEMENT_STATUS['已结算'],
            'settlement_basis': self.basis_text.get('1.0', tk.END).strip(),
            'file_id': self.existing_file_id,
            'remark': self.remark_text.get('1.0', tk.END).strip(),
        }
        try:
            saved_id = save_settlement(db, values, self.settlement_id)
            if self.file_path:
                attachment = create_attachment_record(
                    self.file_path,
                    related_table='contract_settlement',
                    related_id=saved_id,
                    description='结算台账附件',
                )
                db.execute_write(
                    'UPDATE contract_settlement SET file_id = ?, updated_at = CURRENT_TIMESTAMP WHERE settlement_id = ?',
                    (str(attachment['attachment_id']), saved_id),
                )
            db.refresh_contract_rollups(contract_id)
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}', parent=self.window)
            return

        self.on_saved(saved_id)
        self.window.destroy()


class ContractSettlementView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.detail_vars = {}
        self.sort_column = 'settlement_id'
        self.sort_descending = True
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        detail_frame = ttk.LabelFrame(main, text='结算详情', padding=10)
        detail_frame.pack(fill=tk.X, pady=(0, 10))
        self.build_detail_fields(detail_frame)

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(actions, text='新建', command=self.open_new_settlement).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(actions, text='修改', command=self.open_edit_settlement).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=4)

        list_frame = ttk.LabelFrame(main, text='结算清单', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)
        self.columns = LIST_COLUMNS
        self.headers = LIST_HEADERS
        self.tree = ttk.Treeview(
            list_frame,
            columns=self.columns,
            show='headings',
            height=12,
            style='Settlement.Treeview',
        )
        style = ttk.Style(self.tree)
        style.configure('Settlement.Treeview.Heading', relief='solid', borderwidth=1)
        for column, header in zip(self.columns, self.headers):
            self.tree.heading(column, text=header, command=lambda col=column: self.on_sort(col))
            self.tree.column(column, width=110, stretch=False)
        self.tree.column('settlement_id', width=60, anchor=tk.CENTER)
        self.tree.column('settlement_name', width=170)
        self.tree.column('contract_name', width=190)
        self.tree.column('project_period', width=180)
        self.tree.column('settlement_amount', width=110, anchor=tk.E)
        self.tree.column('updated_at', width=155)
        self.tree['displaycolumns'] = tuple(
            column for column in self.columns if column != 'settlement_id'
        )

        v_scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        v_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=v_scrollbar.set)
        add_horizontal_scrollbar(list_frame, self.tree)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)

    def build_detail_fields(self, parent):
        sections = [
            ('基础信息', [
                ('结算编号', 'settlement_no'), ('结算名称', 'settlement_name'),
                ('结算金额', 'settlement_amount'), ('结算日期', 'settlement_date'), ('附件编号', 'file_id'),
                ('原合同编号', 'contract_no'), ('原合同名称', 'contract_name'), ('项目名称', 'project_name'),
                ('分期名称', 'period_name'), ('分期编码', 'project_period_code'),
            ]),
            ('只读汇总', [
                ('原始金额', 'contract_amount_origin'), ('动态金额', 'contract_amount_dynamic'),
                ('合同结算汇总', 'contract_settlement_total'), ('确认产值', 'output_amount_confirmed'),
                ('已付金额', 'paid_amount'),
            ]),
            ('附件信息', [
                ('附件名称', 'attachment_name'), ('附件类型', 'attachment_type'), ('附件大小', 'attachment_size'),
                ('上传时间', 'attachment_uploaded_at'),
            ]),
            ('记录信息', [
                ('创建时间', 'created_at'), ('更新时间', 'updated_at'),
            ]),
        ]
        self.amount_keys = {
            'settlement_amount', 'contract_amount_origin', 'contract_amount_dynamic',
            'contract_settlement_total', 'output_amount_confirmed', 'paid_amount',
        }
        row_offset = 0
        for title, fields in sections:
            ttk.Label(parent, text=title).grid(row=row_offset, column=0, sticky=tk.W, pady=(4, 1))
            for index, (label, key) in enumerate(fields):
                row = row_offset + 1 + index // 4
                col = (index % 4) * 2
                ttk.Label(parent, text=f'{label}:').grid(row=row, column=col, sticky=tk.E, padx=4, pady=2)
                variable = tk.StringVar(value='')
                self.detail_vars[key] = variable
                ttk.Entry(parent, textvariable=variable, state='readonly', width=18).grid(
                    row=row,
                    column=col + 1,
                    sticky=tk.EW,
                    padx=4,
                    pady=2,
                )
            row_offset += 1 + (len(fields) + 3) // 4

        ttk.Label(parent, text='结算依据:').grid(row=row_offset, column=0, sticky=tk.NE, padx=4, pady=3)
        self.basis_text = tk.Text(parent, height=3, wrap=tk.WORD, relief=tk.SOLID, borderwidth=1)
        self.basis_text.grid(row=row_offset, column=1, columnspan=7, sticky=tk.EW, padx=4, pady=3)
        row_offset += 1
        ttk.Label(parent, text='备注:').grid(row=row_offset, column=0, sticky=tk.NE, padx=4, pady=3)
        self.remark_text = tk.Text(parent, height=2, wrap=tk.WORD, relief=tk.SOLID, borderwidth=1)
        self.remark_text.grid(row=row_offset, column=1, columnspan=7, sticky=tk.EW, padx=4, pady=3)
        for widget in (self.basis_text, self.remark_text):
            widget.configure(state=tk.DISABLED)
        for col in (1, 3, 5, 7):
            parent.columnconfigure(col, weight=1, minsize=120)

    def refresh(self, selected_id=None):
        for item in self.tree.get_children():
            self.tree.delete(item)
        rows = sort_settlement_rows(get_settlement_rows(db), self.sort_column, self.sort_descending)
        for column, header in zip(self.columns, self.headers):
            suffix = ''
            if column == self.sort_column:
                suffix = ' [降]' if self.sort_descending else ' [升]'
            self.tree.heading(column, text=header + suffix)

        selected_item = None
        target_id = selected_id if selected_id is not None else self.current_id
        for row in rows:
            item_id = self.tree.insert('', tk.END, values=settlement_list_values(row, self.columns))
            if row['settlement_id'] == target_id:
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
        selection = self.tree.selection()
        if not selection:
            return
        self.current_id = int(self.tree.item(selection[0])['values'][0])
        row = get_settlement_detail(db, self.current_id)
        if not row:
            self.clear_detail()
            return
        for key, variable in self.detail_vars.items():
            value = row.get(key)
            if key in self.amount_keys:
                variable.set(format_money(value))
            elif key == 'attachment_size' and value not in (None, ''):
                variable.set(str(value))
            else:
                variable.set('' if value is None else str(value))
        self.set_text(self.basis_text, row.get('settlement_basis'))
        self.set_text(self.remark_text, row.get('remark'))

    def set_text(self, widget, value):
        widget.configure(state=tk.NORMAL)
        widget.delete('1.0', tk.END)
        widget.insert('1.0', value or '')
        widget.configure(state=tk.DISABLED)

    def clear_detail(self):
        self.current_id = None
        for variable in self.detail_vars.values():
            variable.set('')
        self.set_text(self.basis_text, '')
        self.set_text(self.remark_text, '')

    def open_new_settlement(self):
        SettlementEntryDialog(self.parent, lambda settlement_id: self.refresh(settlement_id))

    def open_edit_settlement(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条结算记录')
            return
        SettlementEntryDialog(
            self.parent,
            lambda settlement_id: self.refresh(settlement_id),
            settlement_id=self.current_id,
        )

    def on_delete(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条结算记录')
            return
        if not messagebox.askyesno('确认删除', '确定删除所选结算记录？'):
            return
        try:
            delete_settlement(db, self.current_id)
        except Exception as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        self.refresh()
        messagebox.showinfo('成功', '结算记录已删除')
