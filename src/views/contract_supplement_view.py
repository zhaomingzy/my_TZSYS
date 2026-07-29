# ============================================================
# 补充合同台账 - 只读总览 + 独立录入窗口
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
from src.models.contract_recognizer import recognize_contract_file
from src.models.db_manager import db
from src.views.dialog_positioning import create_centered_toplevel
from src.services.contract_numbering import allocate as allocate_number, bind as bind_number, mark_deleted, next_sequence, registration as number_registration
from src.views.contract_master_view import AiReviewSettingsDialog, RecognitionProgressDialog, TextReportDialog
from src.views.contract_selector import SearchableContractSelector
from src.views.date_picker import DatePickerEntry
from src.views.attachment_preview import AttachmentClickPreviewController, AttachmentLinkPreviewController
from src.views.ledger_export import ExportColumn, LedgerToolController, confirm_batch_delete
from src.views.ui_theme import (
    add_horizontal_scrollbar, autofit_treeview_columns, flash_required_fields,
    make_text_readonly_selectable,
)


SUPPLEMENT_TYPES = {'一般补充': 1, '金额调整': 2, '工期调整': 3, '其他': 9}
SUPPLEMENT_TYPE_LABELS = {value: key for key, value in SUPPLEMENT_TYPES.items()}
SUPPLEMENT_STATUS = {'生效': 1, '失效': 0}
SUPPLEMENT_STATUS_LABELS = {value: key for key, value in SUPPLEMENT_STATUS.items()}
YES_NO = {'是': 1, '否': 0}
YES_NO_LABELS = {value: key for key, value in YES_NO.items()}
DATE_PATTERN = re.compile(r'^\d{4}-\d{2}-\d{2}$')

NUMERIC_LIST_COLUMNS = {'supplement_id', 'supplement_amount'}
DATE_LIST_COLUMNS = {'sign_date', 'effective_date', 'created_at', 'updated_at'}
SUPPLEMENT_MANUAL_ENTRY_STYLE = 'SupplementManual.TEntry'
SUPPLEMENT_MANUAL_COMBO_STYLE = 'SupplementManual.TCombobox'
SUPPLEMENT_MANUAL_TEXT_STYLE = 'SupplementManual.TText'

RECOGNIZED_FIELD_TO_SUPPLEMENT_FIELD = {
    'contract_no': '补充编号',
    'contract_name': '补充名称',
    'contract_amount_origin': '补充金额',
    'sign_date': '签订日期',
    'start_date': '生效日期',
}
SUPPLEMENT_REVIEW_FIELDS = tuple(RECOGNIZED_FIELD_TO_SUPPLEMENT_FIELD)
SUPPLEMENT_REQUIRED_FIELDS = ('contract_no', 'contract_name', 'contract_amount_origin', 'sign_date')

FILE_TYPE_STYLES = {
    'pdf': ('PDF', '#D04437'),
    'word': ('DOC', '#2B579A'),
    'excel': ('XLS', '#217346'),
    'powerpoint': ('PPT', '#C43E1C'),
    'image': ('IMG', '#875A9E'),
    'file': ('FILE', '#6B7280'),
}


def configure_supplement_field_styles():
    style = ttk.Style()
    style.configure(SUPPLEMENT_MANUAL_ENTRY_STYLE, fieldbackground='#EAF3FF', bordercolor='#B8D9FF')
    style.map(SUPPLEMENT_MANUAL_ENTRY_STYLE, fieldbackground=[('readonly', '#EAF3FF'), ('focus', '#FFFFFF')])
    style.configure(SUPPLEMENT_MANUAL_COMBO_STYLE, fieldbackground='#EAF3FF', bordercolor='#B8D9FF')
    style.map(SUPPLEMENT_MANUAL_COMBO_STYLE, fieldbackground=[('readonly', '#EAF3FF'), ('focus', '#FFFFFF')])
    style.configure(
        SUPPLEMENT_MANUAL_TEXT_STYLE,
        background='#EAF3FF', borderwidth=1, relief=tk.SOLID,
        highlightthickness=1, highlightbackground='#B8D9FF', highlightcolor='#B8D9FF',
        insertbackground='#1C1C1E',
    )


def get_attachment_file_type_style(file_name):
    extension = os.path.splitext(str(file_name or ''))[1].lower()
    if extension == '.pdf':
        return FILE_TYPE_STYLES['pdf']
    if extension in {'.doc', '.docx', '.rtf'}:
        return FILE_TYPE_STYLES['word']
    if extension in {'.xls', '.xlsx', '.csv'}:
        return FILE_TYPE_STYLES['excel']
    if extension in {'.ppt', '.pptx'}:
        return FILE_TYPE_STYLES['powerpoint']
    if extension in {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.webp'}:
        return FILE_TYPE_STYLES['image']
    return FILE_TYPE_STYLES['file']


def create_file_type_icons(master):
    icons = {}
    for key, (_label, color) in FILE_TYPE_STYLES.items():
        icon = tk.PhotoImage(master=master, width=14, height=16)
        icon.put('#FFFFFF', to=(0, 0, 14, 16))
        icon.put(color, to=(2, 1, 12, 15))
        icon.put('#FFFFFF', to=(3, 2, 11, 5))
        icon.put('#D1D5DB', to=(9, 1, 12, 4))
        icons[key] = icon
    return icons


def get_attachment_file_type_icon_key(file_name):
    label, _color = get_attachment_file_type_style(file_name)
    return {
        'PDF': 'pdf', 'DOC': 'word', 'XLS': 'excel', 'PPT': 'powerpoint', 'IMG': 'image',
    }.get(label, 'file')


def format_attachment_size(size):
    if size in (None, ''):
        return ''
    value = float(size)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if value < 1024 or unit == 'GB':
            return f'{value:.0f} {unit}' if unit == 'B' else f'{value:.1f} {unit}'
        value /= 1024
    return ''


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


def build_supplement_defaults(contract_no, contract_name, sequence_no):
    """Build the generated source fields for a new supplement agreement."""
    contract_no = str(contract_no or '').strip()
    contract_name = str(contract_name or '').strip()
    number = f'{contract_no}-B{int(sequence_no):02d}' if contract_no else ''
    name = f'{contract_name}补充协议' if contract_name else ''
    return {'supplement_no': number, 'supplement_name': name, 'name_suffix_start': len(contract_name)}


def get_contract_options(database):
    rows = database.execute_query(
        '''
        SELECT
            c.contract_id,
            c.project_period_id,
            c.contract_no,
            c.contract_name,
            COALESCE(c.cost_category, '建安成本') AS cost_category,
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


def recognized_supplement_field_values(recognized):
    """Return non-empty recognized values that can be safely applied to source fields."""
    values = {}
    for recognized_field, supplement_field in RECOGNIZED_FIELD_TO_SUPPLEMENT_FIELD.items():
        value = recognized.get(recognized_field)
        if value not in (None, ''):
            values[supplement_field] = str(value)
    return values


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
    conn = database.connect()
    try:
        conn.execute('BEGIN')
        mark_deleted(conn, 'supplement', supplement_id)
        conn.execute('DELETE FROM contract_supplement WHERE supplement_id = ?', (supplement_id,))
        conn.commit()
    except Exception:
        conn.rollback(); raise
    if rows:
        database.refresh_contract_rollups(rows[0]['contract_id'])


def sync_supplement_primary_attachment(database, supplement_id):
    """Keep file_id pointing to the newest remaining supplement attachment."""
    attachments = list_attachments('contract_supplement', supplement_id, database=database)
    file_id = str(attachments[0]['attachment_id']) if attachments else None
    database.execute_write(
        '''UPDATE contract_supplement
           SET file_id = ?, updated_at = CURRENT_TIMESTAMP
           WHERE supplement_id = ?''',
        (file_id, supplement_id),
    )
    return file_id


def get_contract_supplements(database):
    return database.execute_query(
        '''
        SELECT
            s.*,
            CASE s.supplement_type WHEN 1 THEN '一般补充' WHEN 2 THEN '金额调整'
                WHEN 3 THEN '工期调整' WHEN 9 THEN '其他' ELSE '' END AS supplement_type_label,
            c.contract_no,
            c.contract_name,
            COALESCE(c.cost_category, '建安成本') AS cost_category,
            c.contract_amount_origin,
            (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS contract_amount_cost_included,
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
            (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS contract_amount_cost_included,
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
        self.existing_attachment_path = ''
        self.save_attachment_choice = None
        self.contract_options = []
        self.auto_supplement_number = True
        configure_supplement_field_styles()

        self.window = create_centered_toplevel(parent)
        self.window.title('修改补充合同' if supplement_id else '新建补充合同')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.geometry('1280x760')
        self.window.minsize(1160, 680)

        main = ttk.Frame(self.window, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        form = ttk.LabelFrame(main, text='补充合同源数据', padding=10)
        form.pack(fill=tk.X)
        self.fields = {}
        self.field_vars = {}
        definitions = [
            ('搜索合同', 0, 0),
            ('补充编号', 1, 0), ('补充类型', 1, 2),
            ('补充名称', 2, 0),
            ('补充金额', 3, 0), ('是否影响原金额', 3, 1), ('状态', 3, 2),
            ('签订日期', 4, 0), ('生效日期', 4, 1),
            ('备注', 5, 0),
        ]
        required_labels = {'补充编号', '补充名称', '补充金额', '签订日期'}
        for label, row, col in definitions:
            label_frame = ttk.Frame(form)
            label_frame.grid(row=row, column=col * 2, sticky=tk.E, padx=4, pady=4)
            ttk.Label(label_frame, text=f'{label}:').pack(side=tk.LEFT)
            if label in required_labels:
                ttk.Label(label_frame, text='*', foreground='#C62828', font=('Microsoft YaHei', 10, 'bold')).pack(
                    side=tk.LEFT, padx=(2, 0)
                )

        self.contract_options = get_contract_options(db)
        self.contract_selector = SearchableContractSelector(
            form,
            self.contract_options,
            on_selected=self.on_contract_selected,
            on_preview=self.on_contract_preview,
        )
        self.contract_selector.grid(row=0, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)

        for label, row, col in (
            ('补充编号', 1, 0),
            ('补充名称', 2, 0),
            ('补充金额', 3, 0),
            ('签订日期', 4, 0), ('生效日期', 4, 1),
            ('备注', 5, 0),
        ):
            if label in {'签订日期', '生效日期'}:
                variable = tk.StringVar()
                widget = DatePickerEntry(form, textvariable=variable, width=16, entry_style=SUPPLEMENT_MANUAL_ENTRY_STYLE)
                widget.grid(row=row, column=col * 2 + 1, sticky=tk.EW, padx=4, pady=4)
                self.fields[label] = widget
                self.field_vars[label] = variable
                continue
            if label == '备注':
                remark_frame = ttk.Frame(form)
                remark_frame.grid(row=row, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)
                entry = tk.Text(
                    remark_frame,
                    height=3,
                    wrap=tk.WORD,
                    background='#EAF3FF', relief=tk.SOLID, borderwidth=1,
                    highlightthickness=1, highlightbackground='#B8D9FF', highlightcolor='#B8D9FF',
                    insertbackground='#1C1C1E',
                )
                entry.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
                scrollbar = ttk.Scrollbar(remark_frame, orient=tk.VERTICAL, command=entry.yview)
                scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
                entry.configure(yscrollcommand=scrollbar.set)
                self.fields[label] = entry
                continue
            entry = ttk.Entry(form, width=22, style=SUPPLEMENT_MANUAL_ENTRY_STYLE)
            columnspan = 5 if label == '补充名称' else 1
            entry.grid(row=row, column=col * 2 + 1, columnspan=columnspan, sticky=tk.EW, padx=4, pady=4)
            self.fields[label] = entry

        self.type_combo = ttk.Combobox(form, values=tuple(SUPPLEMENT_TYPES), width=20, state='readonly', style=SUPPLEMENT_MANUAL_COMBO_STYLE)
        self.type_combo.set('一般补充')
        self.type_combo.grid(row=1, column=5, sticky=tk.EW, padx=4, pady=4)

        self.affects_combo = ttk.Combobox(form, values=tuple(YES_NO), width=20, state='readonly', style=SUPPLEMENT_MANUAL_COMBO_STYLE)
        self.affects_combo.set('是')
        self.affects_combo.grid(row=3, column=3, sticky=tk.EW, padx=4, pady=4)

        self.status_combo = ttk.Combobox(form, values=tuple(SUPPLEMENT_STATUS), width=20, state='readonly', style=SUPPLEMENT_MANUAL_COMBO_STYLE)
        self.status_combo.set('生效')
        self.status_combo.grid(row=3, column=5, sticky=tk.EW, padx=4, pady=4)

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

        self.attachment_status_var = tk.StringVar(value='附件保存状态：未决定')
        ttk.Label(main, textvariable=self.attachment_status_var).pack(anchor=tk.W, pady=(6, 0))

        action_frame = ttk.Frame(main)
        action_frame.pack(fill=tk.X, pady=(12, 0))
        ttk.Button(action_frame, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=4)
        ttk.Button(action_frame, text='取消', command=self.window.destroy).pack(side=tk.RIGHT, padx=4)

        self.load_contracts()
        if self.supplement_id:
            self.load_existing_supplement()
        elif self.auto_supplement_number:
            self.fields['补充编号'].configure(state='readonly')

    def on_contract_selected(self, contract_id):
        self.on_contract_preview(contract_id)

    def on_contract_preview(self, contract_id):
        if self.supplement_id:
            return
        rows = db.execute_query(
            'SELECT contract_no, contract_name FROM contract_master WHERE contract_id=?',
            (contract_id,),
        )
        defaults = {'supplement_no': '', 'supplement_name': '', 'name_suffix_start': 0}
        if rows:
            seq, _reuse = next_sequence(db.connect(), 'supplement', str(contract_id), True)
            defaults = build_supplement_defaults(rows[0]['contract_no'], rows[0]['contract_name'], seq)
        self.fields['补充编号'].configure(state='normal')
        self.set_field_value('补充编号', defaults['supplement_no'])
        self.fields['补充编号'].configure(state='readonly')
        self.set_field_value('补充名称', defaults['supplement_name'])
        name_entry = self.fields['补充名称']
        name_entry.selection_range(defaults['name_suffix_start'], tk.END)

    def load_contracts(self, selected_id=None):
        self.contract_options = get_contract_options(db)
        self.contract_selector.set_options(self.contract_options, selected_id=selected_id)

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
            self.set_field_value(label, '' if value is None else str(value))
        self.type_combo.set(SUPPLEMENT_TYPE_LABELS.get(row['supplement_type'], '一般补充'))
        self.affects_combo.set(YES_NO_LABELS.get(row['affects_origin_amount'], '是'))
        self.status_combo.set(SUPPLEMENT_STATUS_LABELS.get(row['status'], '生效'))
        self.existing_file_id = row['file_id']
        self.existing_attachment_path = row.get('file_path') or ''
        if self.existing_file_id:
            attachment_name = row.get('file_name') or f'附件ID {self.existing_file_id}'
            self.update_file_label(attachment_name)
        self.attachment_status_var.set('附件保存状态：保留已有附件')
        if number_registration(db.connect(), 'supplement', self.supplement_id):
            self.fields['补充编号'].configure(state='readonly')

    def browse_file(self):
        path = filedialog.askopenfilename(
            parent=self.window,
            filetypes=[
                ('合同文件', '*.doc *.docx *.pdf'),
                ('Word 文档', '*.doc *.docx'),
                ('PDF 文件', '*.pdf'),
                ('所有文件', '*.*'),
            ],
        )
        if path:
            self.file_path = path
            self.save_attachment_choice = None
            self.update_file_label(os.path.basename(path))
            self.attachment_status_var.set('附件保存状态：未决定')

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

    def get_field_value(self, label):
        if label in self.field_vars:
            return self.field_vars[label].get().strip()
        widget = self.fields[label]
        if isinstance(widget, tk.Text):
            return widget.get('1.0', 'end-1c').strip()
        return widget.get().strip()

    def set_field_value(self, label, value):
        if label in self.field_vars:
            self.field_vars[label].set(value)
            return
        widget = self.fields[label]
        if isinstance(widget, tk.Text):
            widget.delete('1.0', tk.END)
            widget.insert('1.0', value)
            return
        widget.delete(0, tk.END)
        widget.insert(0, value)

    def prompt_attachment_choice(self):
        if not self.file_path:
            self.save_attachment_choice = False
            self.attachment_status_var.set('附件保存状态：未选择文件')
            return False
        answer = messagebox.askyesno(
            '附件保存确认',
            '当前识别所选文件是否在保存补充合同时一并保存为该补充合同附件？',
            parent=self.window,
        )
        self.save_attachment_choice = answer
        self.attachment_status_var.set('附件保存状态：保存为补充合同附件' if answer else '附件保存状态：不保存为补充合同附件')
        return answer

    def ensure_attachment_choice(self):
        if not self.file_path:
            return False
        if self.save_attachment_choice is None:
            return self.prompt_attachment_choice()
        return self.save_attachment_choice

    def apply_recognized_fields(self, recognized):
        values = recognized_supplement_field_values(recognized)
        for label, value in values.items():
            self.set_field_value(label, value)
        return values

    def on_recognize_file(self):
        if not self.file_path:
            messagebox.showwarning('提示', '请先选择补充合同文件', parent=self.window)
            return
        self.recognize_button.configure(state=tk.DISABLED)
        progress_dialog = RecognitionProgressDialog(self.window)
        result_queue = queue.Queue()

        def report_status(status):
            result_queue.put(('status', status))

        def recognize_worker():
            try:
                result_queue.put(('success', recognize_contract_file(
                    self.file_path,
                    progress_callback=report_status,
                    include_source_text=True,
                    review_fields=SUPPLEMENT_REVIEW_FIELDS,
                    required_fields=SUPPLEMENT_REQUIRED_FIELDS,
                )))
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
                        payload.pop('_source_text', None)
                        self.apply_recognized_fields(payload)
                        TextReportDialog(self.window, '识别结果', payload)
                    return
            except queue.Empty:
                self.window.after(100, poll_result)

        self.window.after(100, poll_result)

    def collect_values(self):
        return {
            'contract_id': self.contract_selector.get_selected_id(),
            'supplement_no': self.get_field_value('补充编号'),
            'supplement_name': self.get_field_value('补充名称'),
            'supplement_type': SUPPLEMENT_TYPES.get(self.type_combo.get(), 1),
            'supplement_amount': self.get_field_value('补充金额'),
            'sign_date': self.get_field_value('签订日期'),
            'effective_date': self.get_field_value('生效日期'),
            'affects_origin_amount': YES_NO.get(self.affects_combo.get(), 1),
            'file_id': self.existing_file_id,
            'status': SUPPLEMENT_STATUS.get(self.status_combo.get(), 1),
            'remark': self.get_field_value('备注'),
        }

    def on_save(self):
        missing = []
        if not self.contract_selector.get_selected_id():
            missing.append(self.contract_selector)
        for label in ('补充编号', '补充名称', '补充金额', '签订日期'):
            if label == '补充编号' and self.auto_supplement_number and not self.supplement_id:
                continue
            if not self.get_field_value(label):
                missing.append(self.fields[label])
        if missing:
            flash_required_fields(missing)
            return
        try:
            values = self.collect_values()
            if self.auto_supplement_number and self.supplement_id is None:
                data = normalize_supplement_values(db, values)
                contract = db.execute_query('SELECT contract_no FROM contract_master WHERE contract_id=?', (data['contract_id'],))[0]
                conn = db.connect()
                try:
                    conn.execute('BEGIN')
                    registry_id, sequence_no = allocate_number(conn, 'supplement', str(data['contract_id']), True)
                    data['supplement_no'] = build_supplement_defaults(
                        contract['contract_no'], data['supplement_name'].removesuffix('补充协议'), sequence_no,
                    )['supplement_no']
                    cursor = conn.execute(
                        '''INSERT INTO contract_supplement
                           (contract_id, project_period_id, supplement_no, supplement_name, supplement_type,
                            supplement_amount, sign_date, effective_date, affects_origin_amount, file_id, status, remark)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                        (data['contract_id'], data['project_period_id'], data['supplement_no'], data['supplement_name'], data['supplement_type'], data['supplement_amount'], data['sign_date'], data['effective_date'], data['affects_origin_amount'], data['file_id'], data['status'], data['remark']),
                    )
                    supplement_id = cursor.lastrowid; bind_number(conn, registry_id, supplement_id); conn.commit()
                except Exception:
                    conn.rollback(); raise
                db.refresh_contract_rollups(data['contract_id'])
            else:
                supplement_id = save_contract_supplement(db, values, self.supplement_id)
            if self.file_path and self.ensure_attachment_choice():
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
        self.current_attachments = []
        self.checked_supplement_ids = set()
        self.checked_attachment_ids = set()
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
        self.ledger_tools = LedgerToolController(
            self, actions, '补充合同', 'supplement_id', self.checked_supplement_ids, '签订日期', 'sign_date',
            (
                ExportColumn('supplement_no', '补充编号'), ExportColumn('supplement_name', '补充名称'),
                ExportColumn('contract_no', '原合同编号'), ExportColumn('contract_name', '原合同名称'),
                ExportColumn('project_name', '项目名称'), ExportColumn('period_name', '分期名称'),
                ExportColumn('supplement_type_label', '补充类型'),
                ExportColumn('supplement_amount', '补充金额', 'number'),
                ExportColumn('sign_date', '签订日期', 'date'), ExportColumn('effective_date', '生效日期', 'date'),
                ExportColumn('created_at', '创建时间'), ExportColumn('updated_at', '更新时间'),
            ),
            lambda row: f'{row.get("supplement_name")}_{row.get("supplement_no")}',
            'contract_supplement', db,
            extra_filters=(('补充类型', 'supplement_type_label', tuple(SUPPLEMENT_TYPES)),),
        )

        list_frame = ttk.LabelFrame(main, text='补充合同清单', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        self.supplement_columns = (
            'supplement_id', 'cost_category', 'supplement_no', 'supplement_name', 'contract_no',
            'contract_name', 'project_period', 'supplement_type', 'supplement_amount',
            'sign_date', 'effective_date', 'affects_origin_amount',
            'file_id', 'created_at', 'updated_at',
        )
        self.columns = ('selected',) + self.supplement_columns
        self.headers = (
            '选择', 'ID', '补充编号', '补充名称', '原合同编号',
            '原合同名称', '项目分期', '补充类型', '补充金额',
            '签订日期', '生效日期', '影响原金额',
            '附件ID', '创建时间', '更新时间',
        )
        self.headers = self.headers[:2] + ('成本科目归属',) + self.headers[2:]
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
            command = '' if column == 'selected' else lambda col=column: self.on_sort(col)
            self.tree.heading(column, text=header, command=command)
            self.tree.column(column, width=110, anchor=tk.W, stretch=False)
        self.tree.column('selected', width=52, minwidth=52, stretch=False, anchor=tk.CENTER)
        self.tree.column('supplement_id', width=60, anchor=tk.CENTER)
        self.tree.column('supplement_name', width=170)
        self.tree.column('contract_name', width=190)
        self.tree.column('project_period', width=190)
        self.tree.column('created_at', width=150)
        self.tree.column('updated_at', width=150)
        self.tree['displaycolumns'] = tuple(
            column for column in self.columns
            if column not in {'supplement_id', 'file_id'}
        )

        vertical_scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        vertical_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=vertical_scrollbar.set)
        add_horizontal_scrollbar(list_frame, self.tree)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)
        self.tree.bind('<Button-1>', self.on_supplement_checkbox_click, add='+')
        self.tree.bind('<Double-1>', self.on_supplement_double_click, add='+')

    def build_detail_fields(self, parent):
        sections = [
            ('基础信息', [
                ('补充编号', 'supplement_no'), ('补充名称', 'supplement_name'), ('补充类型', 'supplement_type_label'),
                ('原合同编号', 'contract_no'), ('原合同名称', 'contract_name'), ('项目分期', 'project_period'),
                ('签订日期', 'sign_date'), ('生效日期', 'effective_date'),
                ('状态', 'status_label'), ('是否影响原金额', 'affects_origin_amount_label'),
                ('附件编号', 'file_id'), ('附件名称', 'file_name'), ('成本科目归属', 'cost_category'),
            ]),
            ('金额汇总', [
                ('补充金额', 'supplement_amount'), ('签约金额', 'contract_amount_origin'), ('纳入成本金额', 'contract_amount_cost_included'), ('原合同动态金额', 'contract_amount_dynamic'),
                ('附件类型', 'file_type'), ('创建时间', 'created_at'), ('更新时间', 'updated_at'),
            ]),
        ]
        self.amount_keys = {'supplement_amount', 'contract_amount_origin', 'contract_amount_cost_included', 'contract_amount_dynamic'}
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
        self.remark_text.configure(yscrollcommand=remark_scrollbar.set)
        make_text_readonly_selectable(self.remark_text)

        attachment_row = row_offset + 1
        ttk.Label(parent, text='合同附件:').grid(row=attachment_row, column=0, sticky=tk.NW, padx=4, pady=4)
        attachment_frame = ttk.Frame(parent)
        attachment_frame.grid(row=attachment_row, column=1, columnspan=7, sticky=tk.EW, padx=4, pady=4)
        self.attachment_tree = ttk.Treeview(
            attachment_frame,
            columns=('selected', 'file_name', 'file_type', 'file_size', 'uploaded_at'),
            show='tree headings',
            height=4,
        )
        headers = ('选择', '文件名', '格式', '大小', '上传时间')
        widths = {'selected': 52, 'file_name': 360, 'file_type': 90, 'file_size': 100, 'uploaded_at': 155}
        for column, header in zip(self.attachment_tree['columns'], headers):
            self.attachment_tree.heading(column, text=header)
            self.attachment_tree.column(column, width=widths[column], stretch=False,
                                        anchor=tk.CENTER if column == 'selected' else tk.W)
        self.attachment_tree.heading('#0', text='类型')
        self.attachment_tree.column('#0', width=62, stretch=False, anchor=tk.W)
        self.attachment_icons = create_file_type_icons(self.attachment_tree)
        self.attachment_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        attachment_scrollbar = ttk.Scrollbar(attachment_frame, orient=tk.VERTICAL, command=self.attachment_tree.yview)
        attachment_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.attachment_tree.configure(yscrollcommand=attachment_scrollbar.set)
        self.attachment_tree.bind('<Button-1>', self.on_attachment_checkbox_click, add='+')
        self.attachment_click_controller = AttachmentClickPreviewController(
            self.attachment_tree, '#2', self.get_attachment_by_item_id, parent=self.parent,
        )

        attachment_actions = ttk.Frame(parent)
        attachment_actions.grid(row=attachment_row + 1, column=1, columnspan=7, sticky=tk.W, padx=4, pady=(0, 4))
        ttk.Label(attachment_actions, text='双击文件名使用默认程序打开').pack(side=tk.LEFT, padx=(0, 12))
        ttk.Button(attachment_actions, text='上传附件', command=self.upload_supplement_attachment).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(attachment_actions, text='下载附件', command=self.download_selected_attachment).pack(side=tk.LEFT)
        ttk.Button(attachment_actions, text='删除附件', command=self.delete_selected_attachment).pack(side=tk.LEFT, padx=(4, 0))

        for col in (0, 2, 4, 6):
            parent.columnconfigure(col, minsize=90)
        for col in (1, 3, 5, 7):
            parent.columnconfigure(col, weight=1, minsize=120)

    def refresh(self, selected_id=None):
        target_id = selected_id if selected_id is not None else self.current_id
        for item in self.tree.get_children():
            self.tree.delete(item)
        rows = self.ledger_tools.prepare_rows(get_contract_supplements(db))
        rows = sort_supplement_rows(
            rows,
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
            checked = '☑' if row['supplement_id'] in self.checked_supplement_ids else '☐'
            item_id = self.tree.insert(
                '', tk.END, values=(checked,) + list_row_values(row, self.supplement_columns)
            )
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
        row = get_contract_supplement_detail(db, self.current_id)
        if not row:
            self.clear_detail()
            return
        self.populate_detail(row)
        self.load_attachments()

    def populate_detail(self, row):
        detail_values = dict(row)
        detail_values.update({
            'project_period': format_project_period(row),
            'supplement_type_label': SUPPLEMENT_TYPE_LABELS.get(row['supplement_type'], ''),
            'status_label': SUPPLEMENT_STATUS_LABELS.get(row['status'], ''),
            'affects_origin_amount_label': YES_NO_LABELS.get(row['affects_origin_amount'], ''),
        })
        for key, variable in self.detail_vars.items():
            value = detail_values.get(key, '')
            variable.set(format_money(value) if key in self.amount_keys else ('' if value is None else str(value)))
        self.set_remark(row.get('remark'))

    def set_remark(self, value):
        self.remark_text.configure(state=tk.NORMAL)
        self.remark_text.delete('1.0', tk.END)
        self.remark_text.insert('1.0', value or '')
        self.remark_text.configure(state=tk.NORMAL)

    def clear_detail(self):
        self.current_id = None
        self.current_attachments = []
        for variable in self.detail_vars.values():
            variable.set('')
        self.set_remark('')
        for item in self.attachment_tree.get_children():
            self.attachment_tree.delete(item)

    def on_supplement_checkbox_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell' or self.tree.identify_column(event.x) != '#1':
            return
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        supplement_id = int(self.tree.item(item_id)['values'][1])
        if supplement_id in self.checked_supplement_ids:
            self.checked_supplement_ids.remove(supplement_id)
        else:
            self.checked_supplement_ids.add(supplement_id)
        self.tree.set(item_id, 'selected', '☑' if supplement_id in self.checked_supplement_ids else '☐')
        self.ledger_tools.sync_selection_button()
        return 'break'

    def on_supplement_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell' or self.tree.identify_column(event.x) == '#1':
            return 'break'
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        self.tree.selection_set(item_id)
        self.tree.focus(item_id)
        self.on_select(None)
        self.open_edit_supplement()
        return 'break'

    def load_attachments(self):
        for item in self.attachment_tree.get_children():
            self.attachment_tree.delete(item)
        self.current_attachments = list_attachments('contract_supplement', self.current_id)
        self.checked_attachment_ids.intersection_update(
            {attachment['attachment_id'] for attachment in self.current_attachments}
        )
        for attachment in self.current_attachments:
            attachment_id = attachment['attachment_id']
            checked = '☑' if attachment_id in self.checked_attachment_ids else '☐'
            type_label, _color = get_attachment_file_type_style(attachment['file_name'])
            icon_key = get_attachment_file_type_icon_key(attachment['file_name'])
            self.attachment_tree.insert(
                '', tk.END, iid=str(attachment_id), text=type_label,
                image=self.attachment_icons[icon_key],
                values=(checked, attachment['file_name'], attachment.get('file_type') or '',
                        format_attachment_size(attachment.get('file_size')), attachment.get('uploaded_at') or ''),
            )

    def on_attachment_checkbox_click(self, event):
        if self.attachment_tree.identify_region(event.x, event.y) != 'cell' or self.attachment_tree.identify_column(event.x) != '#1':
            return
        item_id = self.attachment_tree.identify_row(event.y)
        if not item_id:
            return 'break'
        attachment_id = int(item_id)
        if attachment_id in self.checked_attachment_ids:
            self.checked_attachment_ids.remove(attachment_id)
        else:
            self.checked_attachment_ids.add(attachment_id)
        self.attachment_tree.set(item_id, 'selected', '☑' if attachment_id in self.checked_attachment_ids else '☐')
        return 'break'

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

    def on_attachment_double_click(self, event):
        if self.attachment_tree.identify_region(event.x, event.y) != 'cell' or self.attachment_tree.identify_column(event.x) != '#2':
            return 'break'
        item_id = self.attachment_tree.identify_row(event.y)
        if not item_id:
            return 'break'
        self.attachment_tree.selection_set(item_id)
        self.preview_selected_attachment()
        return 'break'

    def upload_supplement_attachment(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条补充合同记录')
            return
        path = filedialog.askopenfilename(parent=self.parent.winfo_toplevel(), title='上传补充合同附件')
        if not path:
            return
        try:
            attachment = create_attachment_record(
                path, related_table='contract_supplement', related_id=self.current_id,
                description='补充合同附件',
            )
            db.execute_write(
                'UPDATE contract_supplement SET file_id = ?, updated_at = CURRENT_TIMESTAMP WHERE supplement_id = ?',
                (str(attachment['attachment_id']), self.current_id),
            )
        except Exception as exc:
            messagebox.showerror('错误', f'上传附件失败: {exc}')
            return
        self.load_attachments()
        self.on_select(None)

    def delete_selected_attachment(self):
        selected_ids = set(self.checked_attachment_ids)
        if not selected_ids:
            attachment = self.get_selected_attachment()
            selected_ids = {attachment['attachment_id']} if attachment else set()
        if not selected_ids:
            messagebox.showwarning('提示', '请先选择一个附件')
            return
        if not messagebox.askyesno('确认删除', f'确定删除所选的 {len(selected_ids)} 个附件？'):
            return
        try:
            for attachment_id in selected_ids:
                delete_attachment_record(attachment_id)
            sync_supplement_primary_attachment(db, self.current_id)
        except Exception as exc:
            messagebox.showerror('错误', f'删除附件失败: {exc}')
            return
        self.checked_attachment_ids.difference_update(selected_ids)
        self.load_attachments()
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
            messagebox.showerror('错误', f'预览附件失败: {exc}')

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
        selected_ids = set(self.checked_supplement_ids)
        if not selected_ids and self.current_id:
            selected_ids = {self.current_id}
        if not selected_ids:
            messagebox.showwarning('提示', '请先选择一条补充合同记录')
            return
        if not confirm_batch_delete(self.parent, '补充合同', len(selected_ids)):
            return
        try:
            for supplement_id in selected_ids:
                delete_contract_supplement(db, supplement_id)
        except sqlite3.IntegrityError as exc:
            messagebox.showerror('错误', f'删除失败，记录仍被引用: {exc}')
            return
        except Exception as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        self.checked_supplement_ids.difference_update(selected_ids)
        self.refresh()
        messagebox.showinfo('成功', f'已删除 {len(selected_ids)} 条补充合同')
