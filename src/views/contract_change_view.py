# ============================================================
# 变更签证台账 - 合同执行过程中的增减金额记录
# ============================================================

import os
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import create_attachment_record
from src.models.db_manager import db


APPROVAL_STATUS = {'待审批': 0, '审批中': 1, '已通过': 2, '已驳回': 3}
APPROVAL_STATUS_LABELS = {value: key for key, value in APPROVAL_STATUS.items()}


def parse_contract_id(contract_text):
    if not contract_text:
        return None
    try:
        return int(contract_text.split('ID:')[-1].rstrip(')'))
    except (ValueError, IndexError):
        return None


def parse_change_amount(amount_text):
    try:
        return float((amount_text or '').strip() or 0)
    except ValueError as exc:
        raise ValueError('增减金额必须是数字，正数代表增加，负数代表减少') from exc


def format_money(value):
    return f'{float(value or 0):,.2f}'


def build_contract_label(row):
    no = row.get('contract_no') or ''
    name = row.get('contract_name') or ''
    period = row.get('project_name') or ''
    if row.get('period_name'):
        period = f'{period} / {row["period_name"]}'
    return f'{no} - {name} | {period} (ID:{row["contract_id"]})'


def get_contract_options(database):
    rows = database.execute_query(
        '''
        SELECT c.contract_id, c.contract_no, c.contract_name,
               c.project_period_id, p.project_name, p.period_name
        FROM contract_master c
        JOIN project_period p ON p.project_period_id = c.project_period_id
        ORDER BY c.contract_id DESC
        '''
    )
    return [{'id': row['contract_id'], 'label': build_contract_label(row), 'row': row} for row in rows]


def get_contract_with_period(database, contract_id):
    rows = database.execute_query(
        '''
        SELECT c.contract_id, c.contract_no, c.contract_name,
               c.project_period_id, p.project_name, p.period_name
        FROM contract_master c
        JOIN project_period p ON p.project_period_id = c.project_period_id
        WHERE c.contract_id = ?
        ''',
        (contract_id,),
    )
    return rows[0] if rows else None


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
            c.contract_no,
            c.contract_name,
            p.project_name,
            p.period_name
        FROM contract_change ch
        JOIN contract_master c ON c.contract_id = ch.contract_id
        JOIN project_period p ON p.project_period_id = ch.project_period_id
        ORDER BY ch.change_id DESC
        '''
    )


def calculate_contract_change_total(database, contract_id, approved_only=True):
    sql = 'SELECT COALESCE(SUM(change_amount), 0) AS total FROM contract_change WHERE contract_id = ?'
    params = [contract_id]
    if approved_only:
        sql += ' AND approval_status = ?'
        params.append(APPROVAL_STATUS['已通过'])
    return float(database.execute_query(sql, tuple(params))[0]['total'] or 0)


class ContractChangeView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.file_path = None
        self.file_id = None
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        form_frame = ttk.LabelFrame(main, text='变更签证信息', padding=10)
        form_frame.pack(fill=tk.X, pady=(0, 10))

        grid = ttk.Frame(form_frame)
        grid.pack(fill=tk.X)

        ttk.Label(grid, text='原合同:').grid(row=0, column=0, sticky=tk.E, padx=3, pady=2)
        self.contract_combo = ttk.Combobox(grid, width=62, state='readonly')
        self.contract_combo.grid(row=0, column=1, columnspan=5, sticky=tk.W, padx=3, pady=2)

        ttk.Label(grid, text='签证编号:').grid(row=1, column=0, sticky=tk.E, padx=3, pady=2)
        self.change_no_entry = ttk.Entry(grid, width=20)
        self.change_no_entry.grid(row=1, column=1, sticky=tk.W, padx=3, pady=2)

        ttk.Label(grid, text='签证名称:').grid(row=1, column=2, sticky=tk.E, padx=3, pady=2)
        self.change_name_entry = ttk.Entry(grid, width=24)
        self.change_name_entry.grid(row=1, column=3, sticky=tk.W, padx=3, pady=2)

        ttk.Label(grid, text='签证日期:').grid(row=1, column=4, sticky=tk.E, padx=3, pady=2)
        self.sign_date_entry = ttk.Entry(grid, width=18)
        self.sign_date_entry.grid(row=1, column=5, sticky=tk.W, padx=3, pady=2)

        ttk.Label(grid, text='增减金额:').grid(row=2, column=0, sticky=tk.E, padx=3, pady=2)
        self.change_amount_entry = ttk.Entry(grid, width=20)
        self.change_amount_entry.grid(row=2, column=1, sticky=tk.W, padx=3, pady=2)

        ttk.Label(grid, text='审批状态:').grid(row=2, column=2, sticky=tk.E, padx=3, pady=2)
        self.approval_combo = ttk.Combobox(grid, width=22, state='readonly')
        self.approval_combo['values'] = tuple(APPROVAL_STATUS.keys())
        self.approval_combo.set('待审批')
        self.approval_combo.grid(row=2, column=3, sticky=tk.W, padx=3, pady=2)

        ttk.Label(grid, text='备注:').grid(row=2, column=4, sticky=tk.E, padx=3, pady=2)
        self.remark_entry = ttk.Entry(grid, width=18)
        self.remark_entry.grid(row=2, column=5, sticky=tk.W, padx=3, pady=2)

        ttk.Label(grid, text='变更内容:').grid(row=3, column=0, sticky=tk.NE, padx=3, pady=2)
        self.change_content_text = tk.Text(grid, width=82, height=4)
        self.change_content_text.grid(row=3, column=1, columnspan=5, sticky=tk.W, padx=3, pady=2)

        file_frame = ttk.Frame(form_frame)
        file_frame.pack(fill=tk.X, pady=(6, 0))
        self.file_label = ttk.Label(file_frame, text='未选择附件')
        self.file_label.pack(side=tk.LEFT)
        ttk.Button(file_frame, text='选择附件', command=self.browse_file).pack(side=tk.LEFT, padx=5)

        act_frame = ttk.Frame(form_frame)
        act_frame.pack(fill=tk.X, pady=(6, 0))
        ttk.Button(act_frame, text='新增', command=self.on_add).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='保存', command=self.on_save).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='编辑', command=self.on_edit).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=2)

        list_frame = ttk.LabelFrame(main, text='变更签证列表', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        columns = (
            'change_id',
            'change_no',
            'change_name',
            'contract',
            'project_period',
            'change_amount',
            'sign_date',
            'approval_status',
        )
        headers = ('ID', '签证编号', '签证名称', '原合同', '项目分期', '增减金额', '签证日期', '审批状态')
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=12)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for col, header in zip(columns, headers):
            self.tree.heading(col, text=header)
            self.tree.column(col, width=105, anchor=tk.W)
        self.tree.column('change_id', width=60, anchor=tk.CENTER)
        self.tree.column('change_name', width=150)
        self.tree.column('contract', width=210)
        self.tree.column('project_period', width=150)
        self.tree.column('change_amount', width=100, anchor=tk.E)

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)

    def load_contracts(self, selected_id=None):
        options = get_contract_options(db)
        values = [option['label'] for option in options]
        self.contract_combo['values'] = values

        if selected_id is not None:
            for option in options:
                if option['id'] == selected_id:
                    self.contract_combo.set(option['label'])
                    return
        if values and not self.contract_combo.get():
            self.contract_combo.set(values[0])

    def refresh(self):
        current_contract = self.contract_combo.get() if hasattr(self, 'contract_combo') else ''
        self.load_contracts()
        if current_contract:
            self.contract_combo.set(current_contract)

        for item in self.tree.get_children():
            self.tree.delete(item)

        for row in get_contract_change_rows(db):
            project_period = row['project_name']
            if row['period_name']:
                project_period = f'{project_period} / {row["period_name"]}'
            contract_text = f'{row["contract_no"]} - {row["contract_name"]}'
            self.tree.insert(
                '',
                tk.END,
                values=(
                    row['change_id'],
                    row['change_no'] or '',
                    row['change_name'] or '',
                    contract_text,
                    project_period,
                    format_money(row['change_amount']),
                    row['sign_date'] or '',
                    APPROVAL_STATUS_LABELS.get(row['approval_status'], '待审批'),
                ),
            )

    def browse_file(self):
        path = filedialog.askopenfilename()
        if path:
            self.file_path = path
            self.file_label.config(text=f'已选: {os.path.basename(path)}')

    def clear_form(self):
        self.change_no_entry.delete(0, tk.END)
        self.change_name_entry.delete(0, tk.END)
        self.change_amount_entry.delete(0, tk.END)
        self.sign_date_entry.delete(0, tk.END)
        self.remark_entry.delete(0, tk.END)
        self.change_content_text.delete('1.0', tk.END)
        self.approval_combo.set('待审批')
        self.file_path = None
        self.file_id = None
        self.file_label.config(text='未选择附件')

    def on_add(self):
        self.current_id = None
        self.clear_form()
        self.load_contracts()

    def on_edit(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条变更签证记录')

    def on_select(self, event):
        selection = self.tree.selection()
        if not selection:
            return
        values = self.tree.item(selection[0])['values']
        self.current_id = values[0]
        rows = db.execute_query('SELECT * FROM contract_change WHERE change_id = ?', (self.current_id,))
        if not rows:
            return
        row = rows[0]
        self.clear_form()
        self.load_contracts(row['contract_id'])
        self.change_no_entry.insert(0, row['change_no'] or '')
        self.change_name_entry.insert(0, row['change_name'] or '')
        self.change_amount_entry.insert(0, row['change_amount'] if row['change_amount'] is not None else '')
        self.sign_date_entry.insert(0, row['sign_date'] or '')
        self.remark_entry.insert(0, row['remark'] or '')
        self.change_content_text.insert('1.0', row['change_content'] or '')
        self.approval_combo.set(APPROVAL_STATUS_LABELS.get(row['approval_status'], '待审批'))
        if row['file_id']:
            self.file_id = row['file_id']
            self.file_label.config(text=f'已选: {row["file_id"]}')

    def on_save(self):
        contract_id = parse_contract_id(self.contract_combo.get())
        if not contract_id:
            messagebox.showwarning('提示', '请选择原合同')
            return

        contract = get_contract_with_period(db, contract_id)
        if not contract:
            messagebox.showwarning('提示', '所选合同不存在，请刷新后重试')
            return

        try:
            change_amount = parse_change_amount(self.change_amount_entry.get())
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc))
            return

        file_id = None if self.file_path else self.file_id
        params = (
            contract_id,
            contract['project_period_id'],
            self.change_no_entry.get().strip(),
            self.change_name_entry.get().strip(),
            self.change_content_text.get('1.0', tk.END).strip(),
            change_amount,
            self.sign_date_entry.get().strip(),
            APPROVAL_STATUS.get(self.approval_combo.get(), 0),
            file_id,
            self.remark_entry.get().strip(),
        )

        try:
            if self.current_id:
                db.execute_write(
                    '''
                    UPDATE contract_change
                    SET contract_id = ?, project_period_id = ?, change_no = ?,
                        change_name = ?, change_content = ?, change_amount = ?,
                        sign_date = ?, approval_status = ?, file_id = ?,
                        remark = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE change_id = ?
                    ''',
                    params + (self.current_id,),
                )
                if self.file_path:
                    attachment = create_attachment_record(
                        self.file_path,
                        related_table='contract_change',
                        related_id=self.current_id,
                        description='变更签证附件',
                    )
                    self.file_id = str(attachment['attachment_id'])
                    db.execute_write(
                        'UPDATE contract_change SET file_id = ?, updated_at = CURRENT_TIMESTAMP WHERE change_id = ?',
                        (self.file_id, self.current_id),
                    )
                db.refresh_contract_rollups(contract_id)
                messagebox.showinfo('成功', '变更签证已更新')
            else:
                self.current_id = db.execute_write(
                    '''
                    INSERT INTO contract_change
                        (contract_id, project_period_id, change_no, change_name,
                         change_content, change_amount, sign_date, approval_status,
                         file_id, remark)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''',
                    params,
                )
                if self.file_path:
                    attachment = create_attachment_record(
                        self.file_path,
                        related_table='contract_change',
                        related_id=self.current_id,
                        description='变更签证附件',
                    )
                    self.file_id = str(attachment['attachment_id'])
                    db.execute_write(
                        'UPDATE contract_change SET file_id = ?, updated_at = CURRENT_TIMESTAMP WHERE change_id = ?',
                        (self.file_id, self.current_id),
                    )
                db.refresh_contract_rollups(contract_id)
                messagebox.showinfo('成功', '变更签证已添加')
        except sqlite3.IntegrityError as exc:
            messagebox.showerror('错误', f'保存失败，合同或项目分期引用无效: {exc}')
            return
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}')
            return

        self.refresh()
        self.current_id = None
        self.clear_form()

    def on_delete(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条变更签证记录')
            return
        if not messagebox.askyesno('确认', '确定删除该变更签证？'):
            return
        try:
            rows = db.execute_query(
                'SELECT contract_id FROM contract_change WHERE change_id = ?',
                (self.current_id,),
            )
            db.execute_write('DELETE FROM contract_change WHERE change_id = ?', (self.current_id,))
            if rows:
                db.refresh_contract_rollups(rows[0]['contract_id'])
        except Exception as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        messagebox.showinfo('成功', '已删除')
        self.current_id = None
        self.clear_form()
        self.refresh()
