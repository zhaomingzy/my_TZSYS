# ============================================================
# 合同台账 - 合同主档总览与新建
# ============================================================

import os
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import create_attachment_record
from src.models.contract_recognizer import (
    batch_recognize_contract_files,
    recognize_contract_file,
    recognized_to_contract_row,
)
from src.models.db_manager import db
from src.views.ui_theme import add_horizontal_scrollbar, autofit_treeview_columns


PERFORMANCE_STATUS = {'履行中': 0, '履约结束': 1, '违约结束': 2, '已终止': 3}
SETTLEMENT_STATUS = {'未结算': 0, '结算中': 1, '已结算': 2}

RECOGNIZED_FIELD_TO_LABEL = {
    'contract_no': '合同编号',
    'contract_name': '合同名称',
    'contract_party_a': '甲方单位',
    'contract_party_b': '乙方单位',
    'sign_date': '签约日期',
    'start_date': '履约开始',
    'end_date': '履约结束',
    'contract_amount_origin': '原始金额',
    'payment_method_desc': '付款方式',
}


def parse_project_period_id(period_text):
    if not period_text:
        return None
    try:
        return int(period_text.split('ID:')[-1].rstrip(')'))
    except (ValueError, IndexError):
        return None


def parse_contract_amount_origin(amount_text):
    try:
        amount = float((amount_text or '').strip() or 0)
    except ValueError as exc:
        raise ValueError('原始金额必须是数字') from exc
    if amount < 0:
        raise ValueError('原始金额不能为负数')
    return amount


def resolve_contract_file_id(file_path, existing_file_id=None):
    return os.path.basename(file_path) if file_path else existing_file_id


def format_amount(value):
    return f'{float(value or 0):,.2f}'


def contract_list_values(row, columns):
    """Keep dict-backed database rows in the same order as Treeview columns."""
    return tuple(row[column] for column in columns)


NUMERIC_LIST_COLUMNS = {'contract_id', 'contract_amount_origin', 'contract_amount_dynamic'}


def sort_contract_rows(rows, column, descending=False):
    """Sort contract list rows using numeric order for ID and amount columns."""
    def sort_key(row):
        value = row.get(column)
        if column in NUMERIC_LIST_COLUMNS:
            try:
                return (value is None, float(value or 0))
            except (TypeError, ValueError):
                return (True, 0)
        return (value is None, str(value or '').casefold())

    return sorted(rows, key=sort_key, reverse=descending)


class ContractEntryDialog:
    """Contract source-data entry. Downstream calculated values never appear here."""

    def __init__(self, parent, on_saved, contract_id=None):
        self.on_saved = on_saved
        self.contract_id = contract_id
        self.existing_file_id = None
        self.file_path = None
        self.window = tk.Toplevel(parent)
        self.window.title('修改合同台账' if contract_id else '新建合同台账')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.minsize(720, 330)

        main = ttk.Frame(self.window, padding=12)
        main.pack(fill=tk.BOTH, expand=True)
        form = ttk.LabelFrame(main, text='合同录入信息', padding=10)
        form.pack(fill=tk.X)

        self.fields = {}
        definitions = [
            ('合同编号', 0, 0), ('合同名称', 0, 1), ('甲方单位', 1, 0), ('乙方单位', 1, 1),
            ('签约日期', 2, 0), ('履约开始', 2, 1), ('履约结束', 2, 2),
            ('原始金额', 3, 0), ('项目分期', 3, 1), ('是否跨期', 3, 2),
            ('履约状态', 4, 0), ('结算状态', 4, 1), ('付款方式', 4, 2),
        ]
        for label, row, col in definitions:
            ttk.Label(form, text=f'{label}:').grid(row=row, column=col * 2, sticky=tk.E, padx=4, pady=4)

        for label, row, col in definitions:
            if label not in ('项目分期', '是否跨期', '履约状态', '结算状态'):
                entry = ttk.Entry(form, width=22)
                entry.grid(row=row, column=col * 2 + 1, sticky=tk.EW, padx=4, pady=4)
                self.fields[label] = entry

        self.period_combo = ttk.Combobox(form, width=20, state='readonly')
        self.period_combo.grid(row=3, column=3, sticky=tk.EW, padx=4, pady=4)
        self.load_periods()

        self.cross_var = tk.StringVar(value='否')
        ttk.Radiobutton(form, text='是', variable=self.cross_var, value='是').grid(row=3, column=5, sticky=tk.W, padx=4)
        ttk.Radiobutton(form, text='否', variable=self.cross_var, value='否').grid(row=3, column=6, sticky=tk.W)

        self.performance_combo = ttk.Combobox(form, values=tuple(PERFORMANCE_STATUS), width=20, state='readonly')
        self.performance_combo.set('履行中')
        self.performance_combo.grid(row=4, column=1, sticky=tk.EW, padx=4, pady=4)
        self.settlement_combo = ttk.Combobox(form, values=tuple(SETTLEMENT_STATUS), width=20, state='readonly')
        self.settlement_combo.set('未结算')
        self.settlement_combo.grid(row=4, column=3, sticky=tk.EW, padx=4, pady=4)

        for col in (1, 3, 5):
            form.columnconfigure(col, weight=1)

        file_frame = ttk.Frame(main)
        file_frame.pack(fill=tk.X, pady=(10, 0))
        self.file_label = ttk.Label(file_frame, text='未选择合同文件')
        self.file_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(file_frame, text='选择文件', command=self.browse_file).pack(side=tk.LEFT, padx=4)
        ttk.Button(file_frame, text='识别字段', command=self.on_recognize_file).pack(side=tk.LEFT, padx=4)

        action_frame = ttk.Frame(main)
        action_frame.pack(fill=tk.X, pady=(12, 0))
        ttk.Button(action_frame, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=4)
        ttk.Button(action_frame, text='取消', command=self.window.destroy).pack(side=tk.RIGHT, padx=4)
        if self.contract_id:
            self.load_existing_contract()

    def load_periods(self, selected_id=None):
        options = db.get_project_period_options(include_inactive=True)
        self.period_combo['values'] = [option['label'] for option in options]
        if selected_id is not None:
            for option in options:
                if option['id'] == selected_id:
                    self.period_combo.set(option['label'])
                    return
        if options and not self.period_combo.get():
            self.period_combo.set(options[0]['label'])

    def load_existing_contract(self):
        rows = db.execute_query('SELECT * FROM contract_master WHERE contract_id = ?', (self.contract_id,))
        if not rows:
            messagebox.showerror('错误', '未找到要修改的合同记录', parent=self.window)
            self.window.destroy()
            return
        row = rows[0]
        field_values = {
            '合同编号': row['contract_no'],
            '合同名称': row['contract_name'],
            '甲方单位': row['contract_party_a'],
            '乙方单位': row['contract_party_b'],
            '签约日期': row['sign_date'],
            '履约开始': row['start_date'],
            '履约结束': row['end_date'],
            '原始金额': row['contract_amount_origin'],
            '付款方式': row['payment_method_desc'],
        }
        for label, value in field_values.items():
            entry = self.fields[label]
            entry.delete(0, tk.END)
            entry.insert(0, '' if value is None else str(value))
        self.cross_var.set('是' if row['is_cross_period'] else '否')
        self.performance_combo.set(next((label for label, value in PERFORMANCE_STATUS.items() if value == row['performance_status']), '履行中'))
        self.settlement_combo.set(next((label for label, value in SETTLEMENT_STATUS.items() if value == row['settlement_status']), '未结算'))
        self.load_periods(row['project_period_id'])
        self.existing_file_id = row['file_id']
        if self.existing_file_id:
            self.file_label.config(text=f'当前附件: {self.existing_file_id}')

    def browse_file(self):
        path = filedialog.askopenfilename(
            parent=self.window,
            filetypes=[('合同文件', '*.docx *.pdf'), ('Word 文档', '*.docx'), ('PDF 文件', '*.pdf'), ('所有文件', '*.*')],
        )
        if path:
            self.file_path = path
            self.file_label.config(text=f'已选: {os.path.basename(path)}')

    def on_recognize_file(self):
        if not self.file_path:
            messagebox.showwarning('提示', '请先选择合同文件', parent=self.window)
            return
        try:
            recognized = recognize_contract_file(self.file_path)
        except Exception as exc:
            messagebox.showerror('识别失败', str(exc), parent=self.window)
            return
        applied = []
        for field, label in RECOGNIZED_FIELD_TO_LABEL.items():
            value = recognized.get(field)
            entry = self.fields.get(label)
            if value is not None and entry is not None:
                entry.delete(0, tk.END)
                entry.insert(0, str(value))
                applied.append(label)
        messagebox.showinfo('识别完成', '已回填字段：' + ('、'.join(applied) if applied else '无'), parent=self.window)

    def on_save(self):
        contract_no = self.fields['合同编号'].get().strip()
        contract_name = self.fields['合同名称'].get().strip()
        period_id = parse_project_period_id(self.period_combo.get())
        if not contract_no or not contract_name:
            messagebox.showwarning('提示', '合同编号和名称不能为空', parent=self.window)
            return
        if not period_id:
            messagebox.showwarning('提示', '请选择项目分期', parent=self.window)
            return
        try:
            origin_amount = parse_contract_amount_origin(self.fields['原始金额'].get())
            params = (
                contract_no, contract_name, self.fields['甲方单位'].get().strip(),
                self.fields['乙方单位'].get().strip(), self.fields['签约日期'].get().strip(),
                self.fields['履约开始'].get().strip(), self.fields['履约结束'].get().strip(),
                origin_amount, 1 if self.cross_var.get() == '是' else 0,
                PERFORMANCE_STATUS[self.performance_combo.get()],
                SETTLEMENT_STATUS[self.settlement_combo.get()],
                self.fields['付款方式'].get().strip(), period_id,
            )
            if self.contract_id:
                db.execute_write(
                    '''UPDATE contract_master
                       SET contract_no=?, contract_name=?, contract_party_a=?, contract_party_b=?,
                           sign_date=?, start_date=?, end_date=?, contract_amount_origin=?,
                           is_cross_period=?, performance_status=?, settlement_status=?,
                           payment_method_desc=?, project_period_id=?, updated_at=CURRENT_TIMESTAMP
                       WHERE contract_id=?''',
                    params + (self.contract_id,),
                )
                contract_id = self.contract_id
            else:
                contract_id = db.execute_write(
                    '''INSERT INTO contract_master
                       (contract_no, contract_name, contract_party_a, contract_party_b, sign_date,
                        start_date, end_date, contract_amount_origin, is_cross_period,
                        performance_status, settlement_status, payment_method_desc, project_period_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    params,
                )
            if self.file_path:
                attachment = create_attachment_record(
                    self.file_path, related_table='contract_master', related_id=contract_id, description='合同主档附件'
                )
                db.execute_write('UPDATE contract_master SET file_id = ? WHERE contract_id = ?', (str(attachment['attachment_id']), contract_id))
            db.refresh_contract_rollups(contract_id)
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc), parent=self.window)
            return
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}', parent=self.window)
            return
        self.on_saved(contract_id)
        self.window.destroy()


class BatchContractImportDialog:
    def __init__(self, parent, on_imported):
        self.on_imported = on_imported
        self.window = tk.Toplevel(parent)
        self.window.title('批量识别导入合同')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.resizable(False, False)
        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text='项目分期:').grid(row=0, column=0, sticky=tk.W, padx=(0, 6))
        self.period_combo = ttk.Combobox(frame, width=42, state='readonly')
        self.period_combo.grid(row=0, column=1)
        options = db.get_project_period_options(include_inactive=True)
        self.period_combo['values'] = [option['label'] for option in options]
        if options:
            self.period_combo.set(options[0]['label'])
        ttk.Button(frame, text='选择文件并导入', command=self.on_import).grid(row=1, column=1, sticky=tk.E, pady=(12, 0))

    def on_import(self):
        period_id = parse_project_period_id(self.period_combo.get())
        if not period_id:
            messagebox.showwarning('提示', '请选择项目分期', parent=self.window)
            return
        file_paths = filedialog.askopenfilenames(
            parent=self.window, title='选择多个合同文件',
            filetypes=[('合同文件', '*.docx *.pdf'), ('Word 文档', '*.docx'), ('PDF 文件', '*.pdf')],
        )
        if not file_paths:
            return
        imported, failed = self.on_imported(file_paths, period_id)
        message = f'成功导入 {imported} 个合同。'
        if failed:
            message += '\n\n失败/未导入：\n' + '\n'.join(failed[:10])
        messagebox.showwarning('批量识别导入完成', message, parent=self.window) if failed else messagebox.showinfo('批量识别导入完成', message, parent=self.window)
        self.window.destroy()


class ContractMasterView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.detail_vars = {}
        self.sort_column = 'contract_id'
        self.sort_descending = True
        main = ttk.Frame(parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        detail_frame = ttk.LabelFrame(main, text='合同信息', padding=10)
        detail_frame.pack(fill=tk.X, pady=(0, 10))
        self.build_detail_fields(detail_frame)

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(actions, text='新建', command=self.open_new_contract).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(actions, text='修改', command=self.open_edit_contract).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='批量识别导入', command=self.open_batch_import).pack(side=tk.LEFT, padx=4)

        list_frame = ttk.LabelFrame(main, text='合同清单', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)
        self.columns = (
            'contract_id', 'contract_no', 'contract_name', 'project_period',
            'sign_date', 'contract_amount_origin', 'contract_amount_dynamic',
            'performance_status', 'created_at', 'updated_at',
        )
        self.tree = ttk.Treeview(list_frame, columns=self.columns, show='headings', height=12, style='Contract.Treeview')
        self.headers = (
            'ID', '合同编号', '合同名称', '项目分期', '签约日期', '原始金额',
            '动态金额', '履约状态', '创建时间', '更新时间',
        )
        for col, header in zip(self.columns, self.headers):
            self.tree.heading(col, text=header, command=lambda column=col: self.on_sort(column))
            self.tree.column(col, width=110)
        style = ttk.Style(self.tree)
        style.configure('Contract.Treeview.Heading', relief='solid', borderwidth=1)
        self.tree.column('contract_name', width=190)
        self.tree.column('project_period', width=220)
        self.tree.column('sign_date', width=105)
        self.tree.column('created_at', width=150)
        self.tree.column('updated_at', width=150)
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scrollbar.set)
        add_horizontal_scrollbar(list_frame, self.tree)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)
        self.refresh()

    def build_detail_fields(self, parent):
        sections = [
            ('基础信息', [
                ('合同名称', 'contract_name'), ('项目名称', 'project_name'), ('项目分期', 'period_name'),
                ('分期编码', 'project_period_code'), ('合同编号', 'contract_no'), ('是否跨期', 'is_cross_period_label'),
                ('甲方单位', 'contract_party_a'), ('乙方单位', 'contract_party_b'), ('签约日期', 'sign_date'),
                ('履约开始', 'start_date'), ('履约结束', 'end_date'), ('履约状态', 'performance_status_label'),
                ('结算状态', 'settlement_status_label'), ('附件编号', 'file_id'),
            ]),
            ('金额汇总', [
                ('原始金额', 'contract_amount_origin'), ('有效补充金额', 'supplement_amount'), ('已审批变更金额', 'change_amount'),
                ('动态金额', 'contract_amount_dynamic'), ('合同结算金额', 'settlement_amount'), ('累计申报金额', 'application_amount'),
                ('确认产值金额', 'output_amount_confirmed'), ('已付款金额', 'paid_amount'),
            ]),
            ('记录信息', [
                ('创建时间', 'created_at'), ('更新时间', 'updated_at'),
            ]),
        ]
        amount_keys = {
            'contract_amount_origin', 'supplement_amount', 'change_amount', 'contract_amount_dynamic',
            'settlement_amount', 'application_amount', 'output_amount_confirmed', 'paid_amount',
        }
        row_offset = 0
        for title, fields in sections:
            ttk.Label(parent, text=title).grid(row=row_offset, column=0, sticky=tk.W, pady=(4, 1))
            for index, (label, key) in enumerate(fields):
                row = row_offset + 1 + index // 5
                col = (index % 5) * 2
                ttk.Label(parent, text=f'{label}:').grid(row=row, column=col, sticky=tk.E, padx=4, pady=2)
                value = tk.StringVar(value='')
                self.detail_vars[key] = value
                ttk.Entry(parent, textvariable=value, state='readonly', width=16).grid(row=row, column=col + 1, sticky=tk.EW, padx=4, pady=2)
            row_offset += 1 + (len(fields) + 4) // 5
            if title == '基础信息':
                ttk.Label(parent, text='付款方式:').grid(row=row_offset, column=0, sticky=tk.NE, padx=4, pady=3)
                payment_frame = ttk.Frame(parent)
                payment_frame.grid(row=row_offset, column=1, columnspan=9, sticky=tk.EW, padx=4, pady=3)
                self.payment_method_text = tk.Text(payment_frame, height=3, wrap=tk.WORD, relief=tk.SOLID, borderwidth=1)
                self.payment_method_text.pack(side=tk.LEFT, fill=tk.X, expand=True)
                payment_scrollbar = ttk.Scrollbar(payment_frame, orient=tk.VERTICAL, command=self.payment_method_text.yview)
                payment_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
                self.payment_method_text.configure(yscrollcommand=payment_scrollbar.set, state=tk.DISABLED)
                row_offset += 1
        for col in (0, 2, 4, 6, 8):
            parent.columnconfigure(col, minsize=78)
        for col in (1, 3, 5, 7, 9):
            parent.columnconfigure(col, weight=1, minsize=110)
        self.amount_keys = amount_keys

    def refresh(self, selected_id=None):
        db.refresh_contract_rollups()
        for item in self.tree.get_children():
            self.tree.delete(item)
        rows = db.execute_query(
            '''SELECT c.contract_id, c.contract_no, c.contract_name,
                      COALESCE(p.project_name, '') || CASE WHEN COALESCE(p.period_name, '') = '' THEN '' ELSE ' / ' || p.period_name END AS project_period,
                      c.sign_date, c.contract_amount_origin, c.contract_amount_dynamic,
                      CASE c.performance_status WHEN 0 THEN '履行中' WHEN 1 THEN '履约结束'
                        WHEN 2 THEN '违约结束' WHEN 3 THEN '已终止' ELSE '' END AS performance_status,
                      c.created_at, c.updated_at
               FROM contract_master c
               LEFT JOIN project_period p ON p.project_period_id = c.project_period_id
               ORDER BY c.contract_id DESC'''
        )
        rows = sort_contract_rows(rows, self.sort_column, self.sort_descending)
        for column, header in zip(self.columns, self.headers):
            suffix = ''
            if column == self.sort_column:
                suffix = ' [降]' if self.sort_descending else ' [升]'
            self.tree.heading(column, text=header + suffix)
        selected_item = None
        for row in rows:
            item_id = self.tree.insert('', tk.END, values=contract_list_values(row, self.columns))
            if row['contract_id'] == selected_id:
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
            self.sort_descending = column in NUMERIC_LIST_COLUMNS
        self.refresh()

    def on_select(self, _event):
        selected = self.tree.selection()
        if not selected:
            return
        self.current_id = self.tree.item(selected[0])['values'][0]
        db.refresh_contract_rollups(self.current_id)
        row = db.get_contract_detail(self.current_id)
        if not row:
            self.clear_detail()
            return
        for key, variable in self.detail_vars.items():
            value = row[key] if key in row.keys() else ''
            variable.set(format_amount(value) if key in self.amount_keys else ('' if value is None else str(value)))
        self.set_payment_method(row.get('payment_method_desc'))

    def set_payment_method(self, value):
        self.payment_method_text.configure(state=tk.NORMAL)
        self.payment_method_text.delete('1.0', tk.END)
        self.payment_method_text.insert('1.0', value or '')
        self.payment_method_text.configure(state=tk.DISABLED)

    def clear_detail(self):
        self.current_id = None
        for variable in self.detail_vars.values():
            variable.set('')
        self.set_payment_method('')

    def open_new_contract(self):
        ContractEntryDialog(self.parent, lambda contract_id: self.refresh(contract_id))

    def open_edit_contract(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条合同记录')
            return
        ContractEntryDialog(
            self.parent,
            lambda contract_id: self.refresh(contract_id),
            contract_id=self.current_id,
        )

    def open_batch_import(self):
        BatchContractImportDialog(self.parent, self.import_recognized_contracts)

    def import_recognized_contracts(self, file_paths, period_id):
        imported, failed = 0, []
        for result in batch_recognize_contract_files(file_paths):
            file_path = result['file_path']
            if result['error']:
                failed.append(f'{os.path.basename(file_path)}：{result["error"]}')
                continue
            try:
                self.create_contract_from_recognition(file_path, result['recognized'], period_id)
                imported += 1
            except Exception as exc:
                failed.append(f'{os.path.basename(file_path)}：{exc}')
        self.refresh()
        return imported, failed

    def create_contract_from_recognition(self, file_path, recognized, period_id):
        row = recognized_to_contract_row(recognized, fallback_name=file_path)
        contract_id = db.execute_write(
            '''INSERT INTO contract_master
               (contract_no, contract_name, contract_party_a, contract_party_b, sign_date,
                start_date, end_date, contract_amount_origin, is_cross_period, performance_status,
                settlement_status, payment_method_desc, recognition_status, recognition_confidence,
                data_source, project_period_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (
                row['contract_no'], row['contract_name'], row['contract_party_a'], row['contract_party_b'],
                row['sign_date'], row['start_date'], row['end_date'],
                parse_contract_amount_origin(row['contract_amount_origin']), 0, 0, 0,
                row['payment_method_desc'], 2, row.get('recognition_confidence'), 2, period_id,
            ),
        )
        attachment = create_attachment_record(file_path, related_table='contract_master', related_id=contract_id, description='批量识别导入合同附件')
        db.execute_write('UPDATE contract_master SET file_id = ? WHERE contract_id = ?', (str(attachment['attachment_id']), contract_id))
        db.refresh_contract_rollups(contract_id)
        return contract_id

    def on_delete(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条合同记录')
            return
        if not messagebox.askyesno('确认删除', '确定删除所选合同主档？'):
            return
        try:
            db.execute_write('DELETE FROM contract_master WHERE contract_id = ?', (self.current_id,))
        except sqlite3.IntegrityError:
            messagebox.showerror('错误', '该合同已有下游台账记录，不能直接删除')
            return
        except Exception as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        self.refresh()
        messagebox.showinfo('成功', '合同已删除')
