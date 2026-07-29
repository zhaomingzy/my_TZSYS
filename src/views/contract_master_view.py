# ============================================================
# 合同台账 - 合同主档总览与新建
# ============================================================

import os
import queue
import shutil
import sqlite3
import threading
import tkinter as tk
import time
from datetime import date
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import (
    create_attachment_record, delete_attachment_record, get_attachment, list_attachments,
)
from src.models.ai_contract_reviewer import (
    PROVIDER_PRESETS,
    load_ai_review_settings,
    repair_batch_recognition_fields,
    save_ai_review_settings,
    test_ai_review_connection,
)
from src.models.contract_recognizer import (
    batch_recognize_contract_files,
    recognize_contract_file,
    recognized_to_contract_row,
)
from src.models.db_manager import db
from src.views.dialog_positioning import create_centered_toplevel
from src.services.app_settings import load_app_settings
from src.services.contract_numbering import (
    allocate as allocate_number, bind as bind_number, build_prefix, compose_number,
    preview_contract_number, registration as number_registration,
)
from src.services.credential_store import CredentialStoreError, read_api_key
from src.services.contract_similarity import (
    contract_similarity_signature, find_similar_contracts, similarity_reason,
)
from src.services.contract_deletion_service import (
    cascade_delete_contracts,
    dependency_summary_lines,
    get_contract_dependency_summary,
)
from src.views.date_picker import DatePickerEntry
from src.views.ledger_export import ExportColumn, LedgerToolController, confirm_batch_delete
from src.views.attachment_preview import (
    AttachmentClickPreviewController, AttachmentLinkPreviewController, open_attachment_preview_dialog,
)
from src.views.contract_similarity_review import ContractSimilarityReviewDialog
from src.views.ledger_import import (
    LedgerImportDialog, normalize_mapped_row, normalize_project_period_label, project_period_match_key,
    project_names_in_source_label, source_project_names, source_project_period_count,
    write_unimported_contract_report,
)
from src.views.ui_theme import (
    TickCheckbutton, add_horizontal_scrollbar, autofit_treeview_columns,
    flash_required_fields, install_treeview_cell_tooltips, make_text_readonly_selectable,
    mark_review_fields, select_all_on_focus,
)


PERFORMANCE_STATUS = {'履行中': 0, '履约结束': 1, '违约结束': 2, '已终止': 3}
SETTLEMENT_STATUS = {'未结算': 0, '结算中': 1, '已结算': 2, '无需结算': 3}
COST_CATEGORIES = ('土地成本', '建安成本', '管理费用', '营销费用', '财务费用')
PERFORMANCE_STATUS_LABELS = {value: key for key, value in PERFORMANCE_STATUS.items()}
SETTLEMENT_STATUS_LABELS = {value: key for key, value in SETTLEMENT_STATUS.items()}
CONTRACT_MANUAL_ENTRY_STYLE = 'ContractManual.TEntry'
CONTRACT_MANUAL_COMBO_STYLE = 'ContractManual.TCombobox'
CONTRACT_SYSTEM_ENTRY_STYLE = 'ContractSystem.TEntry'
CONTRACT_PAYMENT_TEXT_STYLE = 'ContractManual.TText'
CONTRACT_SYSTEM_TEXT_STYLE = 'ContractSystem.TText'

RECOGNIZED_FIELD_TO_LABEL = {
    'contract_no': '合同编号',
    'contract_name': '合同名称',
    'contract_party_a': '甲方单位',
    'contract_party_b': '乙方单位',
    'sign_date': '签约日期',
    'start_date': '履约开始',
    'end_date': '履约结束',
    'contract_amount_origin': '签约金额',
    'payment_method_desc': '付款方式',
}

NUMERIC_LIST_COLUMNS = {'contract_id', 'contract_amount_origin', 'contract_amount_cost_included', 'contract_amount_dynamic'}
BATCH_MISSING_CONTRACT_NO = '识别失败，需手工填报'

AMOUNT_FIELD_TOOLTIPS = {
    'contract_amount_origin': '签约金额：合同主档新建或修改时录入的合同签约金额，不包含后续补充合同和变更签证。',
    'contract_amount_cost_included': '纳入成本金额：签约金额减去不纳入成本金额，由系统实时计算，不可直接编辑。',
    'contract_amount_non_cost': '不纳入成本金额：合同签约金额中不计入成本的部分，由人工录入，范围不得小于 0 或大于签约金额。',
    'supplement_amount': '补充金额：该合同下所有标记为“影响原合同金额”的补充合同金额合计。',
    'change_amount': '累计变更金额：该合同下全部变更签证的增减金额合计；正数表示增加，负数表示减少。',
    'contract_amount_dynamic': '动态金额：存在“最终结算”记录时，取该最终结算金额；未存在最终结算时，等于纳入成本金额 + 补充金额 + 累计变更金额。最终结算金额为 0 时，动态金额也为 0。该金额由系统自动汇总，不可在合同主档直接编辑。',
    'settlement_amount': '合同结算金额：该合同下全部结算台账记录的结算金额合计。',
    'output_amount_confirmed': '累计确认产值：该合同下全部产值付款台账记录的“本条确认产值金额”合计。',
    'paid_amount': '累计实付款金额：该合同下全部产值付款台账记录的“本条实付款金额”合计。',
}


FILE_TYPE_STYLES = {
    'pdf': ('PDF', '#D04437'),
    'word': ('DOC', '#2B579A'),
    'excel': ('XLS', '#217346'),
    'powerpoint': ('PPT', '#C43E1C'),
    'image': ('IMG', '#875A9E'),
    'file': ('FILE', '#6B7280'),
}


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
        'PDF': 'pdf',
        'DOC': 'word',
        'XLS': 'excel',
        'PPT': 'powerpoint',
        'IMG': 'image',
    }.get(label, 'file')


class HoverTooltip:
    """Small delayed tooltip for read-only financial field explanations."""

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self.tooltip = None
        widget.bind('<Enter>', self.show, add='+')
        widget.bind('<Leave>', self.hide, add='+')
        widget.bind('<ButtonPress>', self.hide, add='+')

    def show(self, _event=None):
        if self.tooltip or not self.widget.winfo_viewable():
            return
        self.tooltip = tk.Toplevel(self.widget)
        self.tooltip.wm_overrideredirect(True)
        self.tooltip.wm_geometry(f'+{self.widget.winfo_rootx() + 18}+{self.widget.winfo_rooty() + 20}')
        ttk.Label(
            self.tooltip,
            text=self.text,
            justify=tk.LEFT,
            wraplength=360,
            padding=(8, 6),
        ).pack()

    def hide(self, _event=None):
        if self.tooltip:
            self.tooltip.destroy()
            self.tooltip = None


def configure_contract_field_styles():
    style = ttk.Style()
    style.configure(
        CONTRACT_MANUAL_ENTRY_STYLE,
        fieldbackground='#EAF3FF',
        bordercolor='#B8D9FF',
    )
    style.map(
        CONTRACT_MANUAL_ENTRY_STYLE,
        fieldbackground=[('readonly', '#EAF3FF'), ('focus', '#FFFFFF')],
    )
    style.configure(
        CONTRACT_MANUAL_COMBO_STYLE,
        fieldbackground='#EAF3FF',
        bordercolor='#B8D9FF',
    )
    style.map(
        CONTRACT_MANUAL_COMBO_STYLE,
        fieldbackground=[('readonly', '#EAF3FF'), ('focus', '#FFFFFF')],
    )
    style.configure(
        CONTRACT_SYSTEM_ENTRY_STYLE,
        fieldbackground='#F2F2F7',
        bordercolor='#D1D1D6',
    )
    style.map(
        CONTRACT_SYSTEM_ENTRY_STYLE,
        fieldbackground=[('readonly', '#F2F2F7')],
    )
    style.configure(
        CONTRACT_PAYMENT_TEXT_STYLE,
        background='#EAF3FF',
        borderwidth=1,
        relief=tk.SOLID,
        highlightthickness=1,
        highlightbackground='#B8D9FF',
        highlightcolor='#B8D9FF',
        insertbackground='#1C1C1E',
    )
    style.configure(
        CONTRACT_SYSTEM_TEXT_STYLE,
        background='#F2F2F7',
        borderwidth=1,
        relief=tk.SOLID,
        highlightthickness=1,
        highlightbackground='#D1D1D6',
        highlightcolor='#D1D1D6',
        insertbackground='#1C1C1E',
    )


class TreeviewReviewTooltip:
    """Show persisted recognition risks only while hovering the marker cell."""

    def __init__(self, tree, column_id, text_provider=None):
        self.tree = tree
        self.column_id = column_id
        self.text_provider = text_provider or (lambda _item_id: '')
        self.tooltip = None
        tree.bind('<Motion>', self.on_motion, add='+')
        tree.bind('<Leave>', self.hide, add='+')

    def on_motion(self, event):
        item_id = self.tree.identify_row(event.y)
        display_index = int(self.tree.identify_column(event.x).lstrip('#') or 0) - 1
        display_columns = self.tree.cget('displaycolumns')
        column_id = (
            display_columns[display_index]
            if isinstance(display_columns, tuple) and 0 <= display_index < len(display_columns)
            else ''
        )
        if (
            not item_id
            or self.tree.identify_region(event.x, event.y) != 'cell'
            or column_id != self.column_id
            or self.tree.set(item_id, 'review_marker') != '!'
        ):
            self.hide()
            return
        if self.tooltip:
            return
        self.tooltip = tk.Toplevel(self.tree)
        self.tooltip.wm_overrideredirect(True)
        self.tooltip.wm_geometry(f'+{event.x_root + 14}+{event.y_root + 14}')
        text = self.text_provider(item_id)
        if not text:
            self.hide()
            return
        ttk.Label(
            self.tooltip,
            text=f'识别风险，请人工核验：\n{text}',
            justify=tk.LEFT,
            wraplength=340,
            padding=(8, 6),
        ).pack()

    def hide(self, _event=None):
        if self.tooltip:
            self.tooltip.destroy()
            self.tooltip = None


class DangerousContractDeleteDialog:
    """Require a short cooling-off period before irreversible deletion."""

    def __init__(self, parent, contract_count, summary, countdown_seconds=5):
        self.confirmed = False
        self.remaining = countdown_seconds
        self.window = create_centered_toplevel(parent)
        self.window.title('高风险删除确认')
        self.window.geometry('500x360')
        self.window.resizable(False, False)
        self.window.transient(parent)
        self.window.grab_set()
        self.window.protocol('WM_DELETE_WINDOW', self.cancel)

        frame = ttk.Frame(self.window, padding=18)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(
            frame,
            text='将永久删除合同及全部下游数据',
            foreground='#B42318',
            font=('Microsoft YaHei', 13, 'bold'),
        ).pack(anchor=tk.W)
        ttk.Label(
            frame,
            text=f'本次将删除 {contract_count} 条合同主档，且该操作不可恢复。',
            foreground='#B42318',
        ).pack(anchor=tk.W, pady=(8, 10))

        impact = ttk.LabelFrame(frame, text='将一并删除', padding=8)
        impact.pack(fill=tk.BOTH, expand=True)
        lines = dependency_summary_lines(summary)
        ttk.Label(
            impact,
            text='\n'.join(lines) if lines else '未发现下游记录。',
            justify=tk.LEFT,
        ).pack(anchor=tk.W)

        self.countdown_var = tk.StringVar()
        ttk.Label(frame, textvariable=self.countdown_var, foreground='#B42318').pack(
            anchor=tk.W, pady=(12, 4)
        )
        buttons = ttk.Frame(frame)
        buttons.pack(fill=tk.X)
        ttk.Button(buttons, text='取消', command=self.cancel).pack(side=tk.RIGHT)
        self.delete_button = ttk.Button(
            buttons,
            text='彻底删除',
            command=self.confirm,
            state=tk.DISABLED,
        )
        self.delete_button.pack(side=tk.RIGHT, padx=(0, 8))
        self.update_countdown()
        self.window.wait_window()

    def update_countdown(self):
        if not self.window.winfo_exists():
            return
        if can_confirm_dangerous_delete(self.remaining):
            self.countdown_var.set(dangerous_delete_countdown_message(self.remaining))
            self.delete_button.configure(state=tk.NORMAL)
            return
        self.countdown_var.set(dangerous_delete_countdown_message(self.remaining))
        self.remaining -= 1
        self.window.after(1000, self.update_countdown)

    def confirm(self):
        if not can_confirm_dangerous_delete(self.remaining):
            return
        self.confirmed = True
        self.window.destroy()

    def cancel(self):
        self.window.destroy()


def can_confirm_dangerous_delete(remaining_seconds):
    return int(remaining_seconds or 0) <= 0


def dangerous_delete_countdown_message(remaining_seconds):
    if can_confirm_dangerous_delete(remaining_seconds):
        return '已可确认彻底删除。'
    return f'请等待 {int(remaining_seconds)} 秒后确认删除。'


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
        raise ValueError('签约金额必须是数字') from exc
    if amount < 0:
        raise ValueError('签约金额不能为负数')
    return amount


def validate_required_contract_amount_origin(amount_text):
    if not (amount_text or '').strip():
        raise ValueError('签约金额不能为空')
    return parse_contract_amount_origin(amount_text)


def validate_required_sign_date(value):
    value = (value or '').strip()
    if not value:
        raise ValueError('签约日期不能为空，请通过日期控件选择日期')
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError('签约日期格式无效，请选择有效日期') from exc
    return value


def resolve_contract_file_id(file_path, existing_file_id=None):
    return os.path.basename(file_path) if file_path else existing_file_id


def resolve_contract_review_attachment(
    file_path='', existing_file_id=None, contract_id=None,
    attachment_getter=get_attachment, attachments_lister=list_attachments,
):
    """Resolve the most relevant contract file for in-form recognition review."""
    if file_path:
        return {'file_path': file_path, 'file_name': os.path.basename(file_path)}
    if existing_file_id:
        attachment = attachment_getter(existing_file_id)
        if attachment:
            return attachment
    if contract_id:
        attachments = attachments_lister('contract_master', contract_id)
        if attachments:
            return attachments[0]
    return None


def open_contract_review_attachment(parent, file_path):
    """Open a contract attachment in a non-modal in-system preview window."""
    if not file_path or not os.path.isfile(file_path):
        raise FileNotFoundError(file_path or '')
    return open_attachment_preview_dialog(parent, file_path)


def format_amount(value):
    try:
        return f'{float(value or 0):,.2f}'
    except (TypeError, ValueError):
        return str(value or '')


def format_amount_wan(value):
    try:
        return f'{float(value or 0) / 10000:,.2f}'
    except (TypeError, ValueError):
        return str(value or '')


def resolve_batch_contract_no(recognized):
    return (recognized or {}).get('contract_no') or BATCH_MISSING_CONTRACT_NO


def format_attachment_size(size):
    try:
        size = int(size or 0)
    except (TypeError, ValueError):
        return ''
    if size >= 1024 * 1024:
        return f'{size / (1024 * 1024):.1f} MB'
    if size >= 1024:
        return f'{size / 1024:.1f} KB'
    return f'{size} B'


def contract_list_values(row, columns):
    return tuple(row[column] for column in columns)


def sort_contract_rows(rows, column, descending=False):
    def sort_key(row):
        value = row.get(column)
        if column in NUMERIC_LIST_COLUMNS:
            try:
                return (value is None, float(value or 0))
            except (TypeError, ValueError):
                return (True, 0)
        return (value is None, str(value or '').casefold())

    return sorted(rows, key=sort_key, reverse=descending)


def summarize_recognition(recognized, field_to_label=None):
    field_to_label = field_to_label or RECOGNIZED_FIELD_TO_LABEL
    recognized_labels = []
    missing_labels = []
    for field, label in field_to_label.items():
        value = recognized.get(field)
        if value not in (None, ''):
            recognized_labels.append((label, str(value)))
        else:
            missing_labels.append(label)
    return recognized_labels, missing_labels


RECOGNITION_RISK_FIELD_PREFIXES = {
    '合同编号': '合同编号',
    '合同名称': '合同名称',
    '甲方/发包人': '甲方单位',
    '乙方/承包人': '乙方单位',
    '签约日期': '签约日期',
    '签约金额': '签约金额',
    '原始合同金额': '签约金额',
}


def map_recognition_risks_to_fields(risks):
    """Return field-specific risks separately from document-level review notes."""
    matched = []
    general = []
    for risk in risks or ():
        risk = str(risk or '').strip()
        if not risk:
            continue
        for prefix, label in RECOGNITION_RISK_FIELD_PREFIXES.items():
            if risk.startswith(prefix):
                matched.append((label, risk))
                break
        else:
            general.append(risk)
    return matched, general


def build_recognition_message(recognized, field_to_label=None):
    recognized_labels, missing_labels = summarize_recognition(recognized, field_to_label)
    lines = ['已识别字段：']
    if recognized_labels:
        for label, value in recognized_labels:
            lines.append(f'- {label}: {value}')
    else:
        lines.append('- 无')
    lines.append('')
    lines.append('未识别字段：')
    if missing_labels:
        for label in missing_labels:
            lines.append(f'- {label}')
    else:
        lines.append('- 无')
    return '\n'.join(lines)


class TextReportDialog:
    def __init__(self, parent, title, recognized, field_to_label=None):
        self.window = create_centered_toplevel(parent)
        self.window.title(title)
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.minsize(640, 420)

        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)

        recognized_labels, missing_labels = summarize_recognition(recognized, field_to_label)
        ai_status = recognized.get('_ai_review_status')
        source_type = recognized.get('_source_type')
        pdf_type = recognized.get('_pdf_type')
        risks = recognized.get('_recognition_risks') or []
        if source_type:
            ttk.Label(frame, text=f'识别来源：{pdf_type or source_type} / {source_type}').pack(anchor=tk.W, pady=(0, 4))
        if ai_status:
            ttk.Label(frame, text=f'AI复核：{ai_status}').pack(anchor=tk.W, pady=(0, 8))
        if risks:
            tk.Label(
                frame, text='需人工核验：' + '；'.join(risks), foreground='#C62828',
                font=('Microsoft YaHei', 10, 'bold'), wraplength=590, justify=tk.LEFT,
            ).pack(anchor=tk.W, pady=(0, 8))
        ttk.Label(frame, text='已识别字段').pack(anchor=tk.W, pady=(0, 4))
        recognized_tree = ttk.Treeview(
            frame,
            columns=('field', 'value'),
            show='headings',
            height=max(4, min(9, len(recognized_labels))),
        )
        recognized_tree.heading('field', text='字段')
        recognized_tree.heading('value', text='识别结果')
        recognized_tree.column('field', width=120, stretch=False)
        recognized_tree.column('value', width=470, stretch=True)
        for label, value in recognized_labels:
            recognized_tree.insert('', tk.END, values=(label, value))
        if not recognized_labels:
            recognized_tree.insert('', tk.END, values=('提示', '未识别到可自动填充的字段'))
        recognized_tree.pack(fill=tk.BOTH, expand=True)

        tk.Label(
            frame,
            text='待补充字段',
            foreground='#C62828',
            font=('Microsoft YaHei', 10, 'bold'),
        ).pack(anchor=tk.W, pady=(12, 4))
        missing_text = '、'.join(missing_labels) if missing_labels else '无，全部字段已识别'
        tk.Label(
            frame,
            text=missing_text,
            foreground='#C62828' if missing_labels else '#1B5E20',
            font=('Microsoft YaHei', 10, 'bold'),
            wraplength=590,
            justify=tk.LEFT,
        ).pack(anchor=tk.W)

        button_frame = ttk.Frame(self.window, padding=(12, 0, 12, 12))
        button_frame.pack(fill=tk.X)
        ttk.Button(button_frame, text='确定', command=self.window.destroy).pack(side=tk.RIGHT)


class RecognitionProgressDialog:
    def __init__(self, parent):
        self.started_at = time.monotonic()
        self.window = create_centered_toplevel(parent)
        self.window.title('正在识别……')
        self.window.transient(parent.winfo_toplevel())
        self.window.resizable(False, False)
        self.window.protocol('WM_DELETE_WINDOW', lambda: None)
        self.window.geometry('360x150')

        frame = ttk.Frame(self.window, padding=16)
        frame.pack(fill=tk.BOTH, expand=True)
        self.status_var = tk.StringVar(value='正在识别……')
        self.elapsed_var = tk.StringVar(value='已耗时 0 秒')
        ttk.Label(frame, textvariable=self.status_var, font=('Microsoft YaHei', 11, 'bold')).pack(anchor=tk.W)
        self.progress = ttk.Progressbar(frame, mode='indeterminate', length=320)
        self.progress.pack(fill=tk.X, pady=(16, 8))
        self.progress.start(12)
        ttk.Label(frame, textvariable=self.elapsed_var).pack(anchor=tk.W)
        self.tick()

    def set_status(self, status):
        self.status_var.set(status)

    def tick(self):
        if not self.window.winfo_exists():
            return
        self.elapsed_var.set(f'已耗时 {int(time.monotonic() - self.started_at)} 秒')
        self.window.after(1000, self.tick)

    def close(self):
        if self.window.winfo_exists():
            self.progress.stop()
            self.window.destroy()


class AiReviewSettingsDialog:
    def __init__(self, parent):
        settings = load_ai_review_settings()
        self.window = create_centered_toplevel(parent)
        self.window.title('AI复核设置')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.resizable(False, False)

        self.enabled_var = tk.BooleanVar(value=settings['enabled'])
        self.provider_var = tk.StringVar(value=settings['provider'])
        self.api_key_var = tk.StringVar(value='')
        self.active_provider = settings['provider']
        self.model_var = tk.StringVar(value=settings['model'])
        self.base_url_var = tk.StringVar(value=settings['base_url'])

        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)
        TickCheckbutton(frame, text='启用 AI 复核', variable=self.enabled_var).grid(
            row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 8)
        )
        ttk.Label(frame, text='服务商:').grid(row=1, column=0, sticky=tk.E, padx=(0, 6), pady=4)
        self.provider_combo = ttk.Combobox(
            frame,
            textvariable=self.provider_var,
            values=tuple(PROVIDER_PRESETS),
            state='readonly',
            width=24,
        )
        self.provider_combo.grid(row=1, column=1, sticky=tk.W, pady=4)
        self.provider_combo.bind('<<ComboboxSelected>>', self.on_provider_changed)
        self.provider_combo['values'] = tuple(
            f"{key} | {preset['label']}" for key, preset in PROVIDER_PRESETS.items()
        )
        self.provider_combo.set(self.provider_display(settings['provider']))

        ttk.Label(frame, text='API Key:').grid(row=2, column=0, sticky=tk.E, padx=(0, 6), pady=4)
        ttk.Entry(frame, textvariable=self.api_key_var, width=44, show='*').grid(
            row=2, column=1, sticky=tk.EW, pady=4
        )
        ttk.Label(frame, text='模型:').grid(row=3, column=0, sticky=tk.E, padx=(0, 6), pady=4)
        self.model_combo = ttk.Combobox(
            frame,
            textvariable=self.model_var,
            width=30,
        )
        self.model_combo.grid(row=3, column=1, sticky=tk.W, pady=4)
        ttk.Label(frame, text='API 地址:').grid(row=4, column=0, sticky=tk.E, padx=(0, 6), pady=4)
        self.base_url_entry = ttk.Entry(frame, textvariable=self.base_url_var, width=44)
        self.base_url_entry.grid(row=4, column=1, sticky=tk.EW, pady=4)
        ttk.Label(
            frame,
            text='仅在字段缺失、乱码或低置信度时调用；API Key 保存在 Windows 凭据库。留空沿用已有凭据。',
            wraplength=420,
            justify=tk.LEFT,
        ).grid(row=5, column=0, columnspan=2, sticky=tk.W, pady=(8, 12))
        frame.columnconfigure(1, weight=1)
        buttons = ttk.Frame(frame)
        buttons.grid(row=6, column=0, columnspan=2, sticky=tk.E)
        ttk.Button(buttons, text='取消', command=self.window.destroy).pack(side=tk.RIGHT)
        ttk.Button(buttons, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=(0, 6))
        ttk.Button(buttons, text='测试连接', command=self.on_test_connection).pack(side=tk.RIGHT, padx=(0, 6))
        self.apply_provider_preset(settings['provider'], preserve_values=True)

    def provider_display(self, provider):
        preset = PROVIDER_PRESETS[provider]
        return f"{provider} | {preset['label']}"

    def selected_provider(self):
        return self.provider_combo.get().split(' | ', 1)[0]

    def on_provider_changed(self, _event=None):
        provider = self.selected_provider()
        self.active_provider = provider
        self.api_key_var.set('')
        self.apply_provider_preset(provider)

    def apply_provider_preset(self, provider, preserve_values=False):
        preset = PROVIDER_PRESETS[provider]
        if not preserve_values:
            self.base_url_var.set(preset['base_url'])
            self.model_var.set(preset['default_model'])
        self.model_combo.configure(values=preset['models'], state='normal')
        self.base_url_entry.configure(state='normal' if provider == 'custom' else 'readonly')

    def on_save(self):
        settings = self.build_settings()
        if self.enabled_var.get() and not settings['api_key']:
            messagebox.showwarning('提示', '启用 AI 复核前请填写 API Key', parent=self.window)
            return
        if self.enabled_var.get() and (not settings['model'] or not settings['base_url'].startswith(('http://', 'https://'))):
            messagebox.showwarning('提示', '请填写有效的模型名称和 API 地址', parent=self.window)
            return
        save_ai_review_settings(settings)
        self.window.destroy()

    def build_settings(self):
        provider = self.selected_provider()
        api_key = self.api_key_var.get().strip()
        if not api_key:
            try:
                api_key = read_api_key(provider)
            except CredentialStoreError:
                api_key = ''
        return {
            'enabled': self.enabled_var.get(),
            'provider': provider,
            'api_key': api_key,
            'model': self.model_var.get().strip(),
            'base_url': self.base_url_var.get().strip(),
        }

    def on_test_connection(self):
        settings = self.build_settings()
        if not settings['api_key'] or not settings['model'] or not settings['base_url'].startswith(('http://', 'https://')):
            messagebox.showwarning('提示', '测试连接前请填写 API Key、模型名称和有效 API 地址', parent=self.window)
            return
        try:
            model = test_ai_review_connection(settings)
        except Exception as exc:
            messagebox.showerror('测试失败', str(exc), parent=self.window)
            return
        messagebox.showinfo('测试成功', f'已连接模型：{model}', parent=self.window)


class ContractEntryDialog:
    def __init__(self, parent, on_saved, contract_id=None):
        self.on_saved = on_saved
        self.contract_id = contract_id
        self.existing_file_id = None
        self.file_path = None
        self.review_attachment = None
        self.save_attachment_choice = None
        self.review_status = None
        self.review_risks = []
        self.similarity_confirmed_signatures = set()
        self.number_settings = load_app_settings()
        self.system_number_mode = self.number_settings.get('contract_number_mode') == 'system'
        configure_contract_field_styles()

        self.window = create_centered_toplevel(parent)
        self.window.title('修改合同台账' if contract_id else '新建合同台账')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.geometry('1100x620')
        self.window.minsize(1000, 560)

        main = ttk.Frame(self.window, padding=12)
        main.pack(fill=tk.BOTH, expand=True)
        form = ttk.LabelFrame(main, text='合同录入信息', padding=10)
        form.pack(fill=tk.X)
        self.review_hint_frame = ttk.Frame(main)

        self.fields = {}
        self.field_vars = {}
        definitions = [
            ('合同编号', 0, 0), ('合同名称', 0, 1), ('甲方单位', 1, 0), ('乙方单位', 1, 1),
            ('签约日期', 2, 0), ('履约开始', 2, 1), ('履约结束', 2, 2),
            ('签约金额', 3, 0), ('项目分期', 3, 1), ('是否跨期', 3, 2),
            ('履约状态', 4, 0), ('是否需结算', 4, 1), ('结算状态', 4, 2),
        ]
        required_labels = {'合同编号', '合同名称', '签约日期', '签约金额', '项目分期', '是否需结算'}
        for label, row, col in definitions:
            label_frame = ttk.Frame(form)
            label_frame.grid(row=row, column=col * 2, sticky=tk.E, padx=4, pady=4)
            ttk.Label(label_frame, text=f'{label}:').pack(side=tk.LEFT)
            if label in required_labels:
                ttk.Label(label_frame, text='*', foreground='#C62828', font=('Microsoft YaHei', 10, 'bold')).pack(side=tk.LEFT, padx=(2, 0))

        for label, row, col in definitions:
            if label in ('项目分期', '是否跨期', '履约状态', '是否需结算', '结算状态'):
                continue
            if label == '签约日期':
                variable = tk.StringVar()
                widget = DatePickerEntry(
                    form,
                    textvariable=variable,
                    width=16,
                    entry_style=CONTRACT_MANUAL_ENTRY_STYLE,
                )
                widget.grid(row=row, column=col * 2 + 1, sticky=tk.EW, padx=4, pady=4)
                self.fields[label] = widget
                self.field_vars[label] = variable
            else:
                entry_width = 22
                columnspan = 1
                if label == '合同名称':
                    entry_width = 48
                    columnspan = 3
                elif label in ('甲方单位', '乙方单位'):
                    entry_width = 30
                entry = ttk.Entry(form, width=entry_width, style=CONTRACT_MANUAL_ENTRY_STYLE)
                entry.grid(
                    row=row,
                    column=col * 2 + 1,
                    columnspan=columnspan,
                    sticky=tk.EW,
                    padx=4,
                    pady=4,
                )
                self.fields[label] = entry

        self.period_combo = ttk.Combobox(form, width=20, state='readonly', style=CONTRACT_MANUAL_COMBO_STYLE)
        self.period_combo.grid(row=3, column=3, sticky=tk.EW, padx=4, pady=4)
        self.load_periods()

        ttk.Label(form, text='不纳入成本金额:').grid(row=5, column=0, sticky=tk.E, padx=4, pady=4)
        self.non_cost_amount_var = tk.StringVar(value='0')
        self.non_cost_amount_entry = ttk.Entry(form, textvariable=self.non_cost_amount_var, style=CONTRACT_MANUAL_ENTRY_STYLE)
        self.non_cost_amount_entry.grid(row=5, column=1, sticky=tk.EW, padx=4, pady=4)
        ttk.Label(form, text='纳入成本金额:').grid(row=5, column=2, sticky=tk.E, padx=4, pady=4)
        self.cost_included_amount_var = tk.StringVar(value='0.00')
        self.cost_included_amount_entry = ttk.Entry(form, textvariable=self.cost_included_amount_var, state='readonly', style=CONTRACT_SYSTEM_ENTRY_STYLE)
        self.cost_included_amount_entry.grid(row=5, column=3, sticky=tk.EW, padx=4, pady=4)

        ttk.Label(form, text='成本科目归属:').grid(row=6, column=0, sticky=tk.E, padx=4, pady=4)
        self.cost_category_combo = ttk.Combobox(
            form, values=COST_CATEGORIES, width=20, state='readonly', style=CONTRACT_MANUAL_COMBO_STYLE,
        )
        self.cost_category_combo.grid(row=6, column=1, sticky=tk.EW, padx=4, pady=4)
        self.cost_category_combo.set('建安成本')
        self.fields['签约金额'].bind('<KeyRelease>', self.update_cost_included_amount, add='+')
        self.non_cost_amount_entry.bind('<KeyRelease>', self.update_cost_included_amount, add='+')
        self.non_cost_amount_entry.bind('<FocusOut>', self.update_cost_included_amount, add='+')
        self.period_combo.bind('<<ComboboxSelected>>', self.update_contract_number_preview, add='+')
        self.cost_category_combo.bind('<<ComboboxSelected>>', self.update_contract_number_preview, add='+')

        self.cross_var = tk.StringVar(value='否')
        cross_frame = ttk.Frame(form)
        cross_frame.grid(row=3, column=5, sticky=tk.W, padx=4, pady=4)
        ttk.Radiobutton(cross_frame, text='是', variable=self.cross_var, value='是', command=self.on_cross_changed).pack(side=tk.LEFT)
        ttk.Radiobutton(cross_frame, text='否', variable=self.cross_var, value='否', command=self.on_cross_changed).pack(side=tk.LEFT, padx=(8, 0))

        self.performance_combo = ttk.Combobox(
            form,
            values=tuple(PERFORMANCE_STATUS),
            width=20,
            state='readonly',
            style=CONTRACT_MANUAL_COMBO_STYLE,
        )
        self.performance_combo.set('履行中')
        self.performance_combo.grid(row=4, column=1, sticky=tk.EW, padx=4, pady=4)
        self.settlement_required_combo = ttk.Combobox(
            form,
            values=('是', '否'),
            width=20,
            state='readonly',
            style=CONTRACT_MANUAL_COMBO_STYLE,
        )
        self.settlement_required_combo.grid(row=4, column=3, sticky=tk.EW, padx=4, pady=4)
        self.settlement_required_combo.bind('<<ComboboxSelected>>', self.on_settlement_required_changed)
        self.settlement_combo = ttk.Combobox(
            form,
            values=tuple(SETTLEMENT_STATUS),
            width=20,
            state='readonly',
            style=CONTRACT_MANUAL_COMBO_STYLE,
        )
        self.settlement_combo.set('未结算')
        self.settlement_combo.grid(row=4, column=5, sticky=tk.EW, padx=4, pady=4)

        ttk.Label(form, text='付款方式:').grid(row=7, column=0, sticky=tk.NE, padx=4, pady=4)
        payment_frame = ttk.Frame(form)
        payment_frame.grid(row=7, column=1, columnspan=5, sticky=tk.EW, padx=4, pady=4)
        payment_scrollbar = ttk.Scrollbar(payment_frame, orient=tk.VERTICAL)
        payment_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        payment_text = tk.Text(
            payment_frame,
            height=4,
            wrap=tk.WORD,
            yscrollcommand=payment_scrollbar.set,
            background='#EAF3FF',
            relief=tk.SOLID,
            borderwidth=1,
            highlightthickness=1,
            highlightbackground='#B8D9FF',
            highlightcolor='#B8D9FF',
            insertbackground='#1C1C1E',
        )
        payment_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        payment_scrollbar.configure(command=payment_text.yview)
        self.fields['付款方式'] = payment_text
        select_all_on_focus(self.fields.values())

        self.cross_project_label = ttk.Label(form, text='主属项目:')
        self.cross_project_combo = ttk.Combobox(
            form,
            values=db.get_project_names(),
            state='readonly',
            width=26,
            style=CONTRACT_MANUAL_COMBO_STYLE,
        )
        self.cross_project_combo.bind('<<ComboboxSelected>>', self.on_cross_project_selected)

        for col in (1, 3, 5):
            form.columnconfigure(col, weight=1)

        file_frame = ttk.Frame(main)
        file_frame.pack(fill=tk.X, pady=(10, 0))
        self.file_label = tk.Label(file_frame, text='未选择合同文件', anchor=tk.W, foreground='#6B7280')
        self.file_label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.file_label_preview_controller = AttachmentLinkPreviewController(
            self.file_label, self.get_review_attachment_path, parent=self.window,
        )
        ttk.Button(file_frame, text='选择文件', command=self.browse_file).pack(side=tk.LEFT, padx=4)
        self.recognize_button = ttk.Button(file_frame, text='识别字段', command=self.on_recognize_file)
        self.recognize_button.pack(side=tk.LEFT, padx=4)
        ttk.Button(file_frame, text='AI复核设置', command=self.open_ai_review_settings).pack(side=tk.LEFT, padx=4)

        self.attachment_status_var = tk.StringVar(value='附件保存状态：未决定')
        ttk.Label(main, textvariable=self.attachment_status_var).pack(anchor=tk.W, pady=(6, 0))

        action_frame = ttk.Frame(main)
        action_frame.pack(fill=tk.X, pady=(12, 0))
        self.save_button = ttk.Button(action_frame, text='保存', command=self.on_save)
        self.save_button.pack(side=tk.RIGHT, padx=4)
        self.reviewed_save_button = ttk.Button(
            action_frame, text='已复核完成并保存', command=lambda: self.on_save(review_status=1),
        )
        self.pending_save_button = ttk.Button(
            action_frame, text='待复核保存', command=lambda: self.on_save(review_status=0),
        )
        ttk.Button(action_frame, text='取消', command=self.window.destroy).pack(side=tk.RIGHT, padx=4)

        if self.contract_id:
            self.load_existing_contract()
        elif self.system_number_mode:
            self.fields['合同编号'].configure(state='readonly')
            self.update_contract_number_preview()

    def update_contract_number_preview(self, _event=None):
        if not self.system_number_mode:
            return
        period_id = parse_project_period_id(self.period_combo.get())
        period = None
        if self.cross_var.get() == '是' and self.cross_project_combo.get().strip():
            project_name = self.cross_project_combo.get().strip()
            periods = db.get_project_periods(
                include_inactive=True, include_virtual=True, project_name=project_name,
            )
            period = next(
                (item for item in periods if item['is_virtual_cross_period']),
                None,
            )
            if period is None:
                source_period = next(
                    (item for item in periods if not item['is_virtual_cross_period']),
                    None,
                )
                if source_period:
                    period = {key: source_period[key] for key in source_period.keys()}
                    period['period_code'] = 'KQ'
        if period is None and not period_id and self.contract_id:
            existing = db.execute_query(
                'SELECT project_period_id FROM contract_master WHERE contract_id = ?',
                (self.contract_id,),
            )
            period_id = existing[0]['project_period_id'] if existing else None
        if period is None:
            period = db.get_project_period(period_id) if period_id else None
        value = ''
        if period:
            try:
                registration = number_registration(db.connect(), 'contract', self.contract_id) if self.contract_id else None
                prefix = build_prefix(
                    self.number_settings, period.get('project_code'), period.get('period_code'),
                    self.cost_category_combo.get() or '建安成本',
                )
                value = (
                    compose_number(prefix, registration['sequence_no'], self.number_settings.get('contract_number_use_sequence', True))
                    if registration else
                    preview_contract_number(
                        db.connect(), period, self.cost_category_combo.get() or '建安成本', self.number_settings,
                    )
                )
            except ValueError:
                value = getattr(self, 'original_contract_no', '')
        elif self.contract_id:
            value = getattr(self, 'original_contract_no', '')
        self.fields['合同编号'].configure(state='normal')
        self.set_field_value('合同编号', value)
        self.fields['合同编号'].configure(state='readonly')

    def on_settlement_required_changed(self, _event=None):
        if self.settlement_required_combo.get() == '否':
            self.settlement_combo.set('无需结算')
        elif self.settlement_combo.get() == '无需结算':
            self.settlement_combo.set('未结算')

    def load_periods(self, selected_id=None, select_first=True):
        options = db.get_project_period_options(include_inactive=True)
        self.period_combo['values'] = [option['label'] for option in options]
        if selected_id is not None:
            for option in options:
                if option['id'] == selected_id:
                    self.period_combo.set(option['label'])
                    return
        if select_first and options and not self.period_combo.get():
            self.period_combo.set(options[0]['label'])

    def on_cross_changed(self):
        if self.cross_var.get() == '是':
            if not self.cross_project_combo.get():
                current_id = parse_project_period_id(self.period_combo.get())
                period = db.get_project_period(current_id) if current_id else None
                if period:
                    self.cross_project_combo.set(period['project_name'])
            self.cross_project_label.grid(row=6, column=2, sticky=tk.E, padx=4, pady=4)
            self.cross_project_combo.grid(row=6, column=3, columnspan=3, sticky=tk.EW, padx=4, pady=4)
            self.on_cross_project_selected()
            return
        self.cross_project_label.grid_remove()
        self.cross_project_combo.grid_remove()
        self.period_combo.set('')
        self.load_periods(select_first=False)
        self.update_contract_number_preview()

    def on_cross_project_selected(self, _event=None):
        project_name = self.cross_project_combo.get().strip()
        if self.cross_var.get() != '是' or not project_name:
            return
        self.period_combo['values'] = (f'{project_name} / 跨期',)
        self.period_combo.set(f'{project_name} / 跨期')
        self.update_contract_number_preview()

    def load_existing_contract(self):
        rows = db.execute_query('SELECT * FROM contract_master WHERE contract_id = ?', (self.contract_id,))
        if not rows:
            messagebox.showerror('错误', '未找到要修改的合同记录', parent=self.window)
            self.window.destroy()
            return
        row = rows[0]
        self.original_contract_no = row['contract_no']
        field_values = {
            '合同编号': row['contract_no'],
            '合同名称': row['contract_name'],
            '甲方单位': row['contract_party_a'],
            '乙方单位': row['contract_party_b'],
            '签约日期': row['sign_date'],
            '履约开始': row['start_date'],
            '履约结束': row['end_date'],
            '签约金额': row['contract_amount_origin'],
            '付款方式': row['payment_method_desc'],
        }
        for label, value in field_values.items():
            self.set_field_value(label, '' if value is None else str(value))
        self.cross_var.set('是' if row['is_cross_period'] else '否')
        self.performance_combo.set(PERFORMANCE_STATUS_LABELS.get(row['performance_status'], '履行中'))
        self.settlement_required_combo.set({1: '是', 0: '否'}.get(row['settlement_required'], ''))
        self.settlement_combo.set(SETTLEMENT_STATUS_LABELS.get(row['settlement_status'], '未结算'))
        self.cost_category_combo.set(row['cost_category'] or '建安成本')
        self.non_cost_amount_var.set(str(row['contract_amount_non_cost'] or 0))
        self.update_cost_included_amount()
        if row['is_cross_period']:
            period = db.get_project_period(row['project_period_id'])
            if period:
                self.cross_project_combo.set(period['project_name'])
            self.on_cross_changed()
        else:
            self.load_periods(row['project_period_id'])
        self.existing_file_id = row['file_id']
        self.set_review_attachment(resolve_contract_review_attachment(
            existing_file_id=self.existing_file_id,
            contract_id=self.contract_id,
        ))
        self.attachment_status_var.set('附件保存状态：保留已有附件')
        self.review_status = row['ocr_review_status']
        self.review_risks = [item.strip() for item in (row['recognition_risk_summary'] or '').split('；') if item.strip()]
        if self.review_status == 0:
            self.show_review_save_actions()
            self.apply_review_risk_highlights()
        if self.system_number_mode:
            self.fields['合同编号'].configure(state='readonly')
            self.update_contract_number_preview()

    def show_review_save_actions(self):
        self.save_button.pack_forget()
        self.reviewed_save_button.pack(side=tk.RIGHT, padx=4)
        self.pending_save_button.pack(side=tk.RIGHT, padx=4)

    def apply_review_risk_highlights(self):
        matched, general = map_recognition_risks_to_fields(self.review_risks)
        for child in self.review_hint_frame.winfo_children():
            child.destroy()
        if matched:
            review_widgets = [self.fields[label] for label, _risk in matched]
            mark_review_fields(review_widgets)
        if not matched and not general:
            self.review_hint_frame.pack_forget()
            return
        hint_lines = [f'需核验 {label}：{risk}' for label, risk in matched]
        hint_lines.extend(f'需人工核验：{risk}' for risk in general)
        ttk.Label(
            self.review_hint_frame, text='；'.join(hint_lines),
            foreground='#C62828', wraplength=1000, justify=tk.LEFT,
        ).pack(anchor=tk.W)
        self.review_hint_frame.pack(fill=tk.X, pady=(4, 0))

    def browse_file(self):
        path = filedialog.askopenfilename(
            parent=self.window,
            filetypes=[
                ('合同文件', '*.docx *.pdf'),
                ('Word 文档', '*.docx'),
                ('PDF 文件', '*.pdf'),
                ('所有文件', '*.*'),
            ],
        )
        if path:
            self.file_path = path
            self.save_attachment_choice = None
            self.set_review_attachment(resolve_contract_review_attachment(file_path=path))
            self.attachment_status_var.set('附件保存状态：未决定')

    def set_review_attachment(self, attachment):
        self.review_attachment = attachment
        if not attachment:
            self.file_label.config(text='未选择合同文件', foreground='#6B7280', cursor='')
            return
        file_name = attachment['file_name'] or os.path.basename(attachment['file_path'] or '')
        self.file_label.config(
            text=f'附件：{file_name}（单击预览）', foreground='#0066CC', cursor='hand2',
        )

    def preview_review_attachment(self, _event=None):
        attachment = resolve_contract_review_attachment(
            file_path=self.file_path,
            existing_file_id=self.existing_file_id,
            contract_id=self.contract_id,
        )
        if not attachment:
            messagebox.showwarning('提示', '当前没有可预览的合同附件', parent=self.window)
            return 'break'
        self.set_review_attachment(attachment)
        try:
            open_contract_review_attachment(self.window, attachment['file_path'])
        except FileNotFoundError:
            messagebox.showerror('错误', f'附件文件不存在：\n{attachment["file_path"]}', parent=self.window)
        except Exception as exc:
            messagebox.showerror('错误', f'预览附件失败：{exc}', parent=self.window)
        return 'break'

    def get_review_attachment_path(self):
        attachment = resolve_contract_review_attachment(
            file_path=self.file_path,
            existing_file_id=self.existing_file_id,
            contract_id=self.contract_id,
        )
        return attachment['file_path'] if attachment else ''

    def open_ai_review_settings(self):
        AiReviewSettingsDialog(self.window)

    def apply_recognized_fields(self, recognized):
        applied_labels = []
        for field, label in RECOGNIZED_FIELD_TO_LABEL.items():
            if label == '合同编号' and self.system_number_mode:
                continue
            value = recognized.get(field)
            widget = self.fields.get(label)
            if value is None or widget is None:
                continue
            self.set_field_value(label, str(value))
            applied_labels.append(label)
        return applied_labels

    def get_field_value(self, label):
        widget = self.fields[label]
        if label in self.field_vars:
            return self.field_vars[label].get().strip()
        if isinstance(widget, tk.Text):
            return widget.get('1.0', 'end-1c').strip()
        return widget.get().strip()

    def set_field_value(self, label, value):
        widget = self.fields[label]
        if label in self.field_vars:
            self.field_vars[label].set(value)
            return
        if isinstance(widget, tk.Text):
            widget.delete('1.0', tk.END)
            widget.insert('1.0', value)
            return
        widget.delete(0, tk.END)
        widget.insert(0, value)

    def update_cost_included_amount(self, _event=None):
        try:
            signing_amount = parse_contract_amount_origin(self.fields['签约金额'].get())
            non_cost_amount = parse_contract_amount_origin(self.non_cost_amount_var.get())
            included_amount = signing_amount - non_cost_amount
            self.cost_included_amount_var.set(f'{included_amount:.2f}' if included_amount >= 0 else '')
        except ValueError:
            self.cost_included_amount_var.set('')

    def prompt_attachment_choice(self):
        if not self.file_path:
            self.save_attachment_choice = False
            self.attachment_status_var.set('附件保存状态：未选择文件')
            return False
        answer = messagebox.askyesno(
            '附件保存确认',
            '当前识别所选文件是否在保存合同时一并保存为该合同附件？',
            parent=self.window,
        )
        self.save_attachment_choice = answer
        self.attachment_status_var.set(
            '附件保存状态：保存为合同附件' if answer else '附件保存状态：不保存为合同附件'
        )
        return answer

    def ensure_attachment_choice(self):
        if not self.file_path:
            return False
        if self.save_attachment_choice is None:
            return self.prompt_attachment_choice()
        return self.save_attachment_choice

    def on_recognize_file(self):
        if not self.file_path:
            messagebox.showwarning('提示', '请先选择合同文件', parent=self.window)
            return
        self.recognize_button.configure(state=tk.DISABLED)
        progress_dialog = RecognitionProgressDialog(self.window)
        result_queue = queue.Queue()

        def report_status(status):
            result_queue.put(('status', status))

        def recognize_worker():
            try:
                recognized = recognize_contract_file(
                    self.file_path,
                    progress_callback=report_status,
                    include_source_text=True,
                    recognize_contract_number=not self.system_number_mode,
                )
                result_queue.put(('success', recognized))
            except Exception as exc:
                result_queue.put(('error', str(exc)))

        self.recognition_thread = threading.Thread(target=recognize_worker, daemon=True)
        self.recognition_thread.start()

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
        recognized.pop('_source_text', None)
        self.apply_recognized_fields(recognized)
        self.review_risks = list(recognized.get('_recognition_risks') or [])
        self.apply_review_risk_highlights()
        field_mapping = RECOGNIZED_FIELD_TO_LABEL
        if self.system_number_mode:
            field_mapping = {key: value for key, value in field_mapping.items() if key != 'contract_no'}
        TextReportDialog(self.window, '识别结果', recognized, field_to_label=field_mapping)

    def refresh_number_settings(self):
        """Use the active numbering policy when the dialog is saved."""
        self.number_settings = load_app_settings()
        self.system_number_mode = self.number_settings.get('contract_number_mode') == 'system'

    def on_save(self, review_status=None):
        # Numbering settings may change while an edit dialog is open.  Use the
        # current persisted mode so legacy/manual contracts are not skipped.
        self.refresh_number_settings()
        contract_no = self.fields['合同编号'].get().strip()
        original_contract_no = getattr(self, 'original_contract_no', contract_no)
        contract_name = self.fields['合同名称'].get().strip()
        sign_date = self.get_field_value('签约日期')
        period_id = parse_project_period_id(self.period_combo.get())
        missing_widgets = []
        if not contract_no and not self.system_number_mode:
            missing_widgets.append(self.fields['合同编号'])
        if not contract_name:
            missing_widgets.append(self.fields['合同名称'])
        if missing_widgets:
            flash_required_fields(missing_widgets)
            return
        if self.cross_var.get() == '是':
            project_name = self.cross_project_combo.get().strip()
            if not project_name:
                flash_required_fields([self.cross_project_combo])
                return
            period_id = db.ensure_virtual_cross_period(project_name)
        if not period_id:
            flash_required_fields([self.period_combo])
            return
        if self.settlement_required_combo.get() not in ('是', '否'):
            flash_required_fields([self.settlement_required_combo])
            return
        try:
            if not sign_date:
                flash_required_fields([self.fields['签约日期']])
                return
            if not self.fields['签约金额'].get().strip():
                flash_required_fields([self.fields['签约金额']])
                return
            sign_date = validate_required_sign_date(sign_date)
            origin_amount = validate_required_contract_amount_origin(self.fields['签约金额'].get())
            non_cost_amount = parse_contract_amount_origin(self.non_cost_amount_var.get())
            if non_cost_amount > origin_amount:
                flash_required_fields([self.non_cost_amount_entry])
                raise ValueError('不纳入成本金额不得大于签约金额')
            if not self.contract_id:
                similarity_values = {
                    'contract_no': '' if self.system_number_mode else contract_no,
                    'project_period_id': period_id,
                    'contract_name': contract_name,
                    'contract_party_a': self.get_field_value('甲方单位'),
                    'contract_party_b': self.get_field_value('乙方单位'),
                    'sign_date': sign_date,
                    'contract_amount_origin': origin_amount,
                }
                signature = contract_similarity_signature(similarity_values)
                matches = find_similar_contracts(db, similarity_values)
                if matches and signature not in self.similarity_confirmed_signatures:
                    details = '\n'.join(
                        f"{item['contract_no']} | {item['contract_name']} | {similarity_reason(item)}"
                        for item in matches[:5]
                    )
                    is_duplicate = messagebox.askyesno(
                        '发现疑似重复合同',
                        f'系统中存在高相似度合同：\n{details}\n\n是否与已有合同重复？\n选择“是”返回当前页面修改或取消；选择“否”按新合同录入。',
                        parent=self.window,
                    )
                    if is_duplicate:
                        return
                    self.similarity_confirmed_signatures.add(signature)
            settlement_status = (
                SETTLEMENT_STATUS['无需结算']
                if self.settlement_required_combo.get() == '否'
                else SETTLEMENT_STATUS[self.settlement_combo.get()]
            )
            params = (
                contract_no,
                contract_name,
                self.get_field_value('甲方单位'),
                self.get_field_value('乙方单位'),
                sign_date,
                self.get_field_value('履约开始'),
                self.get_field_value('履约结束'),
                origin_amount,
                non_cost_amount,
                1 if self.cross_var.get() == '是' else 0,
                PERFORMANCE_STATUS[self.performance_combo.get()],
                1 if self.settlement_required_combo.get() == '是' else 0,
                settlement_status,
                self.get_field_value('付款方式'),
                period_id,
            )
            params = params[:9] + (self.cost_category_combo.get() or '建安成本',) + params[9:]
            if self.contract_id:
                registration = number_registration(db.connect(), 'contract', self.contract_id)
                if self.system_number_mode and not registration:
                    period = db.get_project_period(period_id)
                    prefix = build_prefix(
                        self.number_settings, period.get('project_code'), period.get('period_code'),
                        self.cost_category_combo.get() or '建安成本',
                    )
                    preview_number = preview_contract_number(
                        db.connect(), period, self.cost_category_combo.get() or '建安成本', self.number_settings,
                    )
                    if not messagebox.askyesno(
                        '确认调整合同编号',
                        f'当前合同使用历史手工编号，当前已启用系统自动编号。\n'
                        f'保存后将按所选项目分期和成本科目重新生成编号：\n\n'
                        f'{original_contract_no}\n→ {preview_number}\n\n'
                        f'确认后将登记该合同的系统编号序号，相关补充合同编号会同步更新。是否继续？',
                        parent=self.window,
                    ):
                        return
                    conn = db.connect()
                    try:
                        conn.execute('BEGIN')
                        if not self.number_settings.get('contract_number_use_sequence', True):
                            conflict = conn.execute(
                                'SELECT 1 FROM contract_master WHERE contract_no=? AND contract_id!=?',
                                (prefix, self.contract_id),
                            ).fetchone()
                            if conflict:
                                raise ValueError(f'系统规则编号与现有合同冲突：{prefix}')
                        for _attempt in range(1000):
                            registry_id, sequence_no = allocate_number(
                                conn, 'contract', prefix,
                                self.number_settings.get('contract_number_preserve_deleted', True),
                            )
                            generated_number = compose_number(
                                prefix, sequence_no, self.number_settings.get('contract_number_use_sequence', True),
                            )
                            conflict = conn.execute(
                                'SELECT 1 FROM contract_master WHERE contract_no=? AND contract_id!=?',
                                (generated_number, self.contract_id),
                            ).fetchone()
                            if not conflict:
                                break
                            # Reserve a legacy/manual collision so the next generated number can continue safely.
                            conn.execute(
                                "UPDATE number_registry SET status='active', record_id=NULL, updated_at=CURRENT_TIMESTAMP WHERE registry_id=?",
                                (registry_id,),
                            )
                        else:
                            raise ValueError('无法为当前合同分配不冲突的系统编号')
                        conn.execute(
                            "UPDATE contract_supplement SET supplement_no=? || SUBSTR(supplement_no, LENGTH(?) + 1), updated_at=CURRENT_TIMESTAMP WHERE contract_id=? AND supplement_no LIKE ?",
                            (generated_number, original_contract_no, self.contract_id, original_contract_no + '-B%'),
                        )
                        conn.execute('UPDATE contract_master SET contract_no=? WHERE contract_id=?', (generated_number, self.contract_id))
                        bind_number(conn, registry_id, self.contract_id)
                        conn.commit()
                        contract_no = generated_number
                        original_contract_no = generated_number
                        self.original_contract_no = generated_number
                        params = (contract_no,) + params[1:]
                    except Exception:
                        conn.rollback()
                        raise
                    registration = number_registration(db.connect(), 'contract', self.contract_id)
                if registration:
                    period = db.get_project_period(period_id)
                    new_prefix = build_prefix(
                        self.number_settings, period.get('project_code'), period.get('period_code'),
                        self.cost_category_combo.get() or '建安成本',
                    )
                    new_number = compose_number(
                        new_prefix, registration['sequence_no'],
                        self.number_settings.get('contract_number_use_sequence', True),
                    )
                    if new_number != original_contract_no:
                        if not messagebox.askyesno(
                            '确认重编合同编号', f'项目分期或成本科目变化将更新合同编号：\n{original_contract_no}\n→ {new_number}\n\n相关补充合同编号也会同步更新。是否继续？',
                            parent=self.window,
                        ):
                            return
                        conn = db.connect()
                        try:
                            conn.execute('BEGIN')
                            conflict = conn.execute('SELECT 1 FROM contract_master WHERE contract_no=? AND contract_id!=?', (new_number, self.contract_id)).fetchone()
                            if conflict:
                                raise ValueError(f'目标合同编号已存在：{new_number}')
                            conn.execute("UPDATE number_registry SET prefix=?, updated_at=CURRENT_TIMESTAMP WHERE registry_id=?", (new_prefix, registration['registry_id']))
                            conn.execute("UPDATE contract_supplement SET supplement_no=? || SUBSTR(supplement_no, LENGTH(?) + 1), updated_at=CURRENT_TIMESTAMP WHERE contract_id=? AND supplement_no LIKE ?", (new_number, original_contract_no, self.contract_id, original_contract_no + '-B%'))
                            conn.execute('UPDATE contract_master SET contract_no=? WHERE contract_id=?', (new_number, self.contract_id))
                            conn.commit()
                            contract_no = new_number
                            self.original_contract_no = new_number
                            params = (contract_no,) + params[1:]
                        except Exception:
                            conn.rollback()
                            raise
                db.execute_write(
                    '''UPDATE contract_master
                       SET contract_no=?, contract_name=?, contract_party_a=?, contract_party_b=?,
                           sign_date=?, start_date=?, end_date=?, contract_amount_origin=?, contract_amount_non_cost=?, cost_category=?,
                           is_cross_period=?, performance_status=?, settlement_required=?, settlement_status=?,
                           payment_method_desc=?, project_period_id=?,
                           ocr_review_status=COALESCE(?, ocr_review_status), updated_at=CURRENT_TIMESTAMP
                       WHERE contract_id=?''',
                    params + (review_status, self.contract_id),
                )
                contract_id = self.contract_id
            else:
                if self.system_number_mode:
                    period = db.get_project_period(period_id)
                    prefix = build_prefix(
                        self.number_settings, period.get('project_code'), period.get('period_code'),
                        self.cost_category_combo.get() or '建安成本',
                    )
                    conn = db.connect()
                    try:
                        conn.execute('BEGIN')
                        registry_id, sequence_no = allocate_number(
                            conn, 'contract', prefix,
                            self.number_settings.get('contract_number_preserve_deleted', True),
                        )
                        contract_no = compose_number(prefix, sequence_no, self.number_settings.get('contract_number_use_sequence', True))
                        params = (contract_no,) + params[1:]
                        cursor = conn.execute(
                            '''INSERT INTO contract_master
                               (contract_no, contract_name, contract_party_a, contract_party_b, sign_date,
                                start_date, end_date, contract_amount_origin, contract_amount_non_cost, cost_category, is_cross_period,
                                performance_status, settlement_required, settlement_status, payment_method_desc, project_period_id)
                               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', params,
                        )
                        contract_id = cursor.lastrowid
                        bind_number(conn, registry_id, contract_id)
                        conn.commit()
                    except Exception:
                        conn.rollback()
                        raise
                else:
                    contract_id = db.execute_write(
                        '''INSERT INTO contract_master
                       (contract_no, contract_name, contract_party_a, contract_party_b, sign_date,
                        start_date, end_date, contract_amount_origin, contract_amount_non_cost, cost_category, is_cross_period,
                        performance_status, settlement_required, settlement_status, payment_method_desc, project_period_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                        params,
                    )

            if self.file_path and self.ensure_attachment_choice():
                attachment = create_attachment_record(
                    self.file_path,
                    related_table='contract_master',
                    related_id=contract_id,
                    description='合同主档附件',
                )
                db.execute_write(
                    'UPDATE contract_master SET file_id = ?, updated_at = CURRENT_TIMESTAMP WHERE contract_id = ?',
                    (str(attachment['attachment_id']), contract_id),
                )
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
        self.window = create_centered_toplevel(parent)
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
        self.import_button = ttk.Button(frame, text='选择文件并导入', command=self.on_import)
        self.import_button.grid(row=1, column=1, sticky=tk.E, pady=(12, 0))
        ttk.Button(frame, text='AI复核设置', command=self.open_ai_review_settings).grid(
            row=2, column=0, sticky=tk.W, pady=(8, 0)
        )

    def open_ai_review_settings(self):
        AiReviewSettingsDialog(self.window)

    def on_import(self):
        period_id = parse_project_period_id(self.period_combo.get())
        if not period_id:
            messagebox.showwarning('提示', '请选择项目分期', parent=self.window)
            return
        file_paths = filedialog.askopenfilenames(
            parent=self.window,
            title='选择多个合同文件',
            filetypes=[('合同文件', '*.docx *.pdf'), ('Word 文档', '*.docx'), ('PDF 文件', '*.pdf')],
        )
        if not file_paths:
            return
        self.import_button.configure(state=tk.DISABLED)
        progress_dialog = RecognitionProgressDialog(self.window)
        progress_dialog.set_status(f'准备识别 1/{len(file_paths)} 份文件')
        result_queue = queue.Queue()

        def recognize_worker():
            try:
                results = batch_recognize_contract_files(
                    file_paths,
                    progress_callback=lambda index, total, path, stage: result_queue.put(
                        ('status', (index, total, path, stage))
                    ),
                    recognize_contract_number=load_app_settings().get('contract_number_mode') != 'system',
                )
                successful = [item for item in results if not item.get('error')]
                for index, item in enumerate(successful, start=1):
                    result_queue.put(('status', (
                        index, len(successful), item['file_path'], '正在准备 AI 修复明显字段异常',
                    )))
                    item['recognized'] = repair_batch_recognition_fields(
                        item['recognized'], item['file_path'],
                        progress_callback=lambda stage, current=index, path=item['file_path']:
                        result_queue.put(('status', (current, len(successful), path, stage))),
                    )
                result_queue.put(('success', results))
            except Exception as exc:
                result_queue.put(('error', str(exc)))

        threading.Thread(target=recognize_worker, daemon=True).start()

        def poll_result():
            try:
                while True:
                    event, payload = result_queue.get_nowait()
                    if event == 'status':
                        index, total, path, stage = payload
                        progress_dialog.set_status(
                            f'第 {index}/{total} 份：{os.path.basename(path)}\n{stage}'
                        )
                        continue
                    progress_dialog.close()
                    self.import_button.configure(state=tk.NORMAL)
                    if event == 'error':
                        messagebox.showerror('批量识别失败', payload, parent=self.window)
                        return
                    self.show_recognition_preview(payload, period_id)
                    return
            except queue.Empty:
                self.window.after(100, poll_result)

        self.window.after(100, poll_result)

    def show_recognition_preview(self, recognition_results, period_id):
        BatchRecognitionPreviewDialog(
            self.window,
            recognition_results,
            on_confirm=lambda selected, include_attachments: self.complete_import(
                selected, period_id, include_attachments,
            ),
            on_close=lambda: self.window.grab_set(),
        )

    def complete_import(self, selected_results, period_id, include_attachments):
        if not selected_results:
            messagebox.showwarning('提示', '请至少勾选一份识别成功的合同后再导入', parent=self.window)
            return
        imported, failed = self.on_imported(selected_results, period_id, include_attachments)
        self.show_import_result(imported, failed)

    def show_import_result(self, imported, failed):
        message = f'成功导入 {imported} 个合同。'
        if failed:
            message += '\n\n失败/未导入：\n' + '\n'.join(failed[:10])
            messagebox.showwarning('批量识别导入完成', message, parent=self.window)
        else:
            messagebox.showinfo('批量识别导入完成', message, parent=self.window)
        self.window.destroy()


def batch_recognition_preview_row(result):
    """Keep preview values compact while preserving the source result for import."""
    recognized = result.get('recognized') or {}
    error = str(result.get('error') or '').strip()
    risks = '；'.join(recognized.get('_recognition_risks') or [])
    status = f'识别失败：{error}' if error else ('需人工复核' if risks else '已识别')
    return {
        'file_name': os.path.basename(str(result.get('file_path') or '')),
        'contract_no': str(recognized.get('contract_no') or '未识别'),
        'contract_name': str(recognized.get('contract_name') or '未识别'),
        'party_a': str(recognized.get('contract_party_a') or '未识别'),
        'party_b': str(recognized.get('contract_party_b') or '未识别'),
        'sign_date': str(recognized.get('sign_date') or '未识别'),
        'amount': format_amount(recognized.get('contract_amount_origin')) if recognized.get('contract_amount_origin') else '未识别',
        'start_date': str(recognized.get('start_date') or '未识别'),
        'end_date': str(recognized.get('end_date') or '未识别'),
        'payment_method': str(recognized.get('payment_method_desc') or '未识别'),
        'status': status + (f"；{recognized.get('_batch_ai_repair_status')}" if recognized.get('_batch_ai_repair_status') else ''),
        'selectable': not error,
    }


def selected_batch_recognition_results(results, selected_indexes):
    return [
        result for index, result in enumerate(results)
        if index in selected_indexes and not result.get('error')
    ]


class BatchRecognitionPreviewDialog:
    """Let users exclude uncertain batch-recognition results before database import."""
    def __init__(self, parent, recognition_results, on_confirm, on_close=None):
        self.results = list(recognition_results)
        self.on_confirm = on_confirm
        self.on_close = on_close
        self.attachment_preview = None
        self.selected_indexes = {
            index for index, result in enumerate(self.results) if not result.get('error')
        }
        self.window = create_centered_toplevel(parent)
        self.window.title('批量识别结果确认')
        self.window.transient(parent.winfo_toplevel())
        self.window.geometry('1280x720')
        self.window.minsize(980, 560)
        self.window.protocol('WM_DELETE_WINDOW', self.close)
        self.window.grab_set()
        try:
            self.window.state('zoomed')
        except tk.TclError:
            pass

        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        frame = ttk.Frame(self.window, padding=12)
        frame.grid(row=0, column=0, sticky=tk.NSEW)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(2, weight=1)
        self.summary_var = tk.StringVar()
        ttk.Label(
            frame, text='请核对识别结果。默认导入全部识别成功的合同；取消勾选的条目不会导入。',
            foreground='#6C6C70',
        ).grid(row=0, column=0, sticky=tk.W, pady=(0, 8))
        ttk.Label(
            frame, text='可双击任意字段进行手动修正。', foreground='#007AFF',
        ).grid(row=0, column=0, sticky=tk.E, pady=(0, 8))

        table_frame = ttk.Frame(frame)
        table_frame.grid(row=2, column=0, sticky=tk.NSEW)
        table_frame.columnconfigure(0, weight=1)
        table_frame.rowconfigure(0, weight=1)
        columns = (
            'selected', 'file_name', 'contract_no', 'contract_name', 'party_a', 'party_b',
            'sign_date', 'start_date', 'end_date', 'amount', 'payment_method', 'status',
        )
        self.tree = ttk.Treeview(table_frame, columns=columns, show='headings', selectmode='browse')
        headers = {
            'selected': '导入', 'file_name': '文件名', 'contract_no': '合同编号', 'contract_name': '合同名称',
            'party_a': '甲方单位', 'party_b': '乙方单位', 'sign_date': '签约日期', 'start_date': '履约开始',
            'end_date': '履约结束', 'amount': '原始金额', 'payment_method': '付款方式', 'status': '识别状态',
        }
        widths = {
            'selected': 58, 'file_name': 190, 'contract_no': 150, 'contract_name': 280,
            'party_a': 180, 'party_b': 180, 'sign_date': 102, 'start_date': 102, 'end_date': 102,
            'amount': 120, 'payment_method': 300, 'status': 300,
        }
        for column in columns:
            self.tree.heading(column, text=headers[column])
            self.tree.column(column, width=widths[column], stretch=False, anchor=tk.CENTER if column in {'selected', 'sign_date', 'amount'} else tk.W)
        self.tree.grid(row=0, column=0, sticky=tk.NSEW)
        vertical = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        vertical.grid(row=0, column=1, sticky=tk.NS)
        horizontal = ttk.Scrollbar(table_frame, orient=tk.HORIZONTAL, command=self.tree.xview)
        horizontal.grid(row=1, column=0, sticky=tk.EW)
        self.tree.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)
        self.tree.bind('<Button-1>', self.on_checkbox_click, add='+')
        self.tree.bind('<Double-1>', self.begin_cell_edit, add='+')
        install_treeview_cell_tooltips(self.tree)

        for index, result in enumerate(self.results):
            row = batch_recognition_preview_row(result)
            self.tree.insert(
                '', tk.END, iid=str(index),
                values=(
                    '☑' if row['selectable'] else '—', row['file_name'], row['contract_no'], row['contract_name'],
                    row['party_a'], row['party_b'], row['sign_date'], row['start_date'], row['end_date'],
                    row['amount'], row['payment_method'], row['status'],
                ),
                tags=('failed',) if not row['selectable'] else ('risk',) if row['status'] == '需人工复核' else (),
            )
        self.tree.tag_configure('failed', foreground='#C62828')
        self.tree.tag_configure('risk', foreground='#C62828')

        actions = ttk.Frame(frame)
        actions.grid(row=1, column=0, sticky=tk.EW, pady=(0, 10))
        self.include_attachments_var = tk.BooleanVar(value=True)
        TickCheckbutton(
            actions, text='合同附件一并导入', variable=self.include_attachments_var,
        ).pack(side=tk.LEFT, padx=(0, 14))
        ttk.Label(actions, textvariable=self.summary_var).pack(side=tk.LEFT)
        ttk.Button(actions, text='点击预览附件', command=self.open_selected_attachment_preview).pack(
            side=tk.RIGHT, padx=(6, 0),
        )
        self.maximize_button = ttk.Button(actions, text='最大化/还原', command=self.toggle_maximize)
        self.maximize_button.pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(actions, text='全选', command=lambda: self.set_all(True)).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(actions, text='取消全选', command=lambda: self.set_all(False)).pack(side=tk.RIGHT)
        ttk.Button(actions, text='取消', command=self.close).pack(side=tk.RIGHT, padx=(18, 0))
        self.import_button = ttk.Button(actions, text='导入已勾选项', command=self.confirm)
        self.import_button.pack(side=tk.RIGHT, padx=(0, 6))
        self.update_summary()

    def toggle_maximize(self):
        try:
            if self.window.state() == 'zoomed':
                self.window.state('normal')
                self.maximize_button.configure(text='最大化窗口')
            else:
                self.window.state('zoomed')
                self.maximize_button.configure(text='还原窗口')
        except tk.TclError:
            return

    def open_selected_attachment_preview(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning('提示', '请先选择一条合同后再预览附件', parent=self.window)
            return
        item_id = selected[0]
        file_path = str(self.results[int(item_id)].get('file_path') or '')
        if not file_path or not os.path.isfile(file_path):
            messagebox.showerror('附件预览失败', f'附件文件不存在：\n{file_path}', parent=self.window)
            return
        try:
            self.attachment_preview = open_attachment_preview_dialog(self.window, file_path)
        except Exception as exc:
            messagebox.showerror('附件预览失败', str(exc), parent=self.window)

    def begin_cell_edit(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell':
            return
        item_id = self.tree.identify_row(event.y)
        column_token = self.tree.identify_column(event.x)
        if not item_id or not column_token:
            return
        column_index = int(column_token[1:]) - 1
        column = self.tree['columns'][column_index]
        field_by_column = {
            'contract_no': 'contract_no', 'contract_name': 'contract_name',
            'party_a': 'contract_party_a', 'party_b': 'contract_party_b',
            'sign_date': 'sign_date', 'start_date': 'start_date', 'end_date': 'end_date',
            'amount': 'contract_amount_origin', 'payment_method': 'payment_method_desc',
        }
        field = field_by_column.get(column)
        index = int(item_id)
        if not field or self.results[index].get('error'):
            return
        bounds = self.tree.bbox(item_id, column)
        if not bounds:
            return
        value = str(self.results[index].get('recognized', {}).get(field) or '')
        editor = tk.Entry(
            self.tree,
            background='#FFFFFF', foreground='#1C1C1E', insertbackground='#1C1C1E',
            selectbackground='#007AFF', selectforeground='#FFFFFF', relief=tk.SOLID, borderwidth=1,
        )
        editor.insert(0, value)
        editor.select_range(0, tk.END)
        editor.place(x=bounds[0], y=bounds[1], width=bounds[2] + 1, height=bounds[3] + 1)
        editor.lift()
        editor.focus_set()

        def save_edit(_event=None):
            if not editor.winfo_exists():
                return 'break'
            new_value = editor.get().strip()
            editor.destroy()
            self.results[index].setdefault('recognized', {})[field] = new_value
            self.tree.set(item_id, column, format_amount(new_value) if field == 'contract_amount_origin' and new_value else (new_value or '未识别'))
            return 'break'

        def cancel_edit(_event=None):
            if editor.winfo_exists():
                editor.destroy()
            return 'break'

        editor.bind('<Return>', save_edit)
        editor.bind('<FocusOut>', save_edit)
        editor.bind('<Escape>', cancel_edit)

    def on_checkbox_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell' or self.tree.identify_column(event.x) != '#1':
            return
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        index = int(item_id)
        if self.results[index].get('error'):
            return 'break'
        if index in self.selected_indexes:
            self.selected_indexes.remove(index)
        else:
            self.selected_indexes.add(index)
        self.tree.set(item_id, 'selected', '☑' if index in self.selected_indexes else '☐')
        self.update_summary()
        return 'break'

    def set_all(self, selected):
        self.selected_indexes = {
            index for index, result in enumerate(self.results) if selected and not result.get('error')
        }
        for index, result in enumerate(self.results):
            if not result.get('error'):
                self.tree.set(str(index), 'selected', '☑' if selected else '☐')
        self.update_summary()

    def update_summary(self):
        successful = sum(not result.get('error') for result in self.results)
        failed = len(self.results) - successful
        self.summary_var.set(f'已勾选 {len(self.selected_indexes)}/{successful} 份可导入合同' + (f'；识别失败 {failed} 份' if failed else ''))

    def confirm(self):
        selected = selected_batch_recognition_results(self.results, self.selected_indexes)
        if not selected:
            messagebox.showwarning('提示', '请至少勾选一份识别成功的合同后再导入', parent=self.window)
            return
        self.close()
        self.on_confirm(selected, self.include_attachments_var.get())

    def close(self):
        if self.attachment_preview and self.attachment_preview.window.winfo_exists():
            self.attachment_preview.close()
        if self.window.winfo_exists():
            self.window.destroy()
        if self.on_close:
            self.on_close()


class ContractMasterView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.current_attachments = []
        self.recognition_risks_by_contract_id = {}
        self.checked_contract_ids = set()
        self.checked_attachment_ids = set()
        self.detail_vars = {}
        self.sort_column = 'contract_id'
        self.sort_descending = True
        configure_contract_field_styles()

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
        ttk.Button(actions, text='台账导入', command=self.open_ledger_import).pack(side=tk.LEFT, padx=4)
        self.ledger_tools = LedgerToolController(
            self, actions, '合同台账', 'contract_id', self.checked_contract_ids, '签约日期', 'sign_date',
            (
                ExportColumn('contract_no', '合同编号'), ExportColumn('contract_name', '合同名称'),
                ExportColumn('contract_party_b', '乙方单位'), ExportColumn('project_name', '项目名称'),
                ExportColumn('period_name', '分期名称'), ExportColumn('sign_date', '签约日期', 'date'),
                ExportColumn('contract_amount_origin', '签约金额', 'number'),
                ExportColumn('contract_amount_cost_included', '纳入成本金额', 'number'),
                ExportColumn('contract_amount_dynamic', '动态金额', 'number'),
                ExportColumn('performance_status', '履约状态'), ExportColumn('created_at', '创建时间'),
                ExportColumn('updated_at', '更新时间'),
            ),
            lambda row: f'{row.get("contract_name")}_{row.get("contract_no")}', 'contract_master', db,
            extra_filters=(
                ('乙方单位', 'contract_party_b', lambda rows: (
                    str(row.get('contract_party_b') or '').strip() for row in rows
                    if str(row.get('contract_party_b') or '').strip()
                )),
                ('成本科目归属', 'cost_category', COST_CATEGORIES),
                ('履约状态', 'performance_status', tuple(PERFORMANCE_STATUS)),
            ),
        )

        list_frame = ttk.LabelFrame(main, text='合同清单', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)
        self.contract_columns = (
            'contract_id', 'contract_no', 'contract_name', 'contract_party_b', 'project_period',
            'cost_category', 'sign_date', 'contract_amount_origin', 'contract_amount_cost_included', 'contract_amount_dynamic',
            'performance_status', 'created_at', 'updated_at', 'review_marker',
        )
        self.columns = ('selected',) + self.contract_columns
        self.headers = (
            '选择', 'ID', '合同编号', '合同名称', '乙方单位', '项目分期', '成本科目归属', '签约日期', '签约金额(元)',
            '纳入成本金额(元)', '动态金额(元)', '履约状态', '创建时间', '更新时间', '提示',
        )
        self.tree = ttk.Treeview(list_frame, columns=self.columns, show='headings', height=12, style='Contract.Treeview')
        for col, header in zip(self.columns, self.headers):
            command = '' if col in {'selected', 'review_marker'} else lambda column=col: self.on_sort(column)
            self.tree.heading(col, text=header, command=command)
            self.tree.column(col, width=110)
        self.tree.column('selected', width=52, minwidth=52, stretch=False, anchor=tk.CENTER)
        self.tree.column('contract_name', width=190)
        self.tree.column('contract_party_b', width=190)
        self.tree.column('project_period', width=220)
        self.tree.column('sign_date', width=105)
        self.tree.column('created_at', width=150)
        self.tree.column('updated_at', width=150)
        self.tree.column('review_marker', width=44, minwidth=44, stretch=False, anchor=tk.CENTER)
        self.tree.tag_configure('pending_ocr_review', foreground='#C62828')
        self.tree['displaycolumns'] = tuple(
            column for column in self.columns if column != 'contract_id'
        )
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        def update_vertical_scrollbar(first, last):
            scrollbar.set(first, last)
            if float(first) > 0 or float(last) < 1:
                if not scrollbar.winfo_manager():
                    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
            elif scrollbar.winfo_manager():
                scrollbar.pack_forget()

        self.tree.configure(yscrollcommand=update_vertical_scrollbar)
        # Keep the horizontal bar available after users widen a column.  The
        # previous auto-hide callback did not reliably run on heading drags.
        add_horizontal_scrollbar(list_frame, self.tree)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)
        self.tree.bind('<Button-1>', self.on_contract_checkbox_click, add='+')
        self.tree.bind('<Double-1>', self.on_contract_double_click, add='+')
        TreeviewReviewTooltip(self.tree, 'review_marker', self.get_recognition_risk_tooltip)
        self.refresh()

    def build_detail_fields(self, parent):
        sections = [
            ('基础信息', [
                ('合同名称', 'contract_name'), ('项目名称', 'project_name'), ('项目分期', 'period_name'),
                ('分期编码', 'project_period_code'), ('合同编号', 'contract_no'), ('成本科目归属', 'cost_category'), ('是否跨期', 'is_cross_period_label'),
                ('甲方单位', 'contract_party_a'), ('乙方单位', 'contract_party_b'), ('签约日期', 'sign_date'),
                ('履约开始', 'start_date'), ('履约结束', 'end_date'), ('履约状态', 'performance_status_label'),
                ('是否需结算', 'settlement_required_label'), ('结算状态', 'settlement_status_label'),
            ]),
            ('金额汇总', [
                ('签约金额', 'contract_amount_origin'), ('不纳入成本金额', 'contract_amount_non_cost'),
                ('纳入成本金额', 'contract_amount_cost_included'), ('补充金额', 'supplement_amount'), ('累计变更金额', 'change_amount'),
                ('动态金额', 'contract_amount_dynamic'), ('合同结算金额', 'settlement_amount'),
                ('累计确认产值', 'output_amount_confirmed'), ('累计实付款金额', 'paid_amount'),
            ]),
            ('记录信息', [
                ('创建时间', 'created_at'), ('更新时间', 'updated_at'),
            ]),
        ]
        amount_keys = {
            'contract_amount_origin', 'contract_amount_non_cost', 'contract_amount_cost_included', 'supplement_amount', 'change_amount', 'contract_amount_dynamic',
            'settlement_amount', 'output_amount_confirmed', 'paid_amount',
        }
        row_offset = 0
        for title, fields in sections:
            ttk.Label(parent, text=title).grid(row=row_offset, column=0, sticky=tk.W, pady=(4, 1))
            content_fields = fields
            content_row = row_offset + 1
            if title == '基础信息':
                name_label, name_key = fields[0]
                ttk.Label(parent, text=f'{name_label}:').grid(
                    row=content_row, column=0, sticky=tk.E, padx=4, pady=2
                )
                name_value = tk.StringVar(value='')
                self.detail_vars[name_key] = name_value
                ttk.Entry(
                    parent,
                    textvariable=name_value,
                    state='readonly',
                    width=60,
                    style=CONTRACT_SYSTEM_ENTRY_STYLE,
                ).grid(
                    row=content_row, column=1, columnspan=9, sticky=tk.EW, padx=4, pady=2
                )
                content_fields = fields[1:]
                content_row += 1

            for index, (label, key) in enumerate(content_fields):
                row = content_row + index // 5
                col = (index % 5) * 2
                if key in AMOUNT_FIELD_TOOLTIPS:
                    label_frame = ttk.Frame(parent)
                    label_frame.grid(row=row, column=col, sticky=tk.E, padx=4, pady=2)
                    ttk.Label(label_frame, text=f'{label}:').pack(side=tk.LEFT)
                    info_marker = ttk.Label(label_frame, text='i', foreground='#007AFF', cursor='question_arrow')
                    info_marker.pack(side=tk.LEFT, padx=(3, 0))
                    HoverTooltip(info_marker, AMOUNT_FIELD_TOOLTIPS[key])
                else:
                    ttk.Label(parent, text=f'{label}:').grid(row=row, column=col, sticky=tk.E, padx=4, pady=2)
                value = tk.StringVar(value='')
                self.detail_vars[key] = value
                ttk.Entry(
                    parent,
                    textvariable=value,
                    state='readonly',
                    width=16,
                    style=CONTRACT_SYSTEM_ENTRY_STYLE,
                ).grid(
                    row=row, column=col + 1, sticky=tk.EW, padx=4, pady=2
                )
            row_offset = content_row + (len(content_fields) + 4) // 5
            if title == '基础信息':
                ttk.Label(parent, text='付款方式:').grid(row=row_offset, column=0, sticky=tk.NE, padx=4, pady=3)
                payment_frame = ttk.Frame(parent)
                payment_frame.grid(row=row_offset, column=1, columnspan=9, sticky=tk.EW, padx=4, pady=3)
                self.payment_method_text = tk.Text(
                    payment_frame,
                    height=3,
                    wrap=tk.WORD,
                    relief=tk.SOLID,
                    borderwidth=1,
                    background='#F2F2F7',
                    highlightthickness=1,
                    highlightbackground='#D1D1D6',
                    highlightcolor='#D1D1D6',
                    foreground='#1C1C1E',
                )
                self.payment_method_text.pack(side=tk.LEFT, fill=tk.X, expand=True)
                payment_scrollbar = ttk.Scrollbar(payment_frame, orient=tk.VERTICAL, command=self.payment_method_text.yview)
                payment_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
                self.payment_method_text.configure(yscrollcommand=payment_scrollbar.set)
                make_text_readonly_selectable(self.payment_method_text)
                row_offset += 1

        attachment_row = row_offset
        ttk.Label(parent, text='合同附件:').grid(row=attachment_row, column=0, sticky=tk.NW, padx=4, pady=4)
        attachment_frame = ttk.Frame(parent)
        attachment_frame.grid(row=attachment_row, column=1, columnspan=9, sticky=tk.EW, padx=4, pady=4)
        self.attachment_tree = ttk.Treeview(
            attachment_frame,
            columns=('selected', 'file_name', 'file_type', 'file_size', 'uploaded_at'),
            show='tree headings',
            height=4,
        )
        attachment_headers = ('选择', '文件名', '格式', '大小', '上传时间')
        attachment_widths = {
            'selected': 52,
            'file_name': 380,
            'file_type': 90,
            'file_size': 100,
            'uploaded_at': 155,
        }
        for column, header in zip(self.attachment_tree['columns'], attachment_headers):
            self.attachment_tree.heading(column, text=header)
            self.attachment_tree.column(
                column,
                width=attachment_widths[column],
                stretch=False,
                anchor=tk.CENTER if column == 'selected' else tk.W,
            )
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
        attachment_actions.grid(row=attachment_row + 1, column=1, columnspan=9, sticky=tk.W, padx=4, pady=(0, 4))
        ttk.Label(attachment_actions, text='双击文件名使用默认程序打开').pack(side=tk.LEFT, padx=(0, 12))
        ttk.Button(attachment_actions, text='上传附件', command=self.upload_contract_attachment).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(attachment_actions, text='下载附件', command=self.download_selected_attachment).pack(side=tk.LEFT)
        ttk.Button(attachment_actions, text='删除附件', command=self.delete_selected_attachment).pack(side=tk.LEFT, padx=(4, 0))

        for col in (0, 2, 4, 6, 8):
            parent.columnconfigure(col, minsize=78)
        for col in (1, 3, 5, 7, 9):
            parent.columnconfigure(col, weight=1, minsize=110)
        self.amount_keys = amount_keys

    def refresh(self, selected_id=None):
        for item in self.tree.get_children():
            self.tree.delete(item)
        # Rollups are maintained when downstream data changes.  A list refresh must
        # remain read-only so switching here from another module is immediate.
        rows = db.get_contract_master_list_rows()
        rows = self.ledger_tools.prepare_rows(rows)
        rows = sort_contract_rows(rows, self.sort_column, self.sort_descending)
        self.recognition_risks_by_contract_id = {
            row['contract_id']: row.get('recognition_risk_summary') or '' for row in rows
        }
        for column, header in zip(self.columns, self.headers):
            suffix = ''
            if column == self.sort_column:
                suffix = ' [降]' if self.sort_descending else ' [升]'
            self.tree.heading(column, text=header + suffix)

        selected_item = None
        for row in rows:
            checked = '☑' if row['contract_id'] in self.checked_contract_ids else '☐'
            list_row = dict(row)
            list_row['contract_amount_origin'] = format_amount(row['contract_amount_origin'])
            list_row['contract_amount_cost_included'] = format_amount(row['contract_amount_cost_included'])
            list_row['contract_amount_dynamic'] = format_amount(row['contract_amount_dynamic'])
            list_row['review_marker'] = '!' if (
                row['ocr_review_status'] == 0 and row['recognition_risk_summary']
            ) else ''
            item_id = self.tree.insert(
                '',
                tk.END,
                values=(checked,) + contract_list_values(list_row, self.contract_columns),
                tags=('pending_ocr_review',) if list_row['review_marker'] else (),
            )
            if row['contract_id'] == selected_id:
                selected_item = item_id
        if selected_item:
            self.tree.selection_set(selected_item)
            self.tree.focus(selected_item)
            self.on_select(None)
        else:
            self.clear_detail()

    def get_recognition_risk_tooltip(self, item_id):
        values = self.tree.item(item_id).get('values') or ()
        if len(values) < 2:
            return ''
        return self.recognition_risks_by_contract_id.get(int(values[1]), '')

    def on_sort(self, column):
        if column == 'selected':
            return
        if self.sort_column == column:
            self.sort_descending = not self.sort_descending
        else:
            self.sort_column = column
            self.sort_descending = column in NUMERIC_LIST_COLUMNS
        self.refresh(self.current_id)

    def on_select(self, _event):
        selected = self.tree.selection()
        if not selected:
            return
        self.current_id = self.tree.item(selected[0])['values'][1]
        row = db.get_contract_detail(self.current_id)
        if not row:
            self.clear_detail()
            return
        for key, variable in self.detail_vars.items():
            value = row[key] if key in row.keys() else ''
            variable.set(format_amount(value) if key in self.amount_keys else ('' if value is None else str(value)))
        self.set_payment_method(row.get('payment_method_desc'))
        self.load_attachments()

    def load_attachments(self):
        for item in self.attachment_tree.get_children():
            self.attachment_tree.delete(item)
        self.current_attachments = list_attachments('contract_master', self.current_id)
        self.checked_attachment_ids.intersection_update(
            {attachment['attachment_id'] for attachment in self.current_attachments}
        )
        for attachment in self.current_attachments:
            checked = '☑' if attachment['attachment_id'] in self.checked_attachment_ids else '☐'
            type_label, _color = get_attachment_file_type_style(attachment['file_name'])
            icon_key = get_attachment_file_type_icon_key(attachment['file_name'])
            self.attachment_tree.insert(
                '',
                tk.END,
                iid=str(attachment['attachment_id']),
                text=type_label,
                image=self.attachment_icons[icon_key],
                values=(
                    checked,
                    attachment['file_name'],
                    attachment.get('file_type') or '',
                    format_attachment_size(attachment.get('file_size')),
                    attachment.get('uploaded_at') or '',
                ),
            )

    def on_contract_checkbox_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell' or self.tree.identify_column(event.x) != '#1':
            return
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        contract_id = int(self.tree.item(item_id)['values'][1])
        if contract_id in self.checked_contract_ids:
            self.checked_contract_ids.remove(contract_id)
        else:
            self.checked_contract_ids.add(contract_id)
        self.tree.set(item_id, 'selected', '☑' if contract_id in self.checked_contract_ids else '☐')
        self.ledger_tools.sync_selection_button()
        return 'break'

    def on_contract_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell' or self.tree.identify_column(event.x) == '#1':
            return 'break'
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        self.tree.selection_set(item_id)
        self.tree.focus(item_id)
        self.on_select(None)
        self.open_edit_contract()
        return 'break'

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

    def on_attachment_double_click(self, event):
        if (
            self.attachment_tree.identify_region(event.x, event.y) != 'cell'
            or self.attachment_tree.identify_column(event.x) != '#2'
        ):
            return 'break'
        item_id = self.attachment_tree.identify_row(event.y)
        if not item_id:
            return 'break'
        self.attachment_tree.selection_set(item_id)
        self.attachment_tree.focus(item_id)
        self.preview_selected_attachment()
        return 'break'

    def get_selected_attachment(self):
        selection = self.attachment_tree.selection()
        if not selection:
            return None
        attachment_id = selection[0]
        for attachment in self.current_attachments:
            if str(attachment['attachment_id']) == str(attachment_id):
                return attachment
        return None

    def get_attachment_by_item_id(self, item_id):
        for attachment in self.current_attachments:
            if str(attachment['attachment_id']) == str(item_id):
                return attachment
        return None

    def upload_contract_attachment(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条合同记录')
            return
        path = filedialog.askopenfilename(
            parent=self.parent.winfo_toplevel(),
            title='上传合同附件',
            filetypes=[
                ('所有文件', '*.*'),
                ('合同文件', '*.doc *.docx *.pdf'),
                ('Word 文档', '*.doc *.docx'),
                ('PDF 文件', '*.pdf'),
            ],
        )
        if not path:
            return
        try:
            attachment = create_attachment_record(
                path,
                related_table='contract_master',
                related_id=self.current_id,
                description='合同主档附件',
            )
            db.execute_write(
                'UPDATE contract_master SET file_id = ?, updated_at = CURRENT_TIMESTAMP WHERE contract_id = ?',
                (str(attachment['attachment_id']), self.current_id),
            )
        except Exception as exc:
            messagebox.showerror('错误', f'上传附件失败: {exc}')
            return
        self.load_attachments()
        messagebox.showinfo('成功', f'已上传附件：{attachment["file_name"]}')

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
        deleted_count = 0
        try:
            for attachment_id in selected_ids:
                deleted = delete_attachment_record(attachment_id)
                if deleted:
                    deleted_count += 1
            remaining = list_attachments('contract_master', self.current_id)
            master_rows = db.execute_query(
                'SELECT file_id FROM contract_master WHERE contract_id = ?',
                (self.current_id,),
            )
            if master_rows and str(master_rows[0]['file_id'] or '') in {str(value) for value in selected_ids}:
                replacement_file_id = str(remaining[0]['attachment_id']) if remaining else None
                db.execute_write(
                    'UPDATE contract_master SET file_id = ?, updated_at = CURRENT_TIMESTAMP WHERE contract_id = ?',
                    (replacement_file_id, self.current_id),
                )
        except Exception as exc:
            messagebox.showerror('错误', f'删除附件失败: {exc}')
            return
        self.checked_attachment_ids.difference_update(selected_ids)
        self.load_attachments()
        messagebox.showinfo('成功', f'已删除 {deleted_count} 个附件')

    def preview_selected_attachment(self):
        attachment = self.get_selected_attachment()
        if not attachment:
            messagebox.showwarning('提示', '请先选择一个附件')
            return
        path = attachment['file_path']
        if not os.path.isfile(path):
            messagebox.showerror('错误', f'附件文件不存在：\n{path}')
            return
        try:
            os.startfile(path)
        except Exception as exc:
            messagebox.showerror('错误', f'预览附件失败: {exc}')

    def download_selected_attachment(self):
        attachment = self.get_selected_attachment()
        if not attachment:
            messagebox.showwarning('提示', '请先选择一个附件')
            return
        source_path = attachment['file_path']
        if not os.path.isfile(source_path):
            messagebox.showerror('错误', f'附件文件不存在：\n{source_path}')
            return
        target_path = filedialog.asksaveasfilename(
            parent=self.parent.winfo_toplevel(),
            title='下载附件',
            initialfile=attachment['file_name'],
        )
        if not target_path:
            return
        try:
            shutil.copy2(source_path, target_path)
        except Exception as exc:
            messagebox.showerror('错误', f'下载附件失败: {exc}')
            return
        messagebox.showinfo('成功', f'附件已保存到：\n{target_path}')

    def set_payment_method(self, value):
        self.payment_method_text.configure(state=tk.NORMAL)
        self.payment_method_text.delete('1.0', tk.END)
        self.payment_method_text.insert('1.0', value or '')
        self.payment_method_text.configure(state=tk.NORMAL)

    def clear_detail(self):
        self.current_id = None
        self.current_attachments = []
        for variable in self.detail_vars.values():
            variable.set('')
        self.set_payment_method('')
        for item in self.attachment_tree.get_children():
            self.attachment_tree.delete(item)

    def open_new_contract(self):
        ContractEntryDialog(self.parent, lambda contract_id: self.refresh(contract_id))

    def open_ai_review_settings(self):
        AiReviewSettingsDialog(self.parent)

    def open_edit_contract(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条合同记录')
            return
        ContractEntryDialog(self.parent, lambda contract_id: self.refresh(contract_id), contract_id=self.current_id)

    def open_batch_import(self):
        BatchContractImportDialog(self.parent, self.import_recognized_results)

    def open_ledger_import(self):
        system_number_mode = load_app_settings().get('contract_number_mode') == 'system'
        fields = [
            {'key': 'project_period', 'label': '项目分期', 'required': True, 'aliases': ('项目名称/分期', '所属项目')},
            {'key': 'contract_no', 'label': '合同编号', 'required': not system_number_mode, 'disabled': system_number_mode},
            {'key': 'contract_name', 'label': '合同名称', 'required': True},
            {'key': 'contract_party_a', 'label': '甲方单位'}, {'key': 'contract_party_b', 'label': '乙方单位'},
            {'key': 'sign_date', 'label': '签约日期', 'kind': 'date'},
            {'key': 'contract_amount_origin', 'label': '签约金额', 'kind': 'amount', 'aliases': ('原始金额', '有效签约金额', '合同金额')},
            {'key': 'contract_amount_non_cost', 'label': '不纳入成本金额', 'kind': 'amount'},
            {'key': 'cost_category', 'label': '成本科目归属'}, {'key': 'payment_method_desc', 'label': '付款方式'},
        ]
        LedgerImportDialog(self.parent, '合同台账', fields, lambda h, r, m: self.import_ledger_rows(h, r, m, fields))

    def import_ledger_rows(self, headers, rows, mapping, fields):
        created = duplicate_skipped = supplement_skipped = 0
        unimported = []
        cross_project_contracts = []
        review_decisions = self._review_ledger_import_similarities(headers, rows, mapping, fields)
        if review_decisions is None:
            return '已取消疑似重复合同核对，未写入任何台账记录。'
        period_rows = db.execute_query(
            '''SELECT project_period_id, project_name, COALESCE(period_name, '') AS period_name, project_code, period_code
               FROM project_period WHERE COALESCE(is_virtual_cross_period, 0) = 0'''
        )
        project_names = list(dict.fromkeys(item['project_name'] for item in period_rows))
        for row_number, row in enumerate(rows, start=2):
            values, errors = normalize_mapped_row(headers, row, mapping, fields)
            if errors:
                unimported.append((row_number, row, '；'.join(errors)))
                continue
            contract_name = values['contract_name'].strip()
            if '补充合同' in contract_name or '补充协议' in contract_name:
                supplement_skipped += 1
                unimported.append((row_number, row, '合同名称包含“补充合同”或“补充协议”，按主合同导入规则跳过'))
                continue
            reviewed_match = review_decisions.get(row_number)
            if reviewed_match:
                match, continue_import = reviewed_match
                if match['strict'] or not continue_import:
                    duplicate_skipped += 1
                    action = '严格重复，已强制跳过' if match['strict'] else '高相似度重复，用户选择跳过'
                    unimported.append((row_number, row, f'{action}（系统合同编号：{match["contract_no"]}；{similarity_reason(match)}）'))
                    continue
            project_period = normalize_project_period_label(values['project_period'])
            source_key = project_period_match_key(project_period)
            source_projects = source_project_names(project_period)
            if len(source_projects) < 2:
                source_projects = project_names_in_source_label(project_period, project_names)
            is_cross_project = (
                len(source_projects) >= 2
                or source_project_period_count(project_period) >= 2
            )
            periods = [
                item for item in period_rows
                if project_period_match_key(
                    item['project_name'] + (f" / {item['period_name']}" if item['period_name'] else '')
                ) == source_key
                or project_period_match_key(item['project_name']) == source_key
            ]
            if is_cross_project:
                primary_project = source_projects[0]
                project_period_id = db.ensure_virtual_cross_period(primary_project)
                is_cross_period = 1
            elif len(periods) == 1:
                primary_project = periods[0]['project_name']
                project_period_id = periods[0]['project_period_id']
                is_cross_period = 0
            else:
                unimported.append((row_number, row, f'项目分期未唯一匹配：{values["project_period"]}'))
                continue
            number_settings = load_app_settings()
            system_number_mode = number_settings.get('contract_number_mode') == 'system'
            duplicate = db.find_contract_import_duplicates(
                values['contract_no'],
                project_period_id,
                values['contract_name'],
                values['contract_party_a'],
                values['contract_party_b'],
                values['sign_date'],
                values['contract_amount_origin'],
            )
            if duplicate:
                duplicate_skipped += 1
                existing_no = duplicate[0].get('contract_no') or '无编号'
                unimported.append((row_number, row, f'与数据库已有合同重复（系统合同编号：{existing_no}），已跳过'))
                continue
            else:
                cost_category = values['cost_category'] or '建安成本'
                signing_amount = float(values['contract_amount_origin'] or 0)
                non_cost_amount = float(values['contract_amount_non_cost'] or 0)
                if non_cost_amount > signing_amount:
                    unimported.append((row_number, row, '不纳入成本金额不得大于签约金额'))
                    continue
                if system_number_mode:
                    period = db.get_project_period(project_period_id)
                    prefix = build_prefix(number_settings, period.get('project_code'), period.get('period_code'), cost_category)
                    conn = db.connect()
                    try:
                        conn.execute('BEGIN')
                        registry_id, sequence_no = allocate_number(conn, 'contract', prefix, number_settings.get('contract_number_preserve_deleted', True))
                        values['contract_no'] = compose_number(prefix, sequence_no, number_settings.get('contract_number_use_sequence', True))
                        cursor = conn.execute('''INSERT INTO contract_master (project_period_id, contract_no, contract_name, cost_category, contract_party_a, contract_party_b, sign_date, contract_amount_origin, contract_amount_non_cost, is_cross_period, data_source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)''',
                            (project_period_id, values['contract_no'], values['contract_name'], cost_category, values['contract_party_a'], values['contract_party_b'], values['sign_date'], signing_amount, non_cost_amount, is_cross_period))
                        contract_id = cursor.lastrowid; bind_number(conn, registry_id, contract_id); conn.commit()
                    except Exception:
                        conn.rollback(); raise
                else:
                    contract_id = db.execute_write('''INSERT INTO contract_master (project_period_id, contract_no, contract_name, cost_category, contract_party_a, contract_party_b, sign_date, contract_amount_origin, contract_amount_non_cost, is_cross_period, data_source) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)''',
                        (project_period_id, values['contract_no'], values['contract_name'], cost_category, values['contract_party_a'], values['contract_party_b'], values['sign_date'], signing_amount, non_cost_amount, is_cross_period))
                db.refresh_contract_rollups(contract_id)
                created += 1
            if is_cross_period:
                from src.views.contract_cross_view import ensure_cross_master_record
                ensure_cross_master_record(db, contract_id)
                cross_project_contracts.append((row_number, values['contract_no'], values['contract_name'], primary_project))
        self.refresh()
        report_path = write_unimported_contract_report(mapping.get('_source_path', ''), headers, unimported)
        result = f'新增 {created} 条，重复跳过 {duplicate_skipped} 条，补充合同规则跳过 {supplement_skipped} 条，其他未导入 {len(unimported) - duplicate_skipped - supplement_skipped} 条。'
        if report_path:
            result += f'\n\n未导入合同核对文件：\n{report_path}'
        else:
            result += '\n\n全部记录均已导入或更新，未生成未导入合同核对文件。'
        if cross_project_contracts:
            lines = [
                f'第{row_number}行 {contract_no or contract_name}：以“{project_name}”为主属项目录入'
                for row_number, contract_no, contract_name, project_name in cross_project_contracts
            ]
            result += '\n\n检测到跨项目合同，已按跨期类型录入，请确认复核：\n' + '\n'.join(lines)
        return result

    def _review_ledger_import_similarities(self, headers, rows, mapping, fields):
        entries = []
        for row_number, row in enumerate(rows, start=2):
            values, errors = normalize_mapped_row(headers, row, mapping, fields)
            if errors:
                continue
            contract_name = values.get('contract_name', '').strip()
            if not contract_name or '补充合同' in contract_name or '补充协议' in contract_name:
                continue
            proposal = {
                'contract_no': values.get('contract_no', ''),
                'project_period_id': None,
                'contract_name': contract_name,
                'contract_party_a': values.get('contract_party_a', ''),
                'contract_party_b': values.get('contract_party_b', ''),
                'sign_date': values.get('sign_date', ''),
                'contract_amount_origin': values.get('contract_amount_origin', ''),
            }
            matches = find_similar_contracts(db, proposal)
            if not matches:
                continue
            match = matches[0]
            entries.append({
                'key': row_number, 'source': f'第 {row_number} 行', 'proposal': proposal,
                'match': match, 'reason': similarity_reason(match),
            })
        if not entries:
            return {}
        decisions = ContractSimilarityReviewDialog(self.parent, entries).show()
        if decisions is None:
            return None
        return {
            entry['key']: (entry['match'], bool(decisions.get(entry['key'], False)))
            for entry in entries
        }

    def import_recognized_contracts(self, file_paths, period_id):
        return self.import_recognized_results(batch_recognize_contract_files(
            file_paths,
            recognize_contract_number=load_app_settings().get('contract_number_mode') != 'system',
        ), period_id)

    def import_recognized_results(self, recognition_results, period_id, include_attachments=True):
        imported = 0
        failed = []
        pending = []
        system_number_mode = load_app_settings().get('contract_number_mode') == 'system'
        for result in recognition_results:
            file_path = result['file_path']
            if result['error']:
                failed.append(f'{os.path.basename(file_path)}：{result["error"]}')
                continue
            try:
                row = recognized_to_contract_row(result['recognized'], fallback_name=file_path)
                row['contract_no'] = resolve_batch_contract_no(result['recognized'])
                proposal = {
                    'contract_no': '' if system_number_mode else row['contract_no'],
                    'project_period_id': period_id,
                    'contract_name': row['contract_name'],
                    'contract_party_a': row['contract_party_a'],
                    'contract_party_b': row['contract_party_b'],
                    'sign_date': row['sign_date'],
                    'contract_amount_origin': parse_contract_amount_origin(row['contract_amount_origin']),
                }
                matches = find_similar_contracts(db, proposal)
                pending.append({
                    'key': len(pending), 'file_path': file_path, 'recognized': result['recognized'],
                    'row': row, 'proposal': proposal, 'match': matches[0] if matches else None,
                })
            except Exception as exc:
                failed.append(f'{os.path.basename(file_path)}：{exc}')
        review_entries = [
            {
                'key': item['key'], 'source': os.path.basename(item['file_path']),
                'proposal': item['proposal'], 'match': item['match'], 'reason': similarity_reason(item['match']),
            }
            for item in pending if item['match']
        ]
        decisions = {}
        if review_entries:
            decisions = ContractSimilarityReviewDialog(self.parent, review_entries).show()
            if decisions is None:
                return 0, failed + ['已取消疑似重复合同核对，未写入任何识别结果']
        for item in pending:
            match = item['match']
            if match and (match['strict'] or not decisions.get(item['key'], False)):
                action = '严格重复，已强制跳过' if match['strict'] else '高相似度，用户选择跳过'
                failed.append(f"{os.path.basename(item['file_path'])}：{action}（{match['contract_no']}，{similarity_reason(match)}）")
                continue
            try:
                self.create_contract_from_recognition(
                    item['file_path'], item['recognized'], period_id, prepared_row=item['row'],
                    include_attachment=include_attachments,
                )
                imported += 1
            except Exception as exc:
                failed.append(f"{os.path.basename(item['file_path'])}：{exc}")
        self.refresh()
        return imported, failed

    def create_contract_from_recognition(
        self, file_path, recognized, period_id, prepared_row=None, include_attachment=True,
    ):
        row = dict(prepared_row or recognized_to_contract_row(recognized, fallback_name=file_path))
        app_settings = load_app_settings()
        confidence = float(row.get('recognition_confidence') or 0)
        pending_review = (
            app_settings['require_manual_ocr_review']
            or (app_settings['warn_low_confidence'] and confidence < 0.75)
        )
        if not prepared_row:
            row['contract_no'] = resolve_batch_contract_no(recognized)
        if app_settings.get('contract_number_mode') == 'system':
            period = db.get_project_period(period_id)
            prefix = build_prefix(app_settings, period.get('project_code'), period.get('period_code'), '建安成本')
            conn = db.connect()
            try:
                conn.execute('BEGIN')
                registry_id, sequence_no = allocate_number(conn, 'contract', prefix, app_settings.get('contract_number_preserve_deleted', True))
                row['contract_no'] = compose_number(prefix, sequence_no, app_settings.get('contract_number_use_sequence', True))
                cursor = conn.execute(
                    '''INSERT INTO contract_master
                       (contract_no, contract_name, cost_category, contract_party_a, contract_party_b, sign_date,
                        start_date, end_date, contract_amount_origin, is_cross_period, performance_status,
                        settlement_required, settlement_status, payment_method_desc, recognition_status, recognition_confidence,
                        ocr_review_status, recognition_risk_summary, data_source, project_period_id)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    (row['contract_no'], row['contract_name'], '建安成本', row['contract_party_a'], row['contract_party_b'], row['sign_date'], row['start_date'], row['end_date'], parse_contract_amount_origin(row['contract_amount_origin']), 0 if pending_review else 1, 0, None, 0, row['payment_method_desc'], 2, row.get('recognition_confidence'), 0, '；'.join(recognized.get('_recognition_risks') or []), 2, period_id),
                )
                contract_id = cursor.lastrowid; bind_number(conn, registry_id, contract_id); conn.commit()
            except Exception:
                conn.rollback(); raise
        else:
            contract_id = db.execute_write(
            '''INSERT INTO contract_master
               (contract_no, contract_name, cost_category, contract_party_a, contract_party_b, sign_date,
                start_date, end_date, contract_amount_origin, is_cross_period, performance_status,
               settlement_required, settlement_status, payment_method_desc, recognition_status, recognition_confidence,
                ocr_review_status, recognition_risk_summary, data_source, project_period_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
            (
                row['contract_no'],
                row['contract_name'],
                '建安成本',
                row['contract_party_a'],
                row['contract_party_b'],
                row['sign_date'],
                row['start_date'],
                row['end_date'],
                parse_contract_amount_origin(row['contract_amount_origin']),
                0 if pending_review else 1,
                0,
                None,
                0,
                row['payment_method_desc'],
                2,
                row.get('recognition_confidence'),
                0,
                '；'.join(recognized.get('_recognition_risks') or []),
                2,
                period_id,
            ),
            )
        if include_attachment:
            attachment = create_attachment_record(
                file_path,
                related_table='contract_master',
                related_id=contract_id,
                description='批量识别导入合同附件',
            )
            db.execute_write(
                'UPDATE contract_master SET file_id = ? WHERE contract_id = ?',
                (str(attachment['attachment_id']), contract_id),
            )
        db.refresh_contract_rollups(contract_id)
        return contract_id

    def on_delete(self):
        selected_ids = set(self.checked_contract_ids)
        if not selected_ids and self.current_id:
            selected_ids = {int(self.current_id)}
        if not selected_ids:
            messagebox.showwarning('提示', '请先选择一条合同记录')
            return
        if not confirm_batch_delete(self.parent, '合同台账', len(selected_ids)):
            return

        summary = get_contract_dependency_summary(db, selected_ids)
        if summary['has_dependencies']:
            dialog = DangerousContractDeleteDialog(self.parent, len(selected_ids), summary)
            if not dialog.confirmed:
                return

        try:
            result = cascade_delete_contracts(db, selected_ids)
        except Exception as exc:
            messagebox.showerror('删除失败', f'合同及下游数据未删除：{exc}')
            return
        self.checked_contract_ids.difference_update(selected_ids)
        self.refresh()
        message = f'已彻底删除 {result["contract_master"]} 条合同及其关联数据。'
        if result['attachment']:
            message += f'\n已删除 {result["attachment"]} 个附件记录、{result["deleted_file_count"]} 个附件文件。'
        if result['file_cleanup_failures']:
            message += '\n以下附件文件未能清理：' + '；'.join(result['file_cleanup_failures'][:3])
        messagebox.showinfo('删除结果', message)
