# ============================================================
# 变更签证台账 - 只读总览 + 独立录入窗口
# ============================================================

import os
import queue
import shutil
import sqlite3
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import (
    create_attachment_record,
    delete_attachment_record,
    list_attachments,
)
from src.models.db_manager import db
from src.views.dialog_positioning import create_centered_toplevel
from src.models.contract_change_recognizer import recognize_change_file
from src.views.contract_master_view import AiReviewSettingsDialog, RecognitionProgressDialog, TextReportDialog
from src.views.contract_selector import SearchableContractSelector
from src.views.date_picker import DatePickerEntry
from src.views.attachment_preview import AttachmentClickPreviewController, AttachmentLinkPreviewController
from src.views.ledger_export import ExportColumn, LedgerToolController, confirm_batch_delete
from src.views.ui_theme import (
    add_horizontal_scrollbar, autofit_treeview_columns, flash_required_fields,
    make_text_readonly_selectable,
)


EFFECTIVE_STATUS = {'暂估待生效': 0, '已生效': 2}
EFFECTIVE_STATUS_LABELS = {value: key for key, value in EFFECTIVE_STATUS.items()}
CHANGE_TYPES = {'设计变更': 1, '工程签证': 2}
CHANGE_TYPE_LABELS = {value: key for key, value in CHANGE_TYPES.items()}
CHANGE_TYPE_FIELD_LABELS = {
    '设计变更': {
        'change_no': '变更编号', 'change_name': '变更名称', 'sign_date': '变更日期',
        'change_content': '变更内容',
    },
    '工程签证': {
        'change_no': '签证编号', 'change_name': '签证名称', 'sign_date': '签证日期',
        'change_content': '签证内容',
    },
}
NEUTRAL_CHANGE_FIELD_LABELS = {
    'change_no': '编号', 'change_name': '变更签证名称', 'sign_date': '变更日期', 'change_content': '变更内容',
}

NUMERIC_LIST_COLUMNS = {'change_id', 'change_amount'}
DATE_LIST_COLUMNS = {'sign_date', 'created_at', 'updated_at'}
CHANGE_MANUAL_ENTRY_STYLE = 'ChangeManual.TEntry'
CHANGE_MANUAL_COMBO_STYLE = 'ChangeManual.TCombobox'


def configure_change_field_styles():
    style = ttk.Style()
    style.configure(CHANGE_MANUAL_ENTRY_STYLE, fieldbackground='#EAF3FF', bordercolor='#B8D9FF')
    style.map(CHANGE_MANUAL_ENTRY_STYLE, fieldbackground=[('readonly', '#EAF3FF'), ('focus', '#FFFFFF')])
    style.configure(CHANGE_MANUAL_COMBO_STYLE, fieldbackground='#EAF3FF', bordercolor='#B8D9FF')
    style.map(CHANGE_MANUAL_COMBO_STYLE, fieldbackground=[('readonly', '#EAF3FF'), ('focus', '#FFFFFF')])


def add_field_label(parent, text, row, column, required=False, sticky=tk.E):
    frame = ttk.Frame(parent)
    frame.grid(row=row, column=column, sticky=sticky, padx=4, pady=4)
    label = ttk.Label(frame, text=f'{text}:')
    label.pack(side=tk.LEFT)
    if required:
        ttk.Label(frame, text='*', foreground='#C62828', font=('Microsoft YaHei', 10, 'bold')).pack(
            side=tk.LEFT, padx=(2, 0)
        )
    return label


def parse_contract_id(contract_text):
    if not contract_text:
        return None
    try:
        return int(contract_text.split('ID:')[-1].rstrip(')'))
    except (ValueError, IndexError):
        return None


def get_change_recognition_field_labels(recognized):
    """Return the user-facing recognition fields for the detected change type."""
    change_type = (recognized or {}).get('change_type')
    labels = CHANGE_TYPE_FIELD_LABELS.get(change_type, NEUTRAL_CHANGE_FIELD_LABELS)
    return {'change_type': '变更类型', **labels, 'change_amount': '增减金额'}


def parse_change_amount(amount_text):
    try:
        return float(str(amount_text or '').strip() or 0)
    except ValueError as exc:
        raise ValueError('增减金额必须是数字，正数代表增加，负数代表减少') from exc


def validate_required_text(value, field_name):
    value = str(value or '').strip()
    if not value:
        raise ValueError(f'{field_name}不能为空')
    return value


def validate_required_change_date(value):
    value = validate_required_text(value, '日期')
    try:
        datetime.strptime(value, '%Y-%m-%d')
    except ValueError as exc:
        raise ValueError('日期格式无效，请填写 YYYY-MM-DD') from exc
    return value


def validate_required_change_amount(value):
    if not str(value or '').strip():
        raise ValueError('增减金额不能为空')
    return parse_change_amount(value)


def format_money(value):
    return f'{float(value or 0):,.2f}'


def change_list_values(row, checked=False):
    """Build a complete list-row mapping for every configured change column."""
    return {
        'selected': '☑' if checked else '☐',
        'change_id': row['change_id'],
        'cost_category': row.get('cost_category') or '',
        'change_no': row['change_no'] or '',
        'change_name': row['change_name'] or '',
        'contract_no': row['contract_no'] or '',
        'contract_name': row['contract_name'] or '',
        'project_period': format_project_period(row),
        'change_type': CHANGE_TYPE_LABELS.get(row['change_type'], ''),
        'change_amount': format_money(row['change_amount']),
        'sign_date': row['sign_date'] or '',
        'approval_status': EFFECTIVE_STATUS_LABELS.get(row['approval_status'], ''),
        'attachment_name': row['attachment_name'] or (f'附件ID {row["file_id"]}' if row['file_id'] else ''),
        'created_at': row['created_at'] or '',
        'updated_at': row['updated_at'] or '',
    }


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
    if values.get('change_type') in (None, ''):
        raise ValueError('请选择变更类型')
    change_type = int(values['change_type'])
    if change_type not in CHANGE_TYPE_LABELS:
        raise ValueError('请选择变更类型')
    approval_status = int(values.get('approval_status', EFFECTIVE_STATUS['暂估待生效']))
    if approval_status not in EFFECTIVE_STATUS_LABELS:
        raise ValueError('请选择有效生效状态')

    return {
        'contract_id': contract_id,
        'project_period_id': project_period_id,
        'change_no': validate_required_text(values.get('change_no'), '编号'),
        'change_name': validate_required_text(values.get('change_name'), '变更签证名称'),
        'change_type': change_type,
        'change_content': validate_required_text(values.get('change_content'), '变更内容'),
        'change_amount': validate_required_change_amount(values.get('change_amount')),
        'sign_date': validate_required_change_date(values.get('sign_date')),
        'approval_status': approval_status,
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
        data['change_type'],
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
                contract_id, project_period_id, change_no, change_name, change_type,
                change_content, change_amount, sign_date, approval_status,
                file_id, remark
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
                change_type = ?,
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


def sync_change_primary_attachment(database, change_id):
    """Keep file_id aligned with the newest remaining change attachment."""
    attachments = list_attachments('contract_change', change_id, database=database)
    file_id = str(attachments[0]['attachment_id']) if attachments else None
    database.execute_write(
        '''UPDATE contract_change
           SET file_id = ?, updated_at = CURRENT_TIMESTAMP
           WHERE change_id = ?''',
        (file_id, change_id),
    )


def get_contract_change_rows(database):
    return database.execute_query(
        '''
        SELECT
            ch.change_id,
            ch.contract_id,
            ch.project_period_id,
            ch.change_no,
            ch.change_name,
            ch.change_type,
            CASE ch.change_type WHEN 1 THEN '设计变更' WHEN 2 THEN '工程签证' ELSE '' END AS change_type_label,
            ch.change_content,
            ch.change_amount,
            ch.sign_date,
            ch.approval_status,
            CASE ch.approval_status WHEN 0 THEN '暂估待生效' WHEN 2 THEN '已生效' ELSE '' END AS approval_status_label,
            ch.file_id,
            ch.remark,
            ch.created_at,
            ch.updated_at,
            c.contract_no,
            c.contract_name,
            COALESCE(c.cost_category, '建安成本') AS cost_category,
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
            (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS contract_amount_cost_included,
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
    return float(database.execute_query(sql, tuple(params))[0]['total'] or 0)


def sort_change_rows(rows, column, descending=False):
    def display_value(row, key):
        if key == 'project_period':
            return format_project_period(row)
        if key == 'approval_status':
            return EFFECTIVE_STATUS_LABELS.get(row.get('approval_status'), '')
        if key == 'change_type':
            return CHANGE_TYPE_LABELS.get(row.get('change_type'), '')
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
        self.existing_attachment_path = ''
        configure_change_field_styles()

        self.window = create_centered_toplevel(parent)
        self.window.title('修改变更签证' if change_id else '新建变更签证')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.geometry('1280x760')
        self.window.minsize(1160, 680)

        main = ttk.Frame(self.window, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        form = ttk.LabelFrame(main, text='变更签证源数据', padding=10)
        form.pack(fill=tk.X)
        self.fields = {}
        self.field_vars = {}

        add_field_label(form, '搜索合同', 0, 0)
        self.contract_options = get_contract_options(db)
        self.contract_selector = SearchableContractSelector(form, self.contract_options)
        self.contract_selector.grid(row=0, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)

        add_field_label(form, '变更类型', 1, 0, required=True)
        self.change_type_combo = ttk.Combobox(
            form, values=tuple(CHANGE_TYPES), width=22, state='readonly', style=CHANGE_MANUAL_COMBO_STYLE
        )
        self.change_type_combo.grid(row=1, column=1, sticky=tk.EW, padx=4, pady=4)
        self.change_type_combo.set('')
        self.change_type_combo.bind('<<ComboboxSelected>>', self.on_change_type_selected)

        add_field_label(form, '生效状态', 1, 2, required=True)
        self.approval_status_combo = ttk.Combobox(
            form, values=tuple(EFFECTIVE_STATUS), width=22, state='readonly', style=CHANGE_MANUAL_COMBO_STYLE
        )
        self.approval_status_combo.grid(row=1, column=3, sticky=tk.EW, padx=4, pady=4)
        self.approval_status_combo.set('暂估待生效')

        definitions = [
            ('change_no', '签证编号', 2, 0), ('change_name', '签证名称', 2, 1),
            ('sign_date', '签证日期', 2, 2), ('change_amount', '增减金额', 3, 0),
            ('remark', '备注', 3, 1),
        ]
        self.field_labels = {}
        required_field_keys = {'change_no', 'change_name', 'sign_date', 'change_amount'}
        for key, label, row, col in definitions:
            field_label = add_field_label(
                form, label, row, col * 2, required=key in required_field_keys
            )
            self.field_labels[key] = field_label
            if key == 'sign_date':
                variable = tk.StringVar()
                date_picker = DatePickerEntry(
                    form, textvariable=variable, width=16, entry_style=CHANGE_MANUAL_ENTRY_STYLE,
                )
                date_picker.grid(row=row, column=col * 2 + 1, sticky=tk.EW, padx=4, pady=4)
                self.fields[key] = date_picker
                self.field_vars[key] = variable
            else:
                entry = ttk.Entry(form, width=22, style=CHANGE_MANUAL_ENTRY_STYLE)
                entry.grid(row=row, column=col * 2 + 1, sticky=tk.EW, padx=4, pady=4)
                self.fields[key] = entry
        self.field_labels['change_content'] = add_field_label(
            form, '内容', 4, 0, required=True, sticky=tk.NE
        )
        self.change_content_text = tk.Text(
            form, width=78, height=5, wrap=tk.WORD, background='#EAF3FF',
            borderwidth=1, relief=tk.SOLID, highlightthickness=1,
            highlightbackground='#B8D9FF', highlightcolor='#B8D9FF', insertbackground='#1C1C1E',
        )
        self.change_content_text.grid(row=4, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)
        self.update_type_field_labels()

        for col in (1, 3, 5):
            form.columnconfigure(col, weight=1)

        file_frame = ttk.Frame(main)
        file_frame.pack(fill=tk.X, pady=(10, 0))
        self.file_label = tk.Label(file_frame, text='未选择附件', anchor=tk.W, foreground='#6B7280')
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

        if self.change_id:
            self.load_existing_change()

    def load_contracts(self, selected_id=None):
        self.contract_options = get_contract_options(db)
        self.contract_selector.set_options(self.contract_options, selected_id=selected_id)

    def on_change_type_selected(self, _event=None):
        self.update_type_field_labels()

    def update_type_field_labels(self):
        labels = CHANGE_TYPE_FIELD_LABELS.get(
            self.change_type_combo.get(), NEUTRAL_CHANGE_FIELD_LABELS
        )
        for key, label in labels.items():
            field_label = self.field_labels.get(key)
            if field_label is not None:
                field_label.configure(text=f'{label}:')

    def load_existing_change(self):
        row = get_contract_change_detail(db, self.change_id)
        if not row:
            messagebox.showerror('错误', '未找到要修改的变更签证记录', parent=self.window)
            self.window.destroy()
            return
        self.load_contracts(row['contract_id'])
        self.change_type_combo.set(CHANGE_TYPE_LABELS.get(row['change_type'], '设计变更'))
        self.update_type_field_labels()
        self.approval_status_combo.set(
            EFFECTIVE_STATUS_LABELS.get(row['approval_status'], '暂估待生效')
        )
        values = {
            'change_no': row['change_no'],
            'change_name': row['change_name'],
            'sign_date': row['sign_date'],
            'change_amount': row['change_amount'],
            'remark': row['remark'],
        }
        for label, value in values.items():
            self.set_field_value(label, '' if value is None else str(value))
        self.set_field_value('change_content', row['change_content'] or '')
        self.existing_file_id = row['file_id']
        self.existing_attachment_path = row.get('attachment_path') or ''
        if self.existing_file_id:
            attachment_name = row.get('attachment_name') or f'附件ID {self.existing_file_id}'
            self.update_file_label(attachment_name)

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
        self.file_label.config(text='未选择附件', foreground='#6B7280', cursor='')

    def open_ai_review_settings(self):
        AiReviewSettingsDialog(self.window)

    def get_field_value(self, key):
        if key == 'change_content':
            return self.change_content_text.get('1.0', 'end-1c').strip()
        if key in self.field_vars:
            return self.field_vars[key].get().strip()
        return self.fields[key].get().strip()

    def set_field_value(self, key, value):
        if key == 'change_content':
            self.change_content_text.delete('1.0', tk.END)
            self.change_content_text.insert('1.0', value)
            return
        if key in self.field_vars:
            self.field_vars[key].set(value)
            return
        self.fields[key].delete(0, tk.END)
        self.fields[key].insert(0, value)

    def apply_recognized_fields(self, recognized):
        recognized_type = recognized.get('change_type')
        if recognized_type in CHANGE_TYPES:
            self.change_type_combo.set(recognized_type)
            self.update_type_field_labels()
        applied = []
        for key in ('change_no', 'change_name', 'sign_date', 'change_content', 'change_amount'):
            value = recognized.get(key)
            if value:
                self.set_field_value(key, str(value))
                applied.append(key)
        return applied

    def on_recognize_file(self):
        if not self.file_path:
            messagebox.showwarning('提示', '请先选择变更签证附件', parent=self.window)
            return
        extension = os.path.splitext(self.file_path)[1].lower()
        if extension not in {'.docx', '.pdf'}:
            messagebox.showwarning('提示', '自动识别仅支持 Word .docx 或 PDF 文件', parent=self.window)
            return
        self.recognize_button.configure(state=tk.DISABLED)
        progress_dialog = RecognitionProgressDialog(self.window)
        result_queue = queue.Queue()

        def report_status(status):
            result_queue.put(('status', status))

        def recognize_worker():
            try:
                recognized = recognize_change_file(
                    self.file_path, progress_callback=report_status, include_source_text=True,
                )
                result_queue.put(('success', recognized))
            except Exception as exc:
                result_queue.put(('error', str(exc)))

        threading.Thread(target=recognize_worker, daemon=True).start()

        def poll_result():
            try:
                while True:
                    event, payload = result_queue.get_nowait()
                    if event == 'status':
                        progress_dialog.set_status(payload)
                        continue
                    progress_dialog.close()
                    self.recognize_button.configure(state=tk.NORMAL)
                    if event == 'error':
                        messagebox.showerror('识别失败', payload, parent=self.window)
                    else:
                        self.complete_recognition(payload)
                    return
            except queue.Empty:
                self.window.after(100, poll_result)

        self.window.after(100, poll_result)

    def complete_recognition(self, recognized):
        result = dict(recognized)
        result.pop('_source_text', None)
        applied = self.apply_recognized_fields(result)
        result['_applied_fields'] = ', '.join(applied) or '未识别到可回填字段'
        TextReportDialog(
            self.window,
            '变更签证识别结果',
            result,
            field_to_label=get_change_recognition_field_labels(result),
        )

    def collect_values(self):
        return {
            'contract_id': self.contract_selector.get_selected_id(),
            'change_type': CHANGE_TYPES.get(self.change_type_combo.get()),
            'change_no': self.get_field_value('change_no'),
            'change_name': self.get_field_value('change_name'),
            'change_content': self.get_field_value('change_content'),
            'change_amount': self.get_field_value('change_amount'),
            'sign_date': self.get_field_value('sign_date'),
            'approval_status': EFFECTIVE_STATUS.get(self.approval_status_combo.get()),
            'file_id': None if self.file_path else self.existing_file_id,
            'remark': self.get_field_value('remark'),
        }

    def on_save(self):
        missing = []
        if not self.contract_selector.get_selected_id():
            missing.append(self.contract_selector)
        if not self.change_type_combo.get():
            missing.append(self.change_type_combo)
        for key in ('change_no', 'change_name', 'change_content', 'change_amount', 'sign_date'):
            if not self.get_field_value(key):
                missing.append(self.change_content_text if key == 'change_content' else self.fields[key])
        if missing:
            flash_required_fields(missing)
            return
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
        self.current_attachments = []
        self.checked_change_ids = set()
        self.checked_attachment_ids = set()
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
        self.ledger_tools = LedgerToolController(
            self, actions, '变更签证', 'change_id', self.checked_change_ids, '签证日期', 'sign_date',
            (
                ExportColumn('change_no', '编号'), ExportColumn('change_name', '变更签证名称'),
                ExportColumn('contract_no', '原合同编号'), ExportColumn('contract_name', '原合同名称'),
                ExportColumn('project_name', '项目名称'), ExportColumn('period_name', '分期名称'),
                ExportColumn('change_type_label', '变更类型'), ExportColumn('change_amount', '增减金额', 'number'),
                ExportColumn('sign_date', '签证日期', 'date'), ExportColumn('approval_status_label', '生效状态'),
                ExportColumn('created_at', '创建时间'), ExportColumn('updated_at', '更新时间'),
            ),
            lambda row: f'{row.get("change_name")}_{row.get("change_no")}', 'contract_change', db,
            extra_filters=(
                ('变更类型', 'change_type_label', tuple(CHANGE_TYPES)),
                ('生效状态', 'approval_status_label', tuple(EFFECTIVE_STATUS)),
            ),
        )

        list_frame = ttk.LabelFrame(main, text='变更签证清单', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)
        self.business_columns = (
            'change_id', 'cost_category', 'change_no', 'change_name', 'contract_no', 'contract_name',
            'project_period', 'change_type', 'change_amount', 'sign_date', 'approval_status',
            'attachment_name', 'created_at', 'updated_at',
        )
        self.columns = ('selected',) + self.business_columns
        self.headers = ('选择',) + (
            'ID', '编号', '变更签证名称', '原合同编号', '原合同名称',
            '项目分期', '变更类型', '增减金额', '签证日期', '生效状态',
            '附件', '创建时间', '更新时间',
        )
        self.headers = self.headers[:2] + ('成本科目归属',) + self.headers[2:]
        self.tree = ttk.Treeview(list_frame, columns=self.columns, show='headings', height=12, style='Change.Treeview')
        style = ttk.Style(self.tree)
        style.configure('Change.Treeview.Heading', relief='solid', borderwidth=1)
        for column, header in zip(self.columns, self.headers):
            command = '' if column == 'selected' else lambda col=column: self.on_sort(col)
            self.tree.heading(column, text=header, command=command)
            self.tree.column(column, width=120, anchor=tk.W, stretch=False)
        self.tree.column('change_id', width=70, anchor=tk.CENTER)
        self.tree.column('selected', width=52, minwidth=52, stretch=False, anchor=tk.CENTER)
        self.tree.column('change_amount', width=110, anchor=tk.E)
        self.tree.column('change_name', width=160)
        self.tree.column('contract_name', width=190)
        self.tree.column('project_period', width=190)
        self.tree.column('created_at', width=150)
        self.tree.column('updated_at', width=150)
        self.tree['displaycolumns'] = tuple(
            column for column in self.columns if column != 'change_id'
        )

        vertical_scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        vertical_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=vertical_scrollbar.set)
        add_horizontal_scrollbar(list_frame, self.tree)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)
        self.tree.bind('<Button-1>', self.on_change_checkbox_click, add='+')
        self.tree.bind('<Double-1>', self.on_change_double_click, add='+')

    def build_detail_fields(self, parent):
        sections = [
            ('基础字段', [
                ('签证编号', 'change_no'), ('签证名称', 'change_name'), ('原合同编号', 'contract_no'),
                ('原合同名称', 'contract_name'), ('变更类型', 'change_type_label'), ('生效状态', 'approval_status_label'),
                ('项目名称', 'project_name'), ('项目分期', 'period_name'), ('分期编码', 'project_period_code'),
                ('签证日期', 'sign_date'), ('成本科目归属', 'cost_category'),
            ]),
            ('金额', [
                ('增减金额', 'change_amount'), ('签约金额', 'contract_amount_origin'), ('纳入成本金额', 'contract_amount_cost_included'), ('动态合同金额', 'contract_amount_dynamic'),
            ]),
            ('记录信息', [
                ('创建时间', 'created_at'), ('更新时间', 'updated_at'),
            ]),
        ]
        self.amount_keys = {'change_amount', 'contract_amount_origin', 'contract_amount_cost_included', 'contract_amount_dynamic'}
        self.detail_text_keys = {'change_content', 'remark'}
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

        text_fields = [('变更内容', 'change_content'), ('备注', 'remark')]
        for label, key in text_fields:
            ttk.Label(parent, text=f'{label}:').grid(row=row_offset, column=0, sticky=tk.NE, padx=4, pady=3)
            text = tk.Text(parent, height=2, wrap=tk.WORD, relief=tk.SOLID, borderwidth=1)
            text.grid(row=row_offset, column=1, columnspan=7, sticky=tk.EW, padx=4, pady=3)
            make_text_readonly_selectable(text)
            self.detail_vars[key] = text
            row_offset += 1

        ttk.Label(parent, text='签证附件:').grid(row=row_offset, column=0, sticky=tk.NW, padx=4, pady=4)
        attachment_frame = ttk.Frame(parent)
        attachment_frame.grid(row=row_offset, column=1, columnspan=7, sticky=tk.EW, padx=4, pady=4)
        self.attachment_tree = ttk.Treeview(
            attachment_frame,
            columns=('file_name', 'file_type', 'file_size', 'uploaded_at'),
            show='headings', height=4,
        )
        attachment_headers = ('文件名', '格式', '大小', '上传时间')
        widths = {'file_name': 360, 'file_type': 90, 'file_size': 100, 'uploaded_at': 155}
        for column, header in zip(self.attachment_tree['columns'], attachment_headers):
            self.attachment_tree.heading(column, text=header)
            self.attachment_tree.column(column, width=widths[column], stretch=False, anchor=tk.W)
        self.attachment_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        attachment_scrollbar = ttk.Scrollbar(attachment_frame, orient=tk.VERTICAL, command=self.attachment_tree.yview)
        attachment_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.attachment_tree.configure(yscrollcommand=attachment_scrollbar.set)
        self.attachment_click_controller = AttachmentClickPreviewController(
            self.attachment_tree, '#1', self.get_attachment_by_item_id, parent=self.parent,
        )

        attachment_actions = ttk.Frame(parent)
        attachment_actions.grid(row=row_offset + 1, column=1, columnspan=7, sticky=tk.W, padx=4, pady=(0, 4))
        ttk.Button(attachment_actions, text='上传附件', command=self.upload_change_attachment).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(attachment_actions, text='下载附件', command=self.download_selected_attachment).pack(side=tk.LEFT, padx=4)
        ttk.Button(attachment_actions, text='删除附件', command=self.delete_selected_attachment).pack(side=tk.LEFT, padx=4)

        for col in (0, 2, 4, 6):
            parent.columnconfigure(col, minsize=78)
        for col in (1, 3, 5, 7):
            parent.columnconfigure(col, weight=1, minsize=120)

    def refresh(self, selected_id=None):
        target_id = selected_id if selected_id is not None else self.current_id
        for item in self.tree.get_children():
            self.tree.delete(item)

        rows = self.ledger_tools.prepare_rows(get_contract_change_rows(db))
        rows = sort_change_rows(rows, self.sort_column, self.sort_descending)
        for column, header in zip(self.columns, self.headers):
            suffix = ''
            if column == self.sort_column:
                suffix = ' [降]' if self.sort_descending else ' [升]'
            self.tree.heading(column, text=header + suffix)

        selected_item = None
        for row in rows:
            item_id = str(row['change_id'])
            values = change_list_values(row, checked=row['change_id'] in self.checked_change_ids)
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
        row = get_contract_change_detail(db, self.current_id)
        if not row:
            self.clear_detail()
            return
        if hasattr(db, 'refresh_contract_rollups'):
            db.refresh_contract_rollups(row['contract_id'])
            row = get_contract_change_detail(db, self.current_id) or row

        detail_values = dict(row)
        detail_values.update({
            'change_type_label': CHANGE_TYPE_LABELS.get(row['change_type'], ''),
            'approval_status_label': EFFECTIVE_STATUS_LABELS.get(row['approval_status'], ''),
        })
        for key, target in self.detail_vars.items():
            value = detail_values.get(key)
            if key in self.detail_text_keys:
                self.set_text_value(target, value)
            else:
                target.set(format_money(value) if key in self.amount_keys else ('' if value is None else str(value)))
        self.load_attachments()

    def on_change_checkbox_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell' or self.tree.identify_column(event.x) != '#1':
            return
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        change_id = int(self.tree.item(item_id)['values'][1])
        if change_id in self.checked_change_ids:
            self.checked_change_ids.remove(change_id)
        else:
            self.checked_change_ids.add(change_id)
        self.tree.set(item_id, 'selected', '☑' if change_id in self.checked_change_ids else '☐')
        self.ledger_tools.sync_selection_button()
        return 'break'

    def on_change_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell' or self.tree.identify_column(event.x) == '#1':
            return 'break'
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        self.tree.selection_set(item_id)
        self.tree.focus(item_id)
        self.on_select(None)
        self.open_edit_change()
        return 'break'

    def set_text_value(self, widget, value):
        widget.configure(state=tk.NORMAL)
        widget.delete('1.0', tk.END)
        widget.insert('1.0', value or '')
        widget.configure(state=tk.NORMAL)

    def clear_detail(self):
        self.current_id = None
        self.current_attachments = []
        for key, target in self.detail_vars.items():
            if key in self.detail_text_keys:
                self.set_text_value(target, '')
            else:
                target.set('')
        for item in self.attachment_tree.get_children():
            self.attachment_tree.delete(item)

    @staticmethod
    def format_attachment_size(size):
        if size in (None, ''):
            return ''
        value = float(size)
        for unit in ('B', 'KB', 'MB', 'GB'):
            if value < 1024 or unit == 'GB':
                return f'{value:.0f} {unit}' if unit == 'B' else f'{value:.1f} {unit}'
            value /= 1024
        return ''

    def load_attachments(self):
        for item in self.attachment_tree.get_children():
            self.attachment_tree.delete(item)
        self.current_attachments = list_attachments('contract_change', self.current_id)
        for attachment in self.current_attachments:
            self.attachment_tree.insert(
                '', tk.END, iid=str(attachment['attachment_id']),
                values=(
                    attachment['file_name'], attachment.get('file_type') or '',
                    self.format_attachment_size(attachment.get('file_size')),
                    attachment.get('uploaded_at') or '',
                ),
            )

    def get_selected_attachment(self):
        selection = self.attachment_tree.selection()
        if not selection:
            return None
        return next(
            (item for item in self.current_attachments if str(item['attachment_id']) == str(selection[0])),
            None,
        )

    def get_attachment_by_item_id(self, item_id):
        return next(
            (item for item in self.current_attachments if str(item['attachment_id']) == str(item_id)),
            None,
        )

    def on_attachment_double_click(self, _event):
        self.preview_selected_attachment()

    def upload_change_attachment(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条变更签证记录')
            return
        path = filedialog.askopenfilename(parent=self.parent.winfo_toplevel(), title='上传变更签证附件')
        if not path:
            return
        try:
            create_attachment_record(
                path, related_table='contract_change', related_id=self.current_id,
                description='变更签证附件',
            )
            sync_change_primary_attachment(db, self.current_id)
        except Exception as exc:
            messagebox.showerror('错误', f'上传附件失败: {exc}')
            return
        self.on_select(None)

    def delete_selected_attachment(self):
        attachment = self.get_selected_attachment()
        if not attachment:
            messagebox.showwarning('提示', '请先选择一个附件')
            return
        if not messagebox.askyesno('确认删除', f'确定删除附件“{attachment["file_name"]}”？'):
            return
        try:
            delete_attachment_record(attachment['attachment_id'])
            sync_change_primary_attachment(db, self.current_id)
        except Exception as exc:
            messagebox.showerror('错误', f'删除附件失败: {exc}')
            return
        self.on_select(None)

    def preview_selected_attachment(self):
        attachment = self.get_selected_attachment()
        if not attachment:
            messagebox.showwarning('提示', '请先选择一个附件')
            return
        if not os.path.isfile(attachment['file_path']):
            messagebox.showerror('错误', f'附件文件不存在：\n{attachment["file_path"]}')
            return
        try:
            os.startfile(attachment['file_path'])
        except Exception as exc:
            messagebox.showerror('错误', f'打开附件失败: {exc}')

    def download_selected_attachment(self):
        attachment = self.get_selected_attachment()
        if not attachment:
            messagebox.showwarning('提示', '请先选择一个附件')
            return
        if not os.path.isfile(attachment['file_path']):
            messagebox.showerror('错误', f'附件文件不存在：\n{attachment["file_path"]}')
            return
        target_path = filedialog.asksaveasfilename(
            parent=self.parent.winfo_toplevel(), title='下载附件', initialfile=attachment['file_name'],
        )
        if not target_path:
            return
        try:
            shutil.copy2(attachment['file_path'], target_path)
        except Exception as exc:
            messagebox.showerror('错误', f'下载附件失败: {exc}')
            return
        messagebox.showinfo('成功', f'附件已保存到：\n{target_path}')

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
        selected_ids = set(self.checked_change_ids)
        if not selected_ids and self.current_id:
            selected_ids = {self.current_id}
        if not selected_ids:
            messagebox.showwarning('提示', '请先选择一条变更签证记录')
            return
        if not confirm_batch_delete(self.parent, '变更签证', len(selected_ids)):
            return
        try:
            for change_id in selected_ids:
                delete_contract_change(db, change_id)
        except sqlite3.IntegrityError as exc:
            messagebox.showerror('错误', f'删除失败，记录仍被引用: {exc}')
            return
        except Exception as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        self.checked_change_ids.difference_update(selected_ids)
        self.refresh()
        messagebox.showinfo('成功', f'已删除 {len(selected_ids)} 条变更签证')
