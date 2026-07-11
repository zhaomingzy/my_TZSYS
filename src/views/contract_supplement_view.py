# ============================================================
# 补充合同台账 - 只读总览 + 独立录入窗口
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


SUPPLEMENT_TYPES = {'一般补充': 1, '金额调整': 2, '工期调整': 3, '其他': 9}
SUPPLEMENT_TYPE_LABELS = {value: key for key, value in SUPPLEMENT_TYPES.items()}
SUPPLEMENT_STATUS = {'生效': 1, '失效': 0}
SUPPLEMENT_STATUS_LABELS = {value: key for key, value in SUPPLEMENT_STATUS.items()}
YES_NO = {'是': 1, '否': 0}
YES_NO_LABELS = {value: key for key, value in YES_NO.items()}
DATE_PATTERN = re.compile(r'^\d{4}-\d{2}-\d{2}$')

NUMERIC_LIST_COLUMNS = {'supplement_id', 'supplement_amount'}
DATE_LIST_COLUMNS = {'sign_date', 'effective_date', 'created_at', 'updated_at'}


def parse_contract_id(contract_text):
    if not contract_text:
        return None
    try:
        return int(contract_text.split('ID:')[-1].rstrip(')'))
    except (ValueError, IndexError):
        return None


def parse_supplement_amount(amount_text):
    text = str(amount_text or '').strip()
    if text == '':
        return 0.0
    try:
        amount = float(text)
    except ValueError as exc:
        raise ValueError('补充金额必须是数字') from exc
    if amount < 0:
        raise ValueError('补充金额不能为负数')
    return amount


def validate_date_text(date_text, field_name):
    text = str(date_text or '').strip()
    if text and not DATE_PATTERN.match(text):
        raise ValueError(f'{field_name}建议使用 YYYY-MM-DD 格式')
    return text


def format_project_period(row):
    period_name = row.get('project_name') or ''
    if row.get('period_name'):
        period_name = f'{period_name} / {row["period_name"]}'
    if row.get('project_period_code'):
        period_name = f'{period_name} [{row["project_period_code"]}]'
    return period_name


def format_money(value):
    return f'{float(value or 0):,.2f}'


def get_contract_options(database):
    rows = database.execute_query(
        '''
        SELECT
            c.contract_id,
            c.project_period_id,
            c.contract_no,
            c.contract_name,
            p.project_name,
            p.period_name,
            p.project_period_code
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
            'project_period_id': row['project_period_id'],
            'label': (
                f'{row["contract_no"]} - {row["contract_name"]} / '
                f'{period_name} (ID:{row["contract_id"]})'
            ),
            'row': row,
        })
    return options


def get_contract_project_period_id(database, contract_id):
    rows = database.execute_query(
        'SELECT project_period_id FROM contract_master WHERE contract_id = ?',
        (contract_id,),
    )
    return rows[0]['project_period_id'] if rows else None


def normalize_supplement_values(database, values):
    contract_id = values.get('contract_id')
    if not contract_id:
        raise ValueError('请选择原合同')
    project_period_id = get_contract_project_period_id(database, contract_id)
    if not project_period_id:
        raise ValueError('原合同不存在')

    return {
        'contract_id': contract_id,
        'project_period_id': project_period_id,
        'supplement_no': str(values.get('supplement_no') or '').strip(),
        'supplement_name': str(values.get('supplement_name') or '').strip(),
        'supplement_type': int(values.get('supplement_type') or 1),
        'supplement_amount': parse_supplement_amount(values.get('supplement_amount')),
        'sign_date': validate_date_text(values.get('sign_date'), '签订日期'),
        'effective_date': validate_date_text(values.get('effective_date'), '生效日期'),
        'affects_origin_amount': int(values.get('affects_origin_amount', 1)),
        'file_id': values.get('file_id'),
        'status': int(values.get('status', 1)),
        'remark': str(values.get('remark') or '').strip(),
    }


def save_contract_supplement(database, values, supplement_id=None):
    data = normalize_supplement_values(database, values)
    old_contract_id = None
    if supplement_id is not None:
        old_rows = database.execute_query(
            'SELECT contract_id FROM contract_supplement WHERE supplement_id = ?',
            (supplement_id,),
        )
        old_contract_id = old_rows[0]['contract_id'] if old_rows else None

    params = (
        data['contract_id'],
        data['project_period_id'],
        data['supplement_no'],
        data['supplement_name'],
        data['supplement_type'],
        data['supplement_amount'],
        data['sign_date'],
        data['effective_date'],
        data['affects_origin_amount'],
        data['file_id'],
        data['status'],
        data['remark'],
    )
    if supplement_id is None:
        supplement_id = database.execute_write(
            '''
            INSERT INTO contract_supplement (
                contract_id, project_period_id, supplement_no, supplement_name,
                supplement_type, supplement_amount, sign_date, effective_date,
                affects_origin_amount, file_id, status, remark
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            params,
        )
    else:
        database.execute_write(
            '''
            UPDATE contract_supplement
            SET contract_id = ?,
                project_period_id = ?,
                supplement_no = ?,
                supplement_name = ?,
                supplement_type = ?,
                supplement_amount = ?,
                sign_date = ?,
                effective_date = ?,
                affects_origin_amount = ?,
                file_id = ?,
                status = ?,
                remark = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE supplement_id = ?
            ''',
            params + (supplement_id,),
        )

    database.refresh_contract_rollups(data['contract_id'])
    if old_contract_id and old_contract_id != data['contract_id']:
        database.refresh_contract_rollups(old_contract_id)
    return supplement_id


def delete_contract_supplement(database, supplement_id):
    rows = database.execute_query(
        'SELECT contract_id FROM contract_supplement WHERE supplement_id = ?',
        (supplement_id,),
    )
    database.execute_write(
        'DELETE FROM contract_supplement WHERE supplement_id = ?',
        (supplement_id,),
    )
    if rows:
        database.refresh_contract_rollups(rows[0]['contract_id'])


def get_contract_supplements(database):
    return database.execute_query(
        '''
        SELECT
            s.*,
            c.contract_no,
            c.contract_name,
            c.contract_amount_origin,
            c.contract_amount_dynamic,
            p.project_name,
            p.period_name,
            p.project_period_code,
            a.file_name,
            a.file_path,
            a.file_type,
            a.file_size
        FROM contract_supplement s
        JOIN contract_master c ON c.contract_id = s.contract_id
        JOIN project_period p ON p.project_period_id = s.project_period_id
        LEFT JOIN attachment a ON a.attachment_id = CAST(s.file_id AS INTEGER)
        ORDER BY s.supplement_id DESC
        '''
    )


def get_contract_supplement_detail(database, supplement_id):
    rows = database.execute_query(
        '''
        SELECT
            s.*,
            c.contract_no,
            c.contract_name,
            c.contract_amount_origin,
            c.contract_amount_dynamic,
            p.project_name,
            p.period_name,
            p.project_period_code,
            a.file_name,
            a.file_path,
            a.file_type,
            a.file_size
        FROM contract_supplement s
        JOIN contract_master c ON c.contract_id = s.contract_id
        JOIN project_period p ON p.project_period_id = s.project_period_id
        LEFT JOIN attachment a ON a.attachment_id = CAST(s.file_id AS INTEGER)
        WHERE s.supplement_id = ?
        ''',
        (supplement_id,),
    )
    return rows[0] if rows else None


def refresh_contract_dynamic_amount_stub(database, contract_id=None):
    return database.refresh_contract_rollups(contract_id)


def list_row_values(row, columns):
    values = []
    project_period = format_project_period(row)
    for column in columns:
        if column == 'project_period':
            values.append(project_period)
        elif column == 'supplement_type':
            values.append(SUPPLEMENT_TYPE_LABELS.get(row[column], ''))
        elif column == 'affects_origin_amount':
            values.append(YES_NO_LABELS.get(row[column], ''))
        elif column == 'status':
            values.append(SUPPLEMENT_STATUS_LABELS.get(row[column], ''))
        elif column == 'supplement_amount':
            values.append(format_money(row[column]))
        else:
            values.append('' if row[column] is None else row[column])
    return tuple(values)


def _parse_datetime_for_sort(value):
    text = str(value or '').strip()
    if not text:
        return datetime.min
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(text[:19] if fmt.endswith('%S') else text[:10], fmt)
        except ValueError:
            pass
    return datetime.min


def sort_supplement_rows(rows, column, descending=False):
    def normalized_value(row):
        value = row.get(column)
        if column == 'project_period':
            value = format_project_period(row)
        elif column == 'supplement_type':
            value = SUPPLEMENT_TYPE_LABELS.get(value, '')
        elif column == 'affects_origin_amount':
            value = YES_NO_LABELS.get(value, '')
        elif column == 'status':
            value = SUPPLEMENT_STATUS_LABELS.get(value, '')
        return value

    def sort_key(row):
        value = normalized_value(row)
        if column in NUMERIC_LIST_COLUMNS:
            try:
                return float(value or 0)
            except (TypeError, ValueError):
                return 0
        if column in DATE_LIST_COLUMNS:
            return _parse_datetime_for_sort(value)
        return str(value or '').casefold()

    present = []
    missing = []
    for row in rows:
        value = normalized_value(row)
        if value is None or str(value).strip() == '':
            missing.append(row)
        else:
            present.append(row)
    return sorted(present, key=sort_key, reverse=descending) + missing


class SupplementEntryDialog:
    def __init__(self, parent, on_saved, supplement_id=None):
        self.parent = parent
        self.on_saved = on_saved
        self.supplement_id = supplement_id
        self.existing_file_id = None
        self.file_path = None
        self.contract_options = []

        self.window = tk.Toplevel(parent)
        self.window.title('修改补充合同' if supplement_id else '新建补充合同')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.minsize(760, 300)

        main = ttk.Frame(self.window, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        form = ttk.LabelFrame(main, text='补充合同源数据', padding=10)
        form.pack(fill=tk.X)
        self.fields = {}
        definitions = [
            ('原合同', 0, 0), ('补充编号', 0, 1), ('补充名称', 0, 2),
            ('补充类型', 1, 0), ('补充金额', 1, 1), ('是否影响原金额', 1, 2),
            ('签订日期', 2, 0), ('生效日期', 2, 1), ('状态', 2, 2),
            ('备注', 3, 0),
        ]
        for label, row, col in definitions:
            ttk.Label(form, text=f'{label}:').grid(row=row, column=col * 2, sticky=tk.E, padx=4, pady=4)

        self.contract_combo = ttk.Combobox(form, width=34, state='readonly')
        self.contract_combo.grid(row=0, column=1, sticky=tk.EW, padx=4, pady=4)

        for label, row, col in (
            ('补充编号', 0, 1),
            ('补充名称', 0, 2),
            ('补充金额', 1, 1),
            ('签订日期', 2, 0),
            ('生效日期', 2, 1),
            ('备注', 3, 0),
        ):
            entry = ttk.Entry(form, width=22)
            columnspan = 5 if label == '备注' else 1
            entry.grid(row=row, column=col * 2 + 1, columnspan=columnspan, sticky=tk.EW, padx=4, pady=4)
            self.fields[label] = entry

        self.type_combo = ttk.Combobox(form, values=tuple(SUPPLEMENT_TYPES), width=20, state='readonly')
        self.type_combo.set('一般补充')
        self.type_combo.grid(row=1, column=1, sticky=tk.EW, padx=4, pady=4)

        self.affects_combo = ttk.Combobox(form, values=tuple(YES_NO), width=20, state='readonly')
        self.affects_combo.set('是')
        self.affects_combo.grid(row=1, column=5, sticky=tk.EW, padx=4, pady=4)

        self.status_combo = ttk.Combobox(form, values=tuple(SUPPLEMENT_STATUS), width=20, state='readonly')
        self.status_combo.set('生效')
        self.status_combo.grid(row=2, column=5, sticky=tk.EW, padx=4, pady=4)

        for col in (1, 3, 5):
            form.columnconfigure(col, weight=1)

        file_frame = ttk.Frame(main)
        file_frame.pack(fill=tk.X, pady=(10, 0))
        self.file_label = ttk.Label(file_frame, text='未选择附件')
        self.file_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(file_frame, text='选择附件', command=self.browse_file).pack(side=tk.LEFT, padx=4)

        action_frame = ttk.Frame(main)
        action_frame.pack(fill=tk.X, pady=(12, 0))
        ttk.Button(action_frame, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=4)
        ttk.Button(action_frame, text='取消', command=self.window.destroy).pack(side=tk.RIGHT, padx=4)

        self.load_contracts()
        if self.supplement_id:
            self.load_existing_supplement()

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

    def load_existing_supplement(self):
        row = get_contract_supplement_detail(db, self.supplement_id)
        if not row:
            messagebox.showerror('错误', '未找到要修改的补充合同记录', parent=self.window)
            self.window.destroy()
            return

        self.load_contracts(row['contract_id'])
        field_values = {
            '补充编号': row['supplement_no'],
            '补充名称': row['supplement_name'],
            '补充金额': row['supplement_amount'],
            '签订日期': row['sign_date'],
            '生效日期': row['effective_date'],
            '备注': row['remark'],
        }
        for label, value in field_values.items():
            entry = self.fields[label]
            entry.delete(0, tk.END)
            entry.insert(0, '' if value is None else str(value))
        self.type_combo.set(SUPPLEMENT_TYPE_LABELS.get(row['supplement_type'], '一般补充'))
        self.affects_combo.set(YES_NO_LABELS.get(row['affects_origin_amount'], '是'))
        self.status_combo.set(SUPPLEMENT_STATUS_LABELS.get(row['status'], '生效'))
        self.existing_file_id = row['file_id']
        if self.existing_file_id:
            attachment_name = row.get('file_name') or f'附件ID {self.existing_file_id}'
            self.file_label.config(text=f'当前附件: {attachment_name}')

    def browse_file(self):
        path = filedialog.askopenfilename(parent=self.window)
        if path:
            self.file_path = path
            self.file_label.config(text=f'已选: {os.path.basename(path)}')

    def collect_values(self):
        return {
            'contract_id': parse_contract_id(self.contract_combo.get()),
            'supplement_no': self.fields['补充编号'].get(),
            'supplement_name': self.fields['补充名称'].get(),
            'supplement_type': SUPPLEMENT_TYPES.get(self.type_combo.get(), 1),
            'supplement_amount': self.fields['补充金额'].get(),
            'sign_date': self.fields['签订日期'].get(),
            'effective_date': self.fields['生效日期'].get(),
            'affects_origin_amount': YES_NO.get(self.affects_combo.get(), 1),
            'file_id': self.existing_file_id,
            'status': SUPPLEMENT_STATUS.get(self.status_combo.get(), 1),
            'remark': self.fields['备注'].get(),
        }

    def on_save(self):
        try:
            values = self.collect_values()
            supplement_id = save_contract_supplement(db, values, self.supplement_id)
            if self.file_path:
                attachment = create_attachment_record(
                    self.file_path,
                    related_table='contract_supplement',
                    related_id=supplement_id,
                    description='补充合同附件',
                )
                db.execute_write(
                    '''
                    UPDATE contract_supplement
                    SET file_id = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE supplement_id = ?
                    ''',
                    (str(attachment['attachment_id']), supplement_id),
                )
                refresh_contract_dynamic_amount_stub(db, values['contract_id'])
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc), parent=self.window)
            return
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}', parent=self.window)
            return

        self.on_saved(supplement_id)
        self.window.destroy()


class ContractSupplementView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.detail_vars = {}
        self.sort_column = 'supplement_id'
        self.sort_descending = True
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        detail_frame = ttk.LabelFrame(main, text='补充合同详情', padding=10)
        detail_frame.pack(fill=tk.X, pady=(0, 10))
        self.build_detail_fields(detail_frame)

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(actions, text='新建', command=self.open_new_supplement).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(actions, text='修改', command=self.open_edit_supplement).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=4)

        list_frame = ttk.LabelFrame(main, text='补充合同清单', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        self.columns = (
            'supplement_id', 'supplement_no', 'supplement_name', 'contract_no',
            'contract_name', 'project_period', 'supplement_type', 'supplement_amount',
            'sign_date', 'effective_date', 'affects_origin_amount', 'status',
            'file_id', 'created_at', 'updated_at',
        )
        self.headers = (
            'ID', '补充编号', '补充名称', '原合同编号',
            '原合同名称', '项目分期', '补充类型', '补充金额',
            '签订日期', '生效日期', '影响原金额', '状态',
            '附件ID', '创建时间', '更新时间',
        )
        self.tree = ttk.Treeview(
            list_frame,
            columns=self.columns,
            show='headings',
            height=12,
            style='Supplement.Treeview',
        )
        style = ttk.Style(self.tree)
        style.configure('Supplement.Treeview.Heading', relief='solid', borderwidth=1)
        for column, header in zip(self.columns, self.headers):
            self.tree.heading(column, text=header, command=lambda col=column: self.on_sort(col))
            self.tree.column(column, width=110, anchor=tk.W, stretch=False)
        self.tree.column('supplement_id', width=60, anchor=tk.CENTER)
        self.tree.column('supplement_name', width=170)
        self.tree.column('contract_name', width=190)
        self.tree.column('project_period', width=190)
        self.tree.column('created_at', width=150)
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
                ('补充编号', 'supplement_no'), ('补充名称', 'supplement_name'), ('补充类型', 'supplement_type_label'),
                ('原合同编号', 'contract_no'), ('原合同名称', 'contract_name'), ('项目分期', 'project_period'),
                ('签订日期', 'sign_date'), ('生效日期', 'effective_date'), ('状态', 'status_label'),
                ('是否影响原金额', 'affects_origin_amount_label'), ('附件编号', 'file_id'), ('附件名称', 'file_name'),
            ]),
            ('金额与只读汇总', [
                ('补充金额', 'supplement_amount'), ('原合同原始金额', 'contract_amount_origin'), ('原合同动态金额', 'contract_amount_dynamic'),
                ('附件类型', 'file_type'), ('附件大小', 'file_size'), ('创建时间', 'created_at'), ('更新时间', 'updated_at'),
            ]),
        ]
        self.amount_keys = {'supplement_amount', 'contract_amount_origin', 'contract_amount_dynamic'}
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
            parent.columnconfigure(col, minsize=90)
        for col in (1, 3, 5, 7):
            parent.columnconfigure(col, weight=1, minsize=120)

    def refresh(self, selected_id=None):
        target_id = selected_id if selected_id is not None else self.current_id
        for item in self.tree.get_children():
            self.tree.delete(item)
        rows = sort_supplement_rows(
            get_contract_supplements(db),
            self.sort_column,
            self.sort_descending,
        )
        for column, header in zip(self.columns, self.headers):
            suffix = ''
            if column == self.sort_column:
                suffix = ' [降]' if self.sort_descending else ' [升]'
            self.tree.heading(column, text=header + suffix)

        selected_item = None
        for row in rows:
            item_id = self.tree.insert('', tk.END, values=list_row_values(row, self.columns))
            if row['supplement_id'] == target_id:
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
        row = get_contract_supplement_detail(db, self.current_id)
        if not row:
            self.clear_detail()
            return
        self.populate_detail(row)

    def populate_detail(self, row):
        detail_values = dict(row)
        detail_values.update({
            'project_period': format_project_period(row),
            'supplement_type_label': SUPPLEMENT_TYPE_LABELS.get(row['supplement_type'], ''),
            'affects_origin_amount_label': YES_NO_LABELS.get(row['affects_origin_amount'], ''),
            'status_label': SUPPLEMENT_STATUS_LABELS.get(row['status'], ''),
            'file_size': '' if row.get('file_size') is None else str(row['file_size']),
        })
        for key, variable in self.detail_vars.items():
            value = detail_values.get(key, '')
            variable.set(format_money(value) if key in self.amount_keys else ('' if value is None else str(value)))
        self.set_remark(row.get('remark'))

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

    def open_new_supplement(self):
        SupplementEntryDialog(self.parent, lambda supplement_id: self.refresh(supplement_id))

    def open_edit_supplement(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条补充合同记录')
            return
        SupplementEntryDialog(
            self.parent,
            lambda supplement_id: self.refresh(supplement_id),
            supplement_id=self.current_id,
        )

    def on_delete(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条补充合同记录')
            return
        if not messagebox.askyesno('确认删除', '确定删除选中的补充合同？'):
            return
        try:
            delete_contract_supplement(db, self.current_id)
        except sqlite3.IntegrityError as exc:
            messagebox.showerror('错误', f'删除失败，记录仍被引用: {exc}')
            return
        except Exception as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        self.refresh()
        messagebox.showinfo('成功', '补充合同已删除')
