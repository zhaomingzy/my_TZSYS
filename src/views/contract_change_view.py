# ============================================================
# 变更签证台账 - 只读总览 + 独立录入窗口
# ============================================================

import os
import sqlite3
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import create_attachment_record
from src.models.db_manager import db
from src.views.ui_theme import add_horizontal_scrollbar, autofit_treeview_columns


APPROVAL_STATUS = {'待审批': 0, '审批中': 1, '已通过': 2, '已驳回': 3}
APPROVAL_STATUS_LABELS = {value: key for key, value in APPROVAL_STATUS.items()}

NUMERIC_LIST_COLUMNS = {'change_id', 'change_amount'}
DATE_LIST_COLUMNS = {'sign_date', 'created_at', 'updated_at'}


def parse_contract_id(contract_text):
    if not contract_text:
        return None
    try:
        return int(contract_text.split('ID:')[-1].rstrip(')'))
    except (ValueError, IndexError):
        return None


def parse_change_amount(amount_text):
    try:
        return float(str(amount_text or '').strip() or 0)
    except ValueError as exc:
        raise ValueError('增减金额必须是数字，正数代表增加，负数代表减少') from exc


def format_money(value):
    return f'{float(value or 0):,.2f}'


def format_project_period(row):
    project_period = row.get('project_name') or ''
    if row.get('period_name'):
        project_period = f'{project_period} / {row["period_name"]}'
    if row.get('project_period_code'):
        project_period = f'{project_period} [{row["project_period_code"]}]'
    return project_period


def build_contract_label(row):
    return (
        f'{row.get("contract_no") or ""} - {row.get("contract_name") or ""} / '
        f'{format_project_period(row)} (ID:{row["contract_id"]})'
    )


def get_contract_options(database):
    rows = database.execute_query(
        '''
        SELECT
            c.contract_id,
            c.contract_no,
            c.contract_name,
            c.project_period_id,
            p.project_name,
            p.period_name,
            p.project_period_code
        FROM contract_master c
        JOIN project_period p ON p.project_period_id = c.project_period_id
        ORDER BY c.contract_no, c.contract_id
        '''
    )
    return [
        {
            'id': row['contract_id'],
            'project_period_id': row['project_period_id'],
            'label': build_contract_label(row),
            'row': row,
        }
        for row in rows
    ]


def get_contract_project_period_id(database, contract_id):
    rows = database.execute_query(
        'SELECT project_period_id FROM contract_master WHERE contract_id = ?',
        (contract_id,),
    )
    return rows[0]['project_period_id'] if rows else None


def normalize_change_values(database, values):
    contract_id = values.get('contract_id')
    if not contract_id:
        raise ValueError('请选择原合同')
    project_period_id = get_contract_project_period_id(database, contract_id)
    if not project_period_id:
        raise ValueError('原合同不存在')

    return {
        'contract_id': contract_id,
        'project_period_id': project_period_id,
        'change_no': str(values.get('change_no') or '').strip(),
        'change_name': str(values.get('change_name') or '').strip(),
        'change_content': str(values.get('change_content') or '').strip(),
        'change_amount': parse_change_amount(values.get('change_amount')),
        'sign_date': str(values.get('sign_date') or '').strip(),
        'approval_status': int(values.get('approval_status', 0)),
        'file_id': values.get('file_id'),
        'remark': str(values.get('remark') or '').strip(),
    }


def save_contract_change(database, values, change_id=None):
    data = normalize_change_values(database, values)
    params = (
        data['contract_id'],
        data['project_period_id'],
        data['change_no'],
        data['change_name'],
        data['change_content'],
        data['change_amount'],
        data['sign_date'],
        data['approval_status'],
        data['file_id'],
        data['remark'],
    )
    if change_id is None:
        change_id = database.execute_write(
            '''
            INSERT INTO contract_change (
                contract_id, project_period_id, change_no, change_name,
                change_content, change_amount, sign_date, approval_status,
                file_id, remark
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            params,
        )
    else:
        database.execute_write(
            '''
            UPDATE contract_change
            SET contract_id = ?,
                project_period_id = ?,
                change_no = ?,
                change_name = ?,
                change_content = ?,
                change_amount = ?,
                sign_date = ?,
                approval_status = ?,
                file_id = ?,
                remark = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE change_id = ?
            ''',
            params + (change_id,),
        )
    database.refresh_contract_rollups(data['contract_id'])
    return change_id


def delete_contract_change(database, change_id):
    rows = database.execute_query(
        'SELECT contract_id FROM contract_change WHERE change_id = ?',
        (change_id,),
    )
    database.execute_write('DELETE FROM contract_change WHERE change_id = ?', (change_id,))
    if rows:
        database.refresh_contract_rollups(rows[0]['contract_id'])


def get_contract_change_rows(database):
    return database.execute_query(
        '''
        SELECT
            ch.change_id,
            ch.contract_id,
            ch.project_period_id,
            ch.change_no,
            ch.change_name,
            ch.change_content,
            ch.change_amount,
            ch.sign_date,
            ch.approval_status,
            ch.file_id,
            ch.remark,
            ch.created_at,
            ch.updated_at,
            c.contract_no,
            c.contract_name,
            p.project_name,
            p.period_name,
            p.project_period_code,
            a.file_name AS attachment_name
        FROM contract_change ch
        JOIN contract_master c ON c.contract_id = ch.contract_id
        JOIN project_period p ON p.project_period_id = ch.project_period_id
        LEFT JOIN attachment a ON CAST(a.attachment_id AS TEXT) = ch.file_id
        ORDER BY ch.change_id DESC
        '''
    )


def get_contract_change_detail(database, change_id):
    rows = database.execute_query(
        '''
        SELECT
            ch.*,
            c.contract_no,
            c.contract_name,
            c.contract_amount_origin,
            c.contract_amount_dynamic,
            p.project_name,
            p.period_name,
            p.project_period_code,
            a.file_name AS attachment_name,
            a.file_path AS attachment_path,
            a.file_size AS attachment_size,
            a.uploaded_at AS attachment_uploaded_at
        FROM contract_change ch
        JOIN contract_master c ON c.contract_id = ch.contract_id
        JOIN project_period p ON p.project_period_id = ch.project_period_id
        LEFT JOIN attachment a ON CAST(a.attachment_id AS TEXT) = ch.file_id
        WHERE ch.change_id = ?
        ''',
        (change_id,),
    )
    return rows[0] if rows else None


def calculate_contract_change_total(database, contract_id, approved_only=True):
    sql = 'SELECT COALESCE(SUM(change_amount), 0) AS total FROM contract_change WHERE contract_id = ?'
    params = [contract_id]
    if approved_only:
        sql += ' AND approval_status = ?'
        params.append(APPROVAL_STATUS['已通过'])
    return float(database.execute_query(sql, tuple(params))[0]['total'] or 0)


def sort_change_rows(rows, column, descending=False):
    def display_value(row, key):
        if key == 'project_period':
            return format_project_period(row)
        if key == 'approval_status':
            return APPROVAL_STATUS_LABELS.get(row.get('approval_status'), '')
        if key == 'attachment_name':
            return row.get('attachment_name') or (f'附件ID {row["file_id"]}' if row.get('file_id') else '')
        return row.get(key)

    def parse_date(value):
        if not value:
            return datetime.min
        text = str(value)
        for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
            try:
                return datetime.strptime(text[:19] if fmt.endswith('%S') else text[:10], fmt)
            except ValueError:
                continue
        return datetime.min

    def sort_key(row):
        value = display_value(row, column)
        if column in NUMERIC_LIST_COLUMNS:
            try:
                return (value is None, float(value or 0))
            except (TypeError, ValueError):
                return (True, 0)
        if column in DATE_LIST_COLUMNS:
            return (value is None, parse_date(value))
        return (value is None, str(value or '').casefold())

    return sorted(rows, key=sort_key, reverse=descending)


class ContractChangeEntryDialog:
    def __init__(self, parent, on_saved, change_id=None):
        self.parent = parent
        self.on_saved = on_saved
        self.change_id = change_id
        self.existing_file_id = None
        self.file_path = None

        self.window = tk.Toplevel(parent)
        self.window.title('修改变更签证' if change_id else '新建变更签证')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.minsize(760, 360)

        main = ttk.Frame(self.window, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        form = ttk.LabelFrame(main, text='变更签证源数据', padding=10)
        form.pack(fill=tk.X)
        self.fields = {}

        ttk.Label(form, text='原合同:').grid(row=0, column=0, sticky=tk.E, padx=4, pady=4)
        self.contract_combo = ttk.Combobox(form, width=64, state='readonly')
        self.contract_combo.grid(row=0, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)
        self.load_contracts()

        definitions = [
            ('签证编号', 1, 0), ('签证名称', 1, 1), ('签证日期', 1, 2),
            ('增减金额', 2, 0), ('审批状态', 2, 1), ('备注', 2, 2),
        ]
        for label, row, col in definitions:
            ttk.Label(form, text=f'{label}:').grid(row=row, column=col * 2, sticky=tk.E, padx=4, pady=4)

        for label, row, col in definitions:
            if label == '审批状态':
                combo = ttk.Combobox(form, width=20, state='readonly', values=tuple(APPROVAL_STATUS.keys()))
                combo.set('待审批')
                combo.grid(row=row, column=col * 2 + 1, sticky=tk.EW, padx=4, pady=4)
                self.fields[label] = combo
            else:
                entry = ttk.Entry(form, width=22)
                entry.grid(row=row, column=col * 2 + 1, sticky=tk.EW, padx=4, pady=4)
                self.fields[label] = entry

        ttk.Label(form, text='变更内容:').grid(row=3, column=0, sticky=tk.NE, padx=4, pady=4)
        self.change_content_text = tk.Text(form, width=78, height=5, wrap=tk.WORD)
        self.change_content_text.grid(row=3, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)

        for col in (1, 3, 5):
            form.columnconfigure(col, weight=1)

        file_frame = ttk.Frame(main)
        file_frame.pack(fill=tk.X, pady=(10, 0))
        self.file_label = ttk.Label(file_frame, text='未选择附件')
        self.file_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(file_frame, text='选择附件', command=self.browse_file).pack(side=tk.LEFT, padx=4)

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X, pady=(12, 0))
        ttk.Button(actions, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=4)
        ttk.Button(actions, text='取消', command=self.window.destroy).pack(side=tk.RIGHT, padx=4)

        if self.change_id:
            self.load_existing_change()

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

    def load_existing_change(self):
        row = get_contract_change_detail(db, self.change_id)
        if not row:
            messagebox.showerror('错误', '未找到要修改的变更签证记录', parent=self.window)
            self.window.destroy()
            return
        self.load_contracts(row['contract_id'])
        values = {
            '签证编号': row['change_no'],
            '签证名称': row['change_name'],
            '签证日期': row['sign_date'],
            '增减金额': row['change_amount'],
            '备注': row['remark'],
        }
        for label, value in values.items():
            self.fields[label].delete(0, tk.END)
            self.fields[label].insert(0, '' if value is None else str(value))
        self.fields['审批状态'].set(APPROVAL_STATUS_LABELS.get(row['approval_status'], '待审批'))
        self.change_content_text.delete('1.0', tk.END)
        self.change_content_text.insert('1.0', row['change_content'] or '')
        self.existing_file_id = row['file_id']
        if self.existing_file_id:
            attachment_name = row.get('attachment_name') or f'附件ID {self.existing_file_id}'
            self.file_label.config(text=f'当前附件: {attachment_name}')

    def browse_file(self):
        path = filedialog.askopenfilename(parent=self.window)
        if path:
            self.file_path = path
            self.file_label.config(text=f'已选: {os.path.basename(path)}')

    def collect_values(self):
        return {
            'contract_id': parse_contract_id(self.contract_combo.get()),
            'change_no': self.fields['签证编号'].get(),
            'change_name': self.fields['签证名称'].get(),
            'change_content': self.change_content_text.get('1.0', tk.END),
            'change_amount': self.fields['增减金额'].get(),
            'sign_date': self.fields['签证日期'].get(),
            'approval_status': APPROVAL_STATUS.get(self.fields['审批状态'].get(), 0),
            'file_id': None if self.file_path else self.existing_file_id,
            'remark': self.fields['备注'].get(),
        }

    def on_save(self):
        contract_id = None
        try:
            values = self.collect_values()
            contract_id = values['contract_id']
            change_id = save_contract_change(db, values, self.change_id)
            if self.file_path:
                attachment = create_attachment_record(
                    self.file_path,
                    related_table='contract_change',
                    related_id=change_id,
                    description='变更签证附件',
                )
                db.execute_write(
                    '''
                    UPDATE contract_change
                    SET file_id = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE change_id = ?
                    ''',
                    (str(attachment['attachment_id']), change_id),
                )
                db.refresh_contract_rollups(contract_id)
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc), parent=self.window)
            return
        except sqlite3.IntegrityError as exc:
            messagebox.showerror('错误', f'保存失败，合同或项目分期引用无效: {exc}', parent=self.window)
            return
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}', parent=self.window)
            return
        self.on_saved(change_id)
        self.window.destroy()


class ContractChangeView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.detail_vars = {}
        self.sort_column = 'change_id'
        self.sort_descending = True
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        detail_frame = ttk.LabelFrame(main, text='变更签证详情', padding=10)
        detail_frame.pack(fill=tk.X, pady=(0, 10))
        self.build_detail_fields(detail_frame)

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(actions, text='新建', command=self.open_new_change).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(actions, text='修改', command=self.open_edit_change).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=4)

        list_frame = ttk.LabelFrame(main, text='变更签证清单', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)
        self.columns = (
            'change_id', 'change_no', 'change_name', 'contract_no', 'contract_name',
            'project_period', 'change_amount', 'sign_date', 'approval_status',
            'attachment_name', 'created_at', 'updated_at',
        )
        self.headers = {
            'change_id': 'ID',
            'change_no': '签证编号',
            'change_name': '签证名称',
            'contract_no': '原合同编号',
            'contract_name': '原合同名称',
            'project_period': '项目分期',
            'change_amount': '增减金额',
            'sign_date': '签证日期',
            'approval_status': '审批状态',
            'attachment_name': '附件',
            'created_at': '创建时间',
            'updated_at': '更新时间',
        }
        self.tree = ttk.Treeview(list_frame, columns=self.columns, show='headings', height=12, style='Change.Treeview')
        style = ttk.Style(self.tree)
        style.configure('Change.Treeview.Heading', relief='solid', borderwidth=1)
        for column in self.columns:
            self.tree.heading(column, text=self.header_text(column), command=lambda col=column: self.on_sort(col))
            self.tree.column(column, width=120, anchor=tk.W, stretch=False)
        self.tree.column('change_id', width=70, anchor=tk.CENTER)
        self.tree.column('change_amount', width=110, anchor=tk.E)
        self.tree.column('change_name', width=160)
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
            ('基础字段', [
                ('签证编号', 'change_no'), ('签证名称', 'change_name'), ('原合同编号', 'contract_no'),
                ('原合同名称', 'contract_name'), ('项目名称', 'project_name'), ('项目分期', 'period_name'),
                ('分期编码', 'project_period_code'), ('签证日期', 'sign_date'), ('审批状态', 'approval_status_label'),
            ]),
            ('金额与附件', [
                ('增减金额', 'change_amount'), ('原合同金额', 'contract_amount_origin'), ('动态合同金额', 'contract_amount_dynamic'),
                ('附件编号', 'file_id'), ('附件名称', 'attachment_name'), ('附件大小', 'attachment_size'),
                ('附件上传时间', 'attachment_uploaded_at'),
            ]),
            ('记录信息', [
                ('创建时间', 'created_at'), ('更新时间', 'updated_at'),
            ]),
        ]
        self.amount_keys = {'change_amount', 'contract_amount_origin', 'contract_amount_dynamic'}
        self.detail_text_keys = {'change_content', 'remark', 'attachment_path'}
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
                    row=row, column=col + 1, sticky=tk.EW, padx=4, pady=2
                )
            row_offset += 1 + (len(fields) + 3) // 4

        text_fields = [('变更内容', 'change_content'), ('备注', 'remark'), ('附件路径', 'attachment_path')]
        for label, key in text_fields:
            ttk.Label(parent, text=f'{label}:').grid(row=row_offset, column=0, sticky=tk.NE, padx=4, pady=3)
            text = tk.Text(parent, height=2, wrap=tk.WORD, relief=tk.SOLID, borderwidth=1)
            text.grid(row=row_offset, column=1, columnspan=7, sticky=tk.EW, padx=4, pady=3)
            text.configure(state=tk.DISABLED)
            self.detail_vars[key] = text
            row_offset += 1

        for col in (0, 2, 4, 6):
            parent.columnconfigure(col, minsize=78)
        for col in (1, 3, 5, 7):
            parent.columnconfigure(col, weight=1, minsize=120)

    def header_text(self, column):
        suffix = ''
        if column == self.sort_column:
            suffix = ' [降]' if self.sort_descending else ' [升]'
        return f'{self.headers[column]}{suffix} │'

    def refresh(self, selected_id=None):
        target_id = selected_id if selected_id is not None else self.current_id
        for item in self.tree.get_children():
            self.tree.delete(item)

        rows = get_contract_change_rows(db)
        rows = sort_change_rows(rows, self.sort_column, self.sort_descending)
        for column in self.columns:
            self.tree.heading(column, text=self.header_text(column))

        selected_item = None
        for row in rows:
            item_id = str(row['change_id'])
            values = {
                'change_id': row['change_id'],
                'change_no': row['change_no'] or '',
                'change_name': row['change_name'] or '',
                'contract_no': row['contract_no'] or '',
                'contract_name': row['contract_name'] or '',
                'project_period': format_project_period(row),
                'change_amount': format_money(row['change_amount']),
                'sign_date': row['sign_date'] or '',
                'approval_status': APPROVAL_STATUS_LABELS.get(row['approval_status'], '待审批'),
                'attachment_name': row['attachment_name'] or (f'附件ID {row["file_id"]}' if row['file_id'] else ''),
                'created_at': row['created_at'] or '',
                'updated_at': row['updated_at'] or '',
            }
            inserted = self.tree.insert('', tk.END, iid=item_id, values=tuple(values[column] for column in self.columns))
            if row['change_id'] == target_id:
                selected_item = inserted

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
        row = get_contract_change_detail(db, self.current_id)
        if not row:
            self.clear_detail()
            return
        if hasattr(db, 'refresh_contract_rollups'):
            db.refresh_contract_rollups(row['contract_id'])
            row = get_contract_change_detail(db, self.current_id) or row

        detail_values = dict(row)
        detail_values['approval_status_label'] = APPROVAL_STATUS_LABELS.get(row['approval_status'], '待审批')
        for key, target in self.detail_vars.items():
            value = detail_values.get(key)
            if key in self.detail_text_keys:
                self.set_text_value(target, value)
            else:
                target.set(format_money(value) if key in self.amount_keys else ('' if value is None else str(value)))

    def set_text_value(self, widget, value):
        widget.configure(state=tk.NORMAL)
        widget.delete('1.0', tk.END)
        widget.insert('1.0', value or '')
        widget.configure(state=tk.DISABLED)

    def clear_detail(self):
        self.current_id = None
        for key, target in self.detail_vars.items():
            if key in self.detail_text_keys:
                self.set_text_value(target, '')
            else:
                target.set('')

    def open_new_change(self):
        ContractChangeEntryDialog(self.parent, lambda change_id: self.refresh(change_id))

    def open_edit_change(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条变更签证记录')
            return
        ContractChangeEntryDialog(
            self.parent,
            lambda change_id: self.refresh(change_id),
            change_id=self.current_id,
        )

    def on_delete(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条变更签证记录')
            return
        if not messagebox.askyesno('确认删除', '确定删除选中的变更签证？'):
            return
        try:
            delete_contract_change(db, self.current_id)
        except sqlite3.IntegrityError as exc:
            messagebox.showerror('错误', f'删除失败，记录仍被引用: {exc}')
            return
        except Exception as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        self.refresh()
        messagebox.showinfo('成功', '变更签证已删除')
