# ============================================================
# 结算台账 - 只读详情 + 清单列表
# ============================================================

import os
import queue
import re
import shutil
import sqlite3
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import create_attachment_record, delete_attachment_record, list_attachments
from src.models.contract_settlement_recognizer import recognize_settlement_file
from src.models.db_manager import db
from src.views.dialog_positioning import create_centered_toplevel
from src.views.contract_master_view import AiReviewSettingsDialog, RecognitionProgressDialog, TextReportDialog
from src.views.contract_selector import SearchableContractSelector
from src.views.date_picker import DatePickerEntry
from src.views.attachment_preview import AttachmentClickPreviewController, AttachmentLinkPreviewController
from src.views.ledger_export import ExportColumn, LedgerToolController, confirm_batch_delete
from src.views.ui_theme import (
    add_horizontal_scrollbar, autofit_treeview_columns, flash_required_fields,
    make_text_readonly_selectable,
)


SETTLEMENT_STATUS = {'未结算': 0, '结算中': 1, '已结算': 2, '无需结算': 3}
SETTLEMENT_STATUS_LABELS = {value: key for key, value in SETTLEMENT_STATUS.items()}
SETTLEMENT_TYPES = {'阶段结算': 1, '最终结算': 2}
SETTLEMENT_TYPE_LABELS = {value: key for key, value in SETTLEMENT_TYPES.items()}
SETTLEMENT_RECOGNITION_FIELD_LABELS = {
    'settlement_no': '结算编号',
    'settlement_name': '结算名称',
    'settlement_amount': '结算金额',
    'settlement_date': '结算日期',
    'settlement_basis': '结算依据',
    'remark': '备注',
}
DATE_PATTERN = re.compile(r'^\d{4}[-/]\d{1,2}[-/]\d{1,2}$')
SETTLEMENT_MANUAL_ENTRY_STYLE = 'SettlementManual.TEntry'
SETTLEMENT_MANUAL_COMBO_STYLE = 'SettlementManual.TCombobox'

LIST_COLUMNS = (
    'settlement_id',
    'cost_category',
    'settlement_no',
    'settlement_name',
    'contract_no',
    'contract_name',
    'project_period',
    'settlement_amount',
    'settlement_type_label',
    'settlement_status_label',
    'settlement_date',
    'updated_at',
)
LIST_HEADERS = (
    'ID',
    '成本科目归属',
    '结算编号',
    '结算名称',
    '原合同编号',
    '原合同名称',
    '项目分期',
    '结算金额',
    '结算类型',
    '结算状态',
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


def format_attachment_size(size):
    try:
        value = float(size or 0)
    except (TypeError, ValueError):
        return ''
    if value < 1024:
        return f'{int(value)} B'
    if value < 1024 * 1024:
        return f'{value / 1024:.1f} KB'
    return f'{value / (1024 * 1024):.1f} MB'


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
            COALESCE(c.cost_category, '建安成本') AS cost_category,
            c.project_period_id,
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


def ensure_final_settlement_available(database, contract_id, settlement_type, settlement_id=None):
    if settlement_type != SETTLEMENT_TYPES['最终结算']:
        return
    sql = '''SELECT settlement_id FROM contract_settlement
             WHERE contract_id = ? AND settlement_type = ?'''
    params = [contract_id, settlement_type]
    if settlement_id is not None:
        sql += ' AND settlement_id != ?'
        params.append(settlement_id)
    if database.execute_query(sql, tuple(params)):
        raise ValueError('该合同已存在最终结算，不允许重复录入')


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
            s.settlement_type,
            CASE s.settlement_type WHEN 1 THEN '阶段结算' WHEN 2 THEN '最终结算' ELSE '' END
                AS settlement_type_label,
            s.settlement_date,
            s.settlement_status,
            CASE s.settlement_status WHEN 0 THEN '未结算'
                WHEN 1 THEN '结算中' WHEN 2 THEN '已结算' WHEN 3 THEN '无需结算' ELSE '' END
                AS settlement_status_label,
            CASE s.settlement_type WHEN 1 THEN '阶段结算' WHEN 2 THEN '最终结算' ELSE '' END
                AS settlement_type_label,
            s.settlement_basis,
            s.file_id,
            s.remark,
            s.created_at,
            s.updated_at,
            c.contract_no,
            c.contract_name,
            COALESCE(c.cost_category, '建安成本') AS cost_category,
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
            COALESCE(c.cost_category, '建安成本') AS cost_category,
            c.contract_amount_origin,
            (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS contract_amount_cost_included,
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
    settlement_type = values.get('settlement_type', SETTLEMENT_TYPES['阶段结算'])
    if settlement_type not in SETTLEMENT_TYPE_LABELS:
        raise ValueError('结算类型无效')
    settlement_status = values.get('settlement_status', SETTLEMENT_STATUS['未结算'])
    if settlement_status not in SETTLEMENT_STATUS_LABELS:
        raise ValueError('结算状态无效')
    ensure_final_settlement_available(database, values['contract_id'], settlement_type, settlement_id)

    params = (
        values['contract_id'],
        project_period_id,
        values.get('settlement_no', ''),
        values.get('settlement_name', ''),
        values.get('settlement_amount', 0),
        values.get('settlement_date', ''),
        settlement_status,
        settlement_type,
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
                settlement_status = ?, settlement_type = ?, settlement_basis = ?, file_id = ?,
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
                settlement_type, settlement_basis, file_id, remark
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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


def sync_settlement_primary_attachment(database, settlement_id):
    attachments = list_attachments('contract_settlement', settlement_id, database=database)
    file_id = str(attachments[0]['attachment_id']) if attachments else None
    database.execute_write(
        'UPDATE contract_settlement SET file_id = ?, updated_at = CURRENT_TIMESTAMP WHERE settlement_id = ?',
        (file_id, settlement_id),
    )
    return file_id


class SettlementEntryDialog:
    """结算源数据录入窗口；汇总值只在主页面展示。"""

    def __init__(self, parent, on_saved, settlement_id=None):
        self.parent = parent
        self.on_saved = on_saved
        self.settlement_id = settlement_id
        self.existing_file_id = None
        self.file_path = None
        self.existing_attachment_path = ''
        self.contract_options = []
        self.field_vars = {}

        style = ttk.Style()
        style.configure(
            SETTLEMENT_MANUAL_ENTRY_STYLE,
            fieldbackground='#EAF3FF',
            bordercolor='#B8D9FF',
        )
        style.map(
            SETTLEMENT_MANUAL_ENTRY_STYLE,
            fieldbackground=[('readonly', '#EAF3FF'), ('focus', '#FFFFFF')],
        )
        style.configure(
            SETTLEMENT_MANUAL_COMBO_STYLE,
            fieldbackground='#EAF3FF',
            bordercolor='#B8D9FF',
        )
        style.map(
            SETTLEMENT_MANUAL_COMBO_STYLE,
            fieldbackground=[('readonly', '#EAF3FF'), ('focus', '#FFFFFF')],
        )

        self.window = create_centered_toplevel(parent)
        self.window.title('修改结算台账' if settlement_id else '新建结算台账')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.geometry('1280x720')
        self.window.minsize(1160, 660)

        main = ttk.Frame(self.window, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        form = ttk.LabelFrame(main, text='结算源数据', padding=10)
        form.pack(fill=tk.X)
        self.fields = {}
        definitions = [
            ('搜索合同', 0, 0),
            ('结算编号', 1, 0), ('结算名称', 1, 1),
            ('结算金额', 2, 0), ('结算日期', 2, 1), ('结算类型', 2, 2),
            ('结算状态', 3, 0),
        ]
        for label, row, col in definitions:
            label_frame = ttk.Frame(form)
            label_frame.grid(row=row, column=col * 2, sticky=tk.E, padx=4, pady=4)
            ttk.Label(label_frame, text=f'{label}:').pack(side=tk.LEFT)
            if label == '结算金额':
                ttk.Label(
                    label_frame, text='*', foreground='#C62828',
                    font=('Microsoft YaHei', 10, 'bold'),
                ).pack(side=tk.LEFT, padx=(2, 0))

        self.contract_options = get_contract_options(db)
        self.contract_selector = SearchableContractSelector(form, self.contract_options)
        self.contract_selector.grid(row=0, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)

        for label, row, col in definitions:
            if label == '搜索合同':
                continue
            if label in ('结算类型', '结算状态'):
                continue
            if label == '结算日期':
                variable = tk.StringVar()
                entry = DatePickerEntry(
                    form, textvariable=variable, width=16,
                    entry_style=SETTLEMENT_MANUAL_ENTRY_STYLE,
                )
                self.field_vars[label] = variable
            else:
                entry = ttk.Entry(form, width=22, style=SETTLEMENT_MANUAL_ENTRY_STYLE)
            entry.grid(row=row, column=col * 2 + 1, sticky=tk.EW, padx=4, pady=4)
            self.fields[label] = entry

        self.settlement_type_combo = ttk.Combobox(
            form,
            values=tuple(SETTLEMENT_TYPES),
            width=16,
            state='readonly',
            style=SETTLEMENT_MANUAL_COMBO_STYLE,
        )
        self.settlement_type_combo.set('阶段结算')
        self.settlement_type_combo.grid(row=2, column=5, sticky=tk.EW, padx=4, pady=4)

        self.settlement_status_combo = ttk.Combobox(
            form,
            values=tuple(SETTLEMENT_STATUS),
            width=16,
            state='readonly',
            style=SETTLEMENT_MANUAL_COMBO_STYLE,
        )
        self.settlement_status_combo.set('未结算')
        self.settlement_status_combo.grid(row=3, column=1, sticky=tk.EW, padx=4, pady=4)

        ttk.Label(form, text='结算依据:').grid(row=4, column=0, sticky=tk.NE, padx=4, pady=4)
        self.basis_text = tk.Text(
            form, height=4, width=40, wrap=tk.WORD, relief=tk.SOLID, borderwidth=1,
            background='#EAF3FF', highlightthickness=1,
            highlightbackground='#B8D9FF', highlightcolor='#B8D9FF',
            insertbackground='#1C1C1E',
        )
        self.basis_text.grid(row=4, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)
        ttk.Label(form, text='备注:').grid(row=5, column=0, sticky=tk.NE, padx=4, pady=4)
        self.remark_text = tk.Text(
            form, height=3, width=40, wrap=tk.WORD, relief=tk.SOLID, borderwidth=1,
            background='#EAF3FF', highlightthickness=1,
            highlightbackground='#B8D9FF', highlightcolor='#B8D9FF',
            insertbackground='#1C1C1E',
        )
        self.remark_text.grid(row=5, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)
        for col in (1, 3, 5):
            form.columnconfigure(col, weight=1)

        file_frame = ttk.Frame(main)
        file_frame.pack(fill=tk.X, pady=(10, 0))
        self.file_label = tk.Label(file_frame, text='未选择结算附件', anchor=tk.W, foreground='#6B7280')
        self.file_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.file_label_preview_controller = AttachmentLinkPreviewController(
            self.file_label, self.get_preview_attachment_path, parent=self.window,
        )
        ttk.Button(file_frame, text='选择附件', command=self.browse_file).pack(side=tk.LEFT, padx=4)
        self.recognize_button = ttk.Button(file_frame, text='识别字段', command=self.on_recognize_file)
        self.recognize_button.pack(side=tk.LEFT, padx=4)
        ttk.Button(file_frame, text='AI复核设置', command=self.open_ai_review_settings).pack(side=tk.LEFT, padx=4)

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X, pady=(12, 0))
        ttk.Button(actions, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=4)
        ttk.Button(actions, text='取消', command=self.window.destroy).pack(side=tk.RIGHT, padx=4)

        if self.settlement_id:
            self.load_existing_settlement()

    def load_contracts(self, selected_id=None):
        self.contract_options = get_contract_options(db)
        self.contract_selector.set_options(self.contract_options, selected_id=selected_id)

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
            self.set_field_value(label, value)
        self.settlement_type_combo.set(
            SETTLEMENT_TYPE_LABELS.get(row.get('settlement_type'), '阶段结算')
        )
        self.settlement_status_combo.set(
            SETTLEMENT_STATUS_LABELS.get(row.get('settlement_status'), '未结算')
        )
        self.basis_text.insert('1.0', row['settlement_basis'] or '')
        self.remark_text.insert('1.0', row['remark'] or '')
        self.existing_file_id = row['file_id']
        self.existing_attachment_path = row.get('attachment_path') or ''
        if self.existing_file_id:
            attachment = row['attachment_name'] or self.existing_file_id
            self.update_file_label(attachment)

    def browse_file(self):
        path = filedialog.askopenfilename(parent=self.window)
        if path:
            self.file_path = path
            self.update_file_label(os.path.basename(path))

    def get_preview_attachment_path(self):
        return self.file_path or self.existing_attachment_path or ''

    def update_file_label(self, file_name=None):
        if file_name:
            self.file_label.config(
                text=f'附件：{file_name}（单击预览，双击默认程序打开）',
                foreground='#0066CC',
                cursor='hand2',
            )
            return
        self.file_label.config(text='未选择结算附件', foreground='#6B7280', cursor='')

    def open_ai_review_settings(self):
        AiReviewSettingsDialog(self.window)

    def set_field_value(self, label, value):
        if label in self.field_vars:
            self.field_vars[label].set('' if value is None else str(value))
            return
        entry = self.fields[label]
        entry.delete(0, tk.END)
        entry.insert(0, '' if value is None else str(value))

    def on_recognize_file(self):
        if not self.file_path:
            messagebox.showwarning('提示', '请先选择结算附件', parent=self.window)
            return
        if os.path.splitext(self.file_path)[1].lower() not in {'.docx', '.pdf'}:
            messagebox.showwarning('提示', '自动识别仅支持 Word .docx 或 PDF 文件', parent=self.window)
            return
        self.recognize_button.configure(state=tk.DISABLED)
        progress = RecognitionProgressDialog(self.window)
        result_queue = queue.Queue()

        def worker():
            try:
                result_queue.put(('success', recognize_settlement_file(
                    self.file_path, progress_callback=lambda status: result_queue.put(('status', status)),
                    include_source_text=True,
                )))
            except Exception as exc:
                result_queue.put(('error', str(exc)))

        threading.Thread(target=worker, daemon=True).start()

        def poll():
            try:
                while True:
                    event, payload = result_queue.get_nowait()
                    if event == 'status':
                        progress.set_status(payload)
                        continue
                    progress.close()
                    self.recognize_button.configure(state=tk.NORMAL)
                    if event == 'error':
                        messagebox.showerror('识别失败', payload, parent=self.window)
                    else:
                        self.apply_recognized_fields(payload)
                    return
            except queue.Empty:
                self.window.after(100, poll)

        self.window.after(100, poll)

    def apply_recognized_fields(self, recognized):
        labels = {
            'settlement_no': '结算编号', 'settlement_name': '结算名称',
            'settlement_amount': '结算金额', 'settlement_date': '结算日期',
        }
        applied = []
        for key, label in labels.items():
            if recognized.get(key):
                self.set_field_value(label, recognized[key])
                applied.append(label)
        if recognized.get('settlement_basis'):
            self.basis_text.delete('1.0', tk.END)
            self.basis_text.insert('1.0', recognized['settlement_basis'])
            applied.append('结算依据')
        if recognized.get('remark'):
            self.remark_text.delete('1.0', tk.END)
            self.remark_text.insert('1.0', recognized['remark'])
            applied.append('备注')
        result = dict(recognized)
        result.pop('_source_text', None)
        result['_applied_fields'] = '、'.join(applied) or '未识别到可回填字段'
        TextReportDialog(
            self.window,
            '结算识别结果',
            result,
            field_to_label=SETTLEMENT_RECOGNITION_FIELD_LABELS,
        )

    def on_save(self):
        contract_id = self.contract_selector.get_selected_id()
        settlement_no = self.fields['结算编号'].get().strip()
        settlement_name = self.fields['结算名称'].get().strip()
        missing = []
        if not contract_id:
            missing.append(self.contract_selector)
        if not settlement_no:
            missing.append(self.fields['结算编号'])
        if not settlement_name:
            missing.append(self.fields['结算名称'])
        amount_text = self.fields['结算金额'].get().strip()
        if not amount_text:
            missing.append(self.fields['结算金额'])
        if missing:
            flash_required_fields(missing)
            return
        try:
            settlement_amount = parse_settlement_amount(amount_text)
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc), parent=self.window)
            return
        settlement_date = self.field_vars['结算日期'].get().strip()
        if not is_basic_date_text(settlement_date):
            if not messagebox.askyesno('日期格式提醒', '建议使用 YYYY-MM-DD 格式，是否继续保存？', parent=self.window):
                return

        values = {
            'contract_id': contract_id,
            'settlement_no': settlement_no,
            'settlement_name': settlement_name,
            'settlement_amount': settlement_amount,
            'settlement_date': settlement_date,
            'settlement_status': SETTLEMENT_STATUS[self.settlement_status_combo.get()],
            'settlement_type': SETTLEMENT_TYPES[self.settlement_type_combo.get()],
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
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc), parent=self.window)
            return
        except sqlite3.IntegrityError as exc:
            if 'idx_settlement_one_final_contract' in str(exc) or 'contract_settlement.contract_id' in str(exc):
                messagebox.showwarning('提示', '该合同已存在最终结算，不允许重复录入', parent=self.window)
            else:
                messagebox.showerror('错误', f'保存失败: {exc}', parent=self.window)
            return
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}', parent=self.window)
            return

        self.on_saved(saved_id)
        self.window.destroy()


class ContractSettlementView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.current_attachments = []
        self.checked_settlement_ids = set()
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
        self.ledger_tools = LedgerToolController(
            self, actions, '结算台账', 'settlement_id', self.checked_settlement_ids, '结算日期', 'settlement_date',
            (
                ExportColumn('settlement_no', '结算编号'), ExportColumn('settlement_name', '结算名称'),
                ExportColumn('contract_no', '原合同编号'), ExportColumn('contract_name', '原合同名称'),
                ExportColumn('project_name', '项目名称'), ExportColumn('period_name', '分期名称'),
                ExportColumn('settlement_amount', '结算金额', 'number'),
                ExportColumn('settlement_date', '结算日期', 'date'), ExportColumn('settlement_type_label', '结算类型'),
                ExportColumn('settlement_status_label', '结算状态'),
                ExportColumn('created_at', '创建时间'), ExportColumn('updated_at', '更新时间'),
            ),
            lambda row: f'{row.get("settlement_name")}_{row.get("settlement_no")}',
            'contract_settlement', db,
            extra_filters=(('结算类型', 'settlement_type_label', tuple(SETTLEMENT_TYPES)),),
        )

        list_frame = ttk.LabelFrame(main, text='结算清单', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)
        self.business_columns = LIST_COLUMNS
        self.columns = ('selected',) + self.business_columns
        self.headers = ('选择',) + LIST_HEADERS
        self.tree = ttk.Treeview(
            list_frame,
            columns=self.columns,
            show='headings',
            height=12,
            style='Settlement.Treeview',
        )
        self.tree.tag_configure('settlement_in_progress', background='#FFF4CC')
        style = ttk.Style(self.tree)
        style.configure('Settlement.Treeview.Heading', relief='solid', borderwidth=1)
        for column, header in zip(self.columns, self.headers):
            command = '' if column == 'selected' else lambda col=column: self.on_sort(col)
            self.tree.heading(column, text=header, command=command)
            self.tree.column(column, width=110, stretch=False)
        self.tree.column('settlement_id', width=60, anchor=tk.CENTER)
        self.tree.column('selected', width=52, minwidth=52, stretch=False, anchor=tk.CENTER)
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
        self.tree.bind('<Button-1>', self.on_settlement_checkbox_click, add='+')
        self.tree.bind('<Double-1>', self.on_settlement_double_click, add='+')
        ttk.Label(
            main,
            text='结算中的合同被标记为黄色高亮，以提醒结算完成后及时更新状态。',
            style='PageHint.TLabel',
        ).pack(anchor=tk.W, pady=(6, 0))

    def build_detail_fields(self, parent):
        sections = [
            ('基础信息', [
                ('结算编号', 'settlement_no'), ('结算名称', 'settlement_name'),
                ('结算金额', 'settlement_amount'), ('结算类型', 'settlement_type_label'),
                ('结算状态', 'settlement_status_label'), ('结算日期', 'settlement_date'), ('附件编号', 'file_id'),
                ('原合同编号', 'contract_no'), ('原合同名称', 'contract_name'), ('项目名称', 'project_name'),
                ('分期名称', 'period_name'), ('分期编码', 'project_period_code'),
                ('成本科目归属', 'cost_category'),
            ]),
            ('金额汇总', [
                ('签约金额', 'contract_amount_origin'), ('纳入成本金额', 'contract_amount_cost_included'), ('动态金额', 'contract_amount_dynamic'),
                ('合同结算汇总', 'contract_settlement_total'), ('确认产值', 'output_amount_confirmed'),
                ('已付金额', 'paid_amount'),
            ]),
            ('记录信息', [
                ('创建时间', 'created_at'), ('更新时间', 'updated_at'),
            ]),
        ]
        self.amount_keys = {
            'settlement_amount', 'contract_amount_origin', 'contract_amount_cost_included', 'contract_amount_dynamic',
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
            make_text_readonly_selectable(widget)
        attachment_row = row_offset + 1
        ttk.Label(parent, text='结算附件:').grid(
            row=attachment_row, column=0, sticky=tk.NW, padx=4, pady=4,
        )
        attachment_frame = ttk.Frame(parent)
        attachment_frame.grid(
            row=attachment_row, column=1, columnspan=7, sticky=tk.EW, padx=4, pady=4,
        )
        self.attachment_tree = ttk.Treeview(
            attachment_frame,
            columns=('file_name', 'file_type', 'file_size', 'uploaded_at'),
            show='headings',
            height=4,
        )
        for column, header, width in (
            ('file_name', '文件名', 360), ('file_type', '格式', 90),
            ('file_size', '大小', 100), ('uploaded_at', '上传时间', 155),
        ):
            self.attachment_tree.heading(column, text=header)
            self.attachment_tree.column(column, width=width, stretch=False, anchor=tk.W)
        self.attachment_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        attachment_scrollbar = ttk.Scrollbar(
            attachment_frame, orient=tk.VERTICAL, command=self.attachment_tree.yview,
        )
        attachment_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.attachment_tree.configure(yscrollcommand=attachment_scrollbar.set)
        self.attachment_click_controller = AttachmentClickPreviewController(
            self.attachment_tree, '#1', self.get_attachment_by_item_id, parent=self.parent,
        )
        attachment_actions = ttk.Frame(parent)
        attachment_actions.grid(row=attachment_row + 1, column=1, columnspan=7, sticky=tk.W, padx=4, pady=(0, 4))
        ttk.Label(attachment_actions, text='双击文件名使用默认程序打开').pack(side=tk.LEFT, padx=(0, 12))
        ttk.Button(attachment_actions, text='上传附件', command=self.upload_settlement_attachment).pack(side=tk.LEFT, padx=4)
        ttk.Button(attachment_actions, text='下载附件', command=self.download_selected_attachment).pack(side=tk.LEFT, padx=4)
        ttk.Button(attachment_actions, text='删除附件', command=self.delete_selected_attachment).pack(side=tk.LEFT, padx=4)
        for col in (1, 3, 5, 7):
            parent.columnconfigure(col, weight=1, minsize=120)

    def refresh(self, selected_id=None):
        for item in self.tree.get_children():
            self.tree.delete(item)
        rows = self.ledger_tools.prepare_rows(get_settlement_rows(db))
        rows = sort_settlement_rows(rows, self.sort_column, self.sort_descending)
        for column, header in zip(self.columns, self.headers):
            suffix = ''
            if column == self.sort_column:
                suffix = ' [降]' if self.sort_descending else ' [升]'
            self.tree.heading(column, text=header + suffix)

        selected_item = None
        target_id = selected_id if selected_id is not None else self.current_id
        for row in rows:
            checked = '☑' if row['settlement_id'] in self.checked_settlement_ids else '☐'
            tags = ('settlement_in_progress',) if row.get('settlement_status') == SETTLEMENT_STATUS['结算中'] else ()
            item_id = self.tree.insert(
                '', tk.END,
                values=(checked,) + settlement_list_values(row, self.business_columns),
                tags=tags,
            )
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
        if column == 'selected':
            return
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
        self.current_id = int(self.tree.item(selection[0])['values'][1])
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
        self.load_attachments()

    def on_settlement_checkbox_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell' or self.tree.identify_column(event.x) != '#1':
            return
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        settlement_id = int(self.tree.item(item_id)['values'][1])
        if settlement_id in self.checked_settlement_ids:
            self.checked_settlement_ids.remove(settlement_id)
        else:
            self.checked_settlement_ids.add(settlement_id)
        self.tree.set(item_id, 'selected', '☑' if settlement_id in self.checked_settlement_ids else '☐')
        self.ledger_tools.sync_selection_button()
        return 'break'

    def on_settlement_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell' or self.tree.identify_column(event.x) == '#1':
            return 'break'
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        self.tree.selection_set(item_id)
        self.tree.focus(item_id)
        self.on_select(None)
        self.open_edit_settlement()
        return 'break'

    def load_attachments(self):
        for item in self.attachment_tree.get_children():
            self.attachment_tree.delete(item)
        if not self.current_id:
            return
        self.current_attachments = list_attachments('contract_settlement', self.current_id)
        for attachment in self.current_attachments:
            self.attachment_tree.insert(
                '', tk.END,
                iid=str(attachment['attachment_id']),
                values=(
                    attachment.get('file_name') or '',
                    attachment.get('file_type') or '',
                    format_attachment_size(attachment.get('file_size')),
                    attachment.get('uploaded_at') or '',
                ),
            )

    def get_selected_attachment(self):
        selection = self.attachment_tree.selection()
        if not selection:
            return None
        return next((item for item in self.current_attachments if str(item['attachment_id']) == str(selection[0])), None)

    def upload_settlement_attachment(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条结算记录')
            return
        path = filedialog.askopenfilename(parent=self.parent)
        if not path:
            return
        try:
            create_attachment_record(path, 'contract_settlement', self.current_id, '结算附件')
            sync_settlement_primary_attachment(db, self.current_id)
            self.load_attachments()
        except Exception as exc:
            messagebox.showerror('错误', f'上传附件失败: {exc}')

    def download_selected_attachment(self):
        attachment = self.get_selected_attachment()
        if not attachment:
            messagebox.showwarning('提示', '请选择要下载的附件')
            return
        target = filedialog.asksaveasfilename(parent=self.parent, title='下载附件', initialfile=attachment['file_name'])
        if target:
            try:
                shutil.copy2(attachment['file_path'], target)
            except Exception as exc:
                messagebox.showerror('错误', f'下载附件失败: {exc}')

    def delete_selected_attachment(self):
        attachment = self.get_selected_attachment()
        if not attachment:
            messagebox.showwarning('提示', '请选择要删除的附件')
            return
        if not messagebox.askyesno('确认删除', f'确定删除附件“{attachment["file_name"]}”？'):
            return
        try:
            delete_attachment_record(attachment['attachment_id'])
            sync_settlement_primary_attachment(db, self.current_id)
            self.load_attachments()
        except Exception as exc:
            messagebox.showerror('错误', f'删除附件失败: {exc}')

    def on_attachment_double_click(self, event):
        if self.attachment_tree.identify_region(event.x, event.y) != 'cell':
            return 'break'
        item_id = self.attachment_tree.identify_row(event.y)
        if not item_id:
            return 'break'
        self.attachment_tree.selection_set(item_id)
        self.attachment_tree.focus(item_id)
        attachment = next(
            (item for item in list_attachments('contract_settlement', self.current_id)
             if str(item['attachment_id']) == str(item_id)),
            None,
        )
        if not attachment or not attachment.get('file_path'):
            messagebox.showwarning('提示', '附件文件不存在')
            return 'break'
        path = attachment['file_path']
        if not os.path.isfile(path):
            messagebox.showwarning('提示', '附件文件不存在')
            return 'break'
        try:
            os.startfile(path)
        except OSError as exc:
            messagebox.showerror('打开附件失败', str(exc))
        return 'break'

    def get_attachment_by_item_id(self, item_id):
        return next(
            (item for item in self.current_attachments if str(item['attachment_id']) == str(item_id)),
            None,
        )

    def set_text(self, widget, value):
        widget.configure(state=tk.NORMAL)
        widget.delete('1.0', tk.END)
        widget.insert('1.0', value or '')
        widget.configure(state=tk.NORMAL)

    def clear_detail(self):
        self.current_id = None
        for variable in self.detail_vars.values():
            variable.set('')
        self.set_text(self.basis_text, '')
        self.set_text(self.remark_text, '')
        for item in self.attachment_tree.get_children():
            self.attachment_tree.delete(item)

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
        selected_ids = set(self.checked_settlement_ids)
        if not selected_ids and self.current_id:
            selected_ids = {self.current_id}
        if not selected_ids:
            messagebox.showwarning('提示', '请先选择一条结算记录')
            return
        if not confirm_batch_delete(self.parent, '结算台账', len(selected_ids)):
            return
        try:
            for settlement_id in selected_ids:
                delete_settlement(db, settlement_id)
        except Exception as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        self.checked_settlement_ids.difference_update(selected_ids)
        self.refresh()
        messagebox.showinfo('成功', f'已删除 {len(selected_ids)} 条结算记录')
