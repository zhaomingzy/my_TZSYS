# ============================================================
# 补充合同台账 - 原合同之上的补充协议闭环
# ============================================================

import os
import re
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import create_attachment_record
from src.models.db_manager import db


SUPPLEMENT_TYPES = {'一般补充': 1, '金额调整': 2, '工期调整': 3, '其他': 9}
SUPPLEMENT_TYPE_LABELS = {value: key for key, value in SUPPLEMENT_TYPES.items()}
SUPPLEMENT_STATUS = {'生效': 1, '失效': 0}
SUPPLEMENT_STATUS_LABELS = {value: key for key, value in SUPPLEMENT_STATUS.items()}
YES_NO = {'是': 1, '否': 0}
YES_NO_LABELS = {value: key for key, value in YES_NO.items()}
DATE_PATTERN = re.compile(r'^\d{4}-\d{2}-\d{2}$')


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
        period_name = row['project_name']
        if row['period_name']:
            period_name = f'{period_name} / {row["period_name"]}'
        if row['project_period_code']:
            period_name = f'{period_name} [{row["project_period_code"]}]'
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
        database.refresh_contract_rollups(data['contract_id'])
        return supplement_id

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
            p.project_name,
            p.period_name,
            p.project_period_code
        FROM contract_supplement s
        JOIN contract_master c ON c.contract_id = s.contract_id
        JOIN project_period p ON p.project_period_id = s.project_period_id
        ORDER BY s.supplement_id DESC
        '''
    )


def refresh_contract_dynamic_amount_stub(database, contract_id=None):
    return database.refresh_contract_rollups(contract_id)


def format_money(value):
    return f'{float(value or 0):,.2f}'


class ContractSupplementView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.file_path = None
        self.file_id = None
        self.contract_options = []
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        form_frame = ttk.LabelFrame(main, text='补充合同信息', padding=10)
        form_frame.pack(fill=tk.X, pady=(0, 10))

        grid = ttk.Frame(form_frame)
        grid.pack(fill=tk.X)

        self.fields = {}
        labels = [
            ('原合同', 0, 0), ('补充编号', 0, 1), ('补充名称', 0, 2),
            ('补充类型', 1, 0), ('补充金额', 1, 1), ('是否影响原金额', 1, 2),
            ('签订日期', 2, 0), ('生效日期', 2, 1), ('状态', 2, 2),
            ('备注', 3, 0),
        ]
        for label_text, row, col in labels:
            ttk.Label(grid, text=label_text + ':').grid(
                row=row, column=col * 2, sticky=tk.E, padx=3, pady=3
            )

        self.contract_combo = ttk.Combobox(grid, width=42, state='readonly')
        self.contract_combo.grid(row=0, column=1, padx=3, pady=3, sticky=tk.W)
        self.fields['原合同'] = self.contract_combo

        for label_text, row, col in (
            ('补充编号', 0, 1),
            ('补充名称', 0, 2),
            ('补充金额', 1, 1),
            ('签订日期', 2, 0),
            ('生效日期', 2, 1),
            ('备注', 3, 0),
        ):
            entry = ttk.Entry(grid, width=22)
            columnspan = 5 if label_text == '备注' else 1
            entry.grid(
                row=row,
                column=col * 2 + 1,
                columnspan=columnspan,
                padx=3,
                pady=3,
                sticky=tk.EW if label_text == '备注' else tk.W,
            )
            self.fields[label_text] = entry

        self.type_combo = ttk.Combobox(
            grid, width=20, state='readonly', values=tuple(SUPPLEMENT_TYPES.keys())
        )
        self.type_combo.set('一般补充')
        self.type_combo.grid(row=1, column=1, padx=3, pady=3, sticky=tk.W)
        self.fields['补充类型'] = self.type_combo

        self.affects_combo = ttk.Combobox(
            grid, width=20, state='readonly', values=tuple(YES_NO.keys())
        )
        self.affects_combo.set('是')
        self.affects_combo.grid(row=1, column=5, padx=3, pady=3, sticky=tk.W)
        self.fields['是否影响原金额'] = self.affects_combo

        self.status_combo = ttk.Combobox(
            grid, width=20, state='readonly', values=tuple(SUPPLEMENT_STATUS.keys())
        )
        self.status_combo.set('生效')
        self.status_combo.grid(row=2, column=5, padx=3, pady=3, sticky=tk.W)
        self.fields['状态'] = self.status_combo

        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(3, weight=1)
        grid.columnconfigure(5, weight=1)

        attachment_frame = ttk.Frame(form_frame)
        attachment_frame.pack(fill=tk.X, pady=(5, 0))
        self.file_label = ttk.Label(attachment_frame, text='未选择附件')
        self.file_label.pack(side=tk.LEFT)
        ttk.Button(attachment_frame, text='选择附件', command=self.browse_file).pack(side=tk.LEFT, padx=5)

        action_frame = ttk.Frame(form_frame)
        action_frame.pack(fill=tk.X, pady=(5, 0))
        ttk.Button(action_frame, text='新增', command=self.on_add).pack(side=tk.LEFT, padx=2)
        ttk.Button(action_frame, text='保存', command=self.on_save).pack(side=tk.LEFT, padx=2)
        ttk.Button(action_frame, text='编辑', command=self.on_edit).pack(side=tk.LEFT, padx=2)
        ttk.Button(action_frame, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=2)
        ttk.Button(action_frame, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=2)

        list_frame = ttk.LabelFrame(main, text='补充合同列表', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        columns = (
            'supplement_id', 'supplement_no', 'supplement_name', 'contract_no',
            'contract_name', 'project_period', 'supplement_amount', 'status',
        )
        headers = (
            'ID', '补充编号', '补充名称', '原合同编号',
            '原合同名称', '项目分期', '补充金额', '状态',
        )
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=12)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for col, header_text in zip(columns, headers):
            self.tree.heading(col, text=header_text)
            self.tree.column(col, width=110, anchor=tk.W)
        self.tree.column('supplement_id', width=60, anchor=tk.CENTER)
        self.tree.column('supplement_name', width=170)
        self.tree.column('contract_name', width=180)
        self.tree.column('project_period', width=170)

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)

    def refresh(self):
        selected_id = self.current_id
        self.load_contracts()
        for item in self.tree.get_children():
            self.tree.delete(item)

        for row in get_contract_supplements(db):
            project_period = row['project_name']
            if row['period_name']:
                project_period = f'{project_period} / {row["period_name"]}'
            if row['project_period_code']:
                project_period = f'{project_period} [{row["project_period_code"]}]'
            item_id = str(row['supplement_id'])
            self.tree.insert(
                '',
                tk.END,
                iid=item_id,
                values=(
                    row['supplement_id'],
                    row['supplement_no'] or '',
                    row['supplement_name'] or '',
                    row['contract_no'],
                    row['contract_name'],
                    project_period,
                    format_money(row['supplement_amount']),
                    SUPPLEMENT_STATUS_LABELS.get(row['status'], '?'),
                ),
            )

        if selected_id and self.tree.exists(str(selected_id)):
            self.tree.selection_set(str(selected_id))
            self.tree.focus(str(selected_id))

    def load_contracts(self, selected_id=None):
        self.contract_options = get_contract_options(db)
        labels = [option['label'] for option in self.contract_options]
        current_text = self.contract_combo.get()
        self.contract_combo['values'] = labels

        target_id = selected_id if selected_id is not None else parse_contract_id(current_text)
        if target_id is not None:
            for option in self.contract_options:
                if option['id'] == target_id:
                    self.contract_combo.set(option['label'])
                    return
        if labels and not self.contract_combo.get():
            self.contract_combo.set(labels[0])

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
                if key == '补充类型':
                    widget.set('一般补充')
                elif key == '是否影响原金额':
                    widget.set('是')
                elif key == '状态':
                    widget.set('生效')
                else:
                    widget.set('')
        self.file_path = None
        self.file_id = None
        self.file_label.config(text='未选择附件')
        self.load_contracts()

    def on_add(self):
        self.current_id = None
        self.clear_form()

    def on_edit(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条记录')

    def on_select(self, event):
        selection = self.tree.selection()
        if not selection:
            return
        self.current_id = int(self.tree.item(selection[0])['values'][0])
        rows = db.execute_query(
            'SELECT * FROM contract_supplement WHERE supplement_id = ?',
            (self.current_id,),
        )
        if not rows:
            return
        row = rows[0]
        self.clear_form()
        self.load_contracts(row['contract_id'])
        self.fields['补充编号'].insert(0, row['supplement_no'] or '')
        self.fields['补充名称'].insert(0, row['supplement_name'] or '')
        self.type_combo.set(SUPPLEMENT_TYPE_LABELS.get(row['supplement_type'], '一般补充'))
        self.fields['补充金额'].insert(0, row['supplement_amount'] or '')
        self.fields['签订日期'].insert(0, row['sign_date'] or '')
        self.fields['生效日期'].insert(0, row['effective_date'] or '')
        self.affects_combo.set(YES_NO_LABELS.get(row['affects_origin_amount'], '是'))
        self.status_combo.set(SUPPLEMENT_STATUS_LABELS.get(row['status'], '生效'))
        self.fields['备注'].insert(0, row['remark'] or '')
        self.file_id = row['file_id']
        if self.file_id:
            self.file_label.config(text=f'已选: 附件ID {self.file_id}')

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
            'file_id': None if self.file_path else self.file_id,
            'status': SUPPLEMENT_STATUS.get(self.status_combo.get(), 1),
            'remark': self.fields['备注'].get(),
        }

    def on_save(self):
        try:
            values = self.collect_values()
            supplement_id = save_contract_supplement(db, values, self.current_id)
            self.current_id = supplement_id
            if self.file_path:
                attachment = create_attachment_record(
                    self.file_path,
                    related_table='contract_supplement',
                    related_id=supplement_id,
                    description='补充合同附件',
                )
                self.file_id = str(attachment['attachment_id'])
                db.execute_write(
                    '''
                    UPDATE contract_supplement
                    SET file_id = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE supplement_id = ?
                    ''',
                    (self.file_id, supplement_id),
                )
            refresh_contract_dynamic_amount_stub(db, values['contract_id'])
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc))
            return
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}')
            return

        messagebox.showinfo('成功', '补充合同已保存')
        self.refresh()

    def on_delete(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条记录')
            return
        if not messagebox.askyesno('确认', '确定删除选中的补充合同？'):
            return
        try:
            delete_contract_supplement(db, self.current_id)
        except sqlite3.IntegrityError as exc:
            messagebox.showerror('错误', f'删除失败，记录仍被引用: {exc}')
            return
        except Exception as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        messagebox.showinfo('成功', '已删除')
        self.current_id = None
        self.clear_form()
        self.refresh()
