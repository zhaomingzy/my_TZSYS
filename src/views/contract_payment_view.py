# ============================================================
# 产值付款台账 - 已完成付款登记
# ============================================================

import os
import shutil
import sqlite3
import tkinter as tk
from calendar import monthrange
from datetime import date, datetime
from tkinter import filedialog, messagebox, ttk

from src.models.attachment_manager import create_attachment_record, delete_attachment_record, list_attachments
from src.models.db_manager import db
from src.views.dialog_positioning import create_centered_toplevel
from src.views.contract_selector import SearchableContractSelector
from src.views.attachment_preview import AttachmentClickPreviewController
from src.views.ledger_export import ExportColumn, LedgerToolController, confirm_batch_delete
from src.views.risk_tooltip import HoverTooltip, TreeviewCellTooltip
from src.views.ui_theme import (
    add_horizontal_scrollbar, autofit_treeview_columns, flash_required_fields,
    make_text_readonly_selectable,
)


PAYMENT_STATUS = {'待审核': 0, '审核中': 1, '已付款': 2, '已驳回': 3}
PAYMENT_STATUS_LABELS = {value: key for key, value in PAYMENT_STATUS.items()}

LIST_COLUMNS = (
    'payment_application_id',
    'cost_category',
    'contract_no',
    'contract_name',
    'project_period',
    'payment_batch_no',
    'before_payment_confirmed_output_amount',
    'before_payment_paid_amount',
    'before_payment_paid_ratio',
    'current_application_amount',
    'current_confirmed_output_amount',
    'cumulative_paid_amount',
    'contract_cumulative_paid_ratio',
    'cumulative_confirmed_output_amount',
    'payment_date',
    'updated_at',
    'risk_indicator',
)
LIST_HEADERS = (
    'ID',
    '成本科目归属',
    '合同编号',
    '合同名称',
    '项目分期',
    '批次/期次',
    '付款前累计确认产值',
    '付款前累计已付款',
    '付款前累计已付款比例',
    '本条实付款',
    '本条确认产值',
    '累计实付款（含本次）',
    '合同累计预付款比例',
    '累计确认产值（含本次）',
    '付款日期',
    '更新时间',
    '风险提示',
)
NUMERIC_LIST_COLUMNS = {
    'payment_application_id',
    'before_payment_confirmed_output_amount',
    'before_payment_paid_amount',
    'before_payment_paid_ratio',
    'current_application_amount',
    'current_confirmed_output_amount',
    'cumulative_paid_amount',
    'contract_cumulative_paid_ratio',
    'cumulative_confirmed_output_amount',
}
PERCENTAGE_KEYS = {'before_payment_paid_ratio', 'contract_cumulative_paid_ratio'}
DATE_LIST_COLUMNS = {'payment_date', 'updated_at'}
DETAIL_AMOUNT_KEYS = {
    'before_payment_confirmed_output_amount',
    'before_payment_paid_amount',
    'current_application_amount',
    'current_confirmed_output_amount',
    'contract_paid_amount',
    'contract_output_amount_confirmed',
    'contract_amount_origin',
    'contract_amount_cost_included',
    'contract_amount_dynamic',
}
PAYMENT_AMOUNT_KEYS = DETAIL_AMOUNT_KEYS - {
    'contract_amount_origin',
    'contract_amount_cost_included',
    'contract_amount_dynamic',
}
MANUAL_DETAIL_KEYS = {
    'current_application_amount',
    'current_confirmed_output_amount',
    'payment_date',
}
SYSTEM_ENTRY_STYLE = 'PaymentSystem.TEntry'
MANUAL_ENTRY_STYLE = 'PaymentManual.TEntry'


def format_money(value):
    return f'{float(value or 0):,.2f}'


def format_payment_money(value):
    return f'¥{format_money(value)}'


def format_project_period(row):
    project_period = row.get('project_name') or ''
    if row.get('period_name'):
        project_period = f'{project_period} / {row["period_name"]}'
    if row.get('project_period_code'):
        project_period = f'{project_period} [{row["project_period_code"]}]'
    return project_period


def format_percentage(value):
    return f'{float(value or 0):.2%}'


def parse_non_negative_amount(value, field_name):
    text = str(value or '').strip().replace('¥', '').replace(',', '')
    if text == '':
        return 0.0
    try:
        amount = float(text)
    except ValueError as exc:
        raise ValueError(f'{field_name}必须是数字') from exc
    if amount < 0:
        raise ValueError(f'{field_name}不能为负数')
    return amount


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


def parse_sort_datetime(value):
    if not value:
        return datetime.min
    text = str(value)
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d'):
        try:
            return datetime.strptime(text[:19 if ' ' in fmt else 10], fmt)
        except ValueError:
            continue
    return datetime.min


def payment_list_values(row, columns=LIST_COLUMNS):
    values = []
    for column in columns:
        if column == 'risk_indicator':
            values.append(get_payment_risk_indicator(row))
        elif column == 'project_period':
            values.append(format_project_period(row))
        elif column == 'payment_status_label':
            values.append(PAYMENT_STATUS_LABELS.get(row.get('payment_status'), '?'))
        elif column in PERCENTAGE_KEYS:
            values.append(format_percentage(row.get(column)))
        elif column in NUMERIC_LIST_COLUMNS and column != 'payment_application_id':
            values.append(format_payment_money(row.get(column)))
        else:
            values.append('' if row.get(column) is None else row.get(column))
    return tuple(values)


def sort_payment_rows(rows, column, descending=False):
    def sort_key(row):
        if column == 'risk_indicator':
            return {'normal': 0, 'near_limit': 1, 'over_limit': 2}[get_payment_row_risk_status(row)]
        if column == 'project_period':
            return format_project_period(row)
        if column == 'payment_status_label':
            return PAYMENT_STATUS_LABELS.get(row.get('payment_status'), '')
        if column in NUMERIC_LIST_COLUMNS:
            return float(row.get(column) or 0)
        if column in DATE_LIST_COLUMNS:
            return parse_sort_datetime(row.get(column))
        return str(row.get(column) or '').lower()

    return sorted(rows, key=sort_key, reverse=descending)


def get_contract_options(database):
    rows = database.execute_query(
        '''
        SELECT c.contract_id, c.contract_no, c.contract_name, c.project_period_id,
               p.project_name, p.period_name, p.project_period_code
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
            'label': (
                f'{row["contract_no"]} - {row["contract_name"]} / '
                f'{period_name} (ID:{row["contract_id"]})'
            ),
            'row': row,
        })
    return options


def get_contract(database, contract_id):
    rows = database.execute_query(
        'SELECT contract_id, project_period_id FROM contract_master WHERE contract_id = ?',
        (contract_id,),
    )
    return rows[0] if rows else None


def format_payment_batch_no(payment_count):
    chinese_digits = '零一二三四五六七八九'
    if 1 <= payment_count <= 10:
        number = '十' if payment_count == 10 else chinese_digits[payment_count]
    elif 11 <= payment_count < 100:
        tens, units = divmod(payment_count, 10)
        number = f'{chinese_digits[tens]}十{chinese_digits[units] if units else ""}'
    else:
        number = str(payment_count)
    return f'第{number}次'


def get_new_payment_defaults(database, contract_id):
    """Return the next batch and pre-payment totals for a contract."""
    contract = get_contract(database, contract_id)
    if not contract:
        raise ValueError('合同不存在')

    database.refresh_contract_rollups(contract_id)
    rows = database.execute_query(
        '''
        SELECT c.output_amount_confirmed, c.paid_amount,
               (SELECT COUNT(*) FROM contract_payment pay WHERE pay.contract_id = c.contract_id)
                   AS payment_count
        FROM contract_master c
        WHERE c.contract_id = ?
        ''',
        (contract_id,),
    )
    row = rows[0]
    return {
        'payment_batch_no': format_payment_batch_no(int(row['payment_count'] or 0) + 1),
        'before_payment_confirmed_output_amount': float(row['output_amount_confirmed'] or 0),
        'before_payment_paid_amount': float(row['paid_amount'] or 0),
    }


def get_contract_payment_limit_summary(
    database,
    contract_id,
    current_application_amount,
    current_confirmed_output_amount,
    payment_application_id=None,
):
    """Calculate post-save payment totals without counting an edited row twice."""
    contract = get_contract(database, contract_id)
    if not contract:
        raise ValueError('合同不存在')

    database.refresh_contract_rollups(contract_id)
    rows = database.execute_query(
        '''
        SELECT c.contract_amount_dynamic,
               COALESCE(SUM(pay.current_application_amount), 0) AS saved_paid_amount,
               COALESCE(SUM(pay.current_confirmed_output_amount), 0) AS saved_confirmed_output_amount
        FROM contract_master c
        LEFT JOIN contract_payment pay
            ON pay.contract_id = c.contract_id
           AND (? IS NULL OR pay.payment_application_id != ?)
        WHERE c.contract_id = ?
        GROUP BY c.contract_id
        ''',
        (payment_application_id, payment_application_id, contract_id),
    )
    row = rows[0]
    return {
        'contract_amount_dynamic': float(row['contract_amount_dynamic'] or 0),
        'cumulative_paid_amount': float(row['saved_paid_amount'] or 0) + float(current_application_amount or 0),
        'cumulative_confirmed_output_amount': (
            float(row['saved_confirmed_output_amount'] or 0)
            + float(current_confirmed_output_amount or 0)
        ),
    }


def evaluate_contract_payment_limit(summary):
    """Classify each payment total as normal, near the limit, or over the limit."""
    dynamic_amount = float(summary.get('contract_amount_dynamic') or 0)
    items = []
    for key, label in (
        ('cumulative_confirmed_output_amount', '累计确认产值'),
        ('cumulative_paid_amount', '累计实付款'),
    ):
        amount = float(summary.get(key) or 0)
        difference = amount - dynamic_amount
        if amount > dynamic_amount:
            status = 'over_limit'
        elif dynamic_amount > 0 and abs(difference) / dynamic_amount < 0.03:
            status = 'near_limit'
        else:
            status = 'normal'
        items.append({
            'key': key,
            'label': label,
            'amount': amount,
            'difference': difference,
            'status': status,
        })
    return {
        **summary,
        'items': items,
        'over_limit_items': [item for item in items if item['status'] == 'over_limit'],
        'near_limit_items': [item for item in items if item['status'] == 'near_limit'],
    }


def get_payment_row_risk_status(row):
    """Return the list-row color state using the payment record's stored cumulative values."""
    assessment = get_payment_row_risk_assessment(row)
    if assessment['over_limit_items']:
        return 'over_limit'
    if assessment['near_limit_items']:
        return 'near_limit'
    return 'normal'


def get_payment_row_risk_assessment(row):
    return evaluate_contract_payment_limit({
        'contract_amount_dynamic': row.get('contract_amount_dynamic'),
        'cumulative_paid_amount': row.get('cumulative_paid_amount', row.get('contract_paid_amount')),
        'cumulative_confirmed_output_amount': row.get(
            'cumulative_confirmed_output_amount', row.get('contract_output_amount_confirmed')
        ),
    })


def get_payment_risk_indicator(row):
    status = get_payment_row_risk_status(row)
    if status == 'over_limit':
        return '!!!'
    if status == 'near_limit':
        return '⚠'
    return ''


def get_payment_risk_tooltip(row, keys=None):
    assessment = get_payment_row_risk_assessment(row)
    items = [item for item in assessment['items'] if item['status'] != 'normal']
    if keys is not None:
        items = [item for item in items if item['key'] in keys]
    if not items:
        return ''
    title = '超额提醒' if any(item['status'] == 'over_limit' for item in items) else '接近超额提醒'
    return f'{title}\n{format_payment_limit_message(assessment, items)}'


def format_payment_limit_message(assessment, items):
    dynamic_amount = assessment['contract_amount_dynamic']
    lines = [f'合同有效动态金额：{format_payment_money(dynamic_amount)}']
    for item in items:
        lines.append(
            f'{item["label"]}：{format_payment_money(item["amount"])} '
            f'（差额：{format_payment_money(abs(item["difference"]))}）'
        )
    return '\n'.join(lines)


def get_payment_rows(database):
    return database.execute_query(
        '''
        SELECT pay.payment_application_id, pay.contract_id, pay.project_period_id,
               pay.payment_batch_no,
               pay.before_payment_confirmed_output_amount,
               pay.before_payment_paid_amount,
               pay.current_application_amount,
               pay.current_confirmed_output_amount,
               COALESCE(pay.before_payment_paid_amount, 0)
                   + COALESCE(pay.current_application_amount, 0) AS cumulative_paid_amount,
               CASE WHEN COALESCE(c.contract_amount_dynamic, 0) > 0
                    THEN 1.0 * COALESCE(pay.before_payment_paid_amount, 0) / c.contract_amount_dynamic
                    ELSE 0 END AS before_payment_paid_ratio,
               CASE WHEN COALESCE(c.contract_amount_dynamic, 0) > 0
                    THEN 1.0 * (COALESCE(pay.before_payment_paid_amount, 0)
                          + COALESCE(pay.current_application_amount, 0)) / c.contract_amount_dynamic
                    ELSE 0 END AS contract_cumulative_paid_ratio,
               COALESCE(pay.before_payment_confirmed_output_amount, 0)
                   + COALESCE(pay.current_confirmed_output_amount, 0) AS cumulative_confirmed_output_amount,
               pay.payment_date, pay.payment_method, pay.payment_status,
               pay.file_id, pay.remark, pay.created_at, pay.updated_at,
               c.contract_no, c.contract_name, COALESCE(c.cost_category, '建安成本') AS cost_category, c.contract_amount_dynamic,
               p.project_name, p.period_name, p.project_period_code
        FROM contract_payment pay
        JOIN contract_master c ON c.contract_id = pay.contract_id
        JOIN project_period p ON p.project_period_id = pay.project_period_id
        ORDER BY pay.payment_application_id DESC
        '''
    )


def get_payment(database, payment_application_id):
    rows = database.execute_query(
        'SELECT * FROM contract_payment WHERE payment_application_id = ?',
        (payment_application_id,),
    )
    return rows[0] if rows else None


def get_payment_detail(database, payment_application_id):
    rows = database.execute_query(
        '''
        SELECT pay.payment_application_id, pay.contract_id, pay.project_period_id,
               pay.payment_batch_no,
               pay.before_payment_confirmed_output_amount,
               pay.before_payment_paid_amount,
               pay.current_application_amount,
               pay.current_confirmed_output_amount,
               pay.payment_date, pay.payment_method, pay.payment_status,
               pay.file_id, pay.remark, pay.created_at, pay.updated_at,
               c.contract_no, c.contract_name, COALESCE(c.cost_category, '建安成本') AS cost_category,
               c.contract_amount_origin,
               (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS contract_amount_cost_included,
               c.contract_amount_dynamic,
               COALESCE(pay.before_payment_paid_amount, 0)
                   + COALESCE(pay.current_application_amount, 0) AS contract_paid_amount,
               CASE WHEN COALESCE(c.contract_amount_dynamic, 0) > 0
                    THEN 1.0 * COALESCE(pay.before_payment_paid_amount, 0) / c.contract_amount_dynamic
                    ELSE 0 END AS before_payment_paid_ratio,
               CASE WHEN COALESCE(c.contract_amount_dynamic, 0) > 0
                    THEN 1.0 * (COALESCE(pay.before_payment_paid_amount, 0)
                          + COALESCE(pay.current_application_amount, 0)) / c.contract_amount_dynamic
                    ELSE 0 END AS contract_cumulative_paid_ratio,
               COALESCE(pay.before_payment_confirmed_output_amount, 0)
                   + COALESCE(pay.current_confirmed_output_amount, 0)
                   AS contract_output_amount_confirmed,
               p.project_name, p.period_name, p.project_period_code,
               a.file_name AS attachment_name,
               a.file_path AS attachment_path,
               a.uploaded_at AS attachment_uploaded_at
        FROM contract_payment pay
        JOIN contract_master c ON c.contract_id = pay.contract_id
        JOIN project_period p ON p.project_period_id = pay.project_period_id
        LEFT JOIN attachment a ON CAST(a.attachment_id AS TEXT) = pay.file_id
        WHERE pay.payment_application_id = ?
        ''',
        (payment_application_id,),
    )
    if not rows:
        return None
    row = rows[0]
    row['project_period'] = format_project_period(row)
    row['payment_status_label'] = PAYMENT_STATUS_LABELS.get(row.get('payment_status'), '?')
    return row


def validate_payment_values(values):
    contract_id = values.get('contract_id')
    if not contract_id:
        raise ValueError('请选择合同')

    status = PAYMENT_STATUS['已付款']

    payment_date = (values.get('payment_date') or '').strip()
    if payment_date:
        try:
            date.fromisoformat(payment_date)
        except ValueError as exc:
            raise ValueError('付款日期格式应为 YYYY-MM-DD') from exc

    return {
        'contract_id': int(contract_id),
        'current_application_amount': parse_non_negative_amount(
            values.get('current_application_amount'),
            '本条实付款金额',
        ),
        'current_confirmed_output_amount': parse_non_negative_amount(
            values.get('current_confirmed_output_amount'),
            '本条确认产值金额',
        ),
        'payment_date': payment_date,
        'payment_status': status,
        'file_id': values.get('file_id'),
        'remark': (values.get('remark') or '').strip(),
    }


def save_contract_payment(database, values, payment_application_id=None):
    data = validate_payment_values(values)
    contract = get_contract(database, data['contract_id'])
    if not contract:
        raise ValueError('合同不存在')
    project_period_id = contract['project_period_id']

    old_row = None
    if payment_application_id is not None:
        old_rows = database.execute_query(
            'SELECT * FROM contract_payment WHERE payment_application_id = ?',
            (payment_application_id,),
        )
        old_row = old_rows[0] if old_rows else None
        if not old_row:
            raise ValueError('付款记录不存在或已被删除')

    if old_row and old_row['contract_id'] == data['contract_id']:
        auto_values = {
            'payment_batch_no': old_row['payment_batch_no'],
            'before_payment_confirmed_output_amount': old_row['before_payment_confirmed_output_amount'],
            'before_payment_paid_amount': old_row['before_payment_paid_amount'],
        }
    else:
        auto_values = get_new_payment_defaults(database, data['contract_id'])

    params = (
        data['contract_id'],
        project_period_id,
        auto_values['payment_batch_no'],
        auto_values['before_payment_confirmed_output_amount'],
        auto_values['before_payment_paid_amount'],
        data['current_application_amount'],
        data['current_confirmed_output_amount'],
        data['payment_date'],
        '',
        data['payment_status'],
        data['file_id'],
        data['remark'],
    )
    if payment_application_id is None:
        payment_application_id = database.execute_write(
            '''
            INSERT INTO contract_payment (
                contract_id, project_period_id, payment_batch_no,
                before_payment_confirmed_output_amount, before_payment_paid_amount,
                current_application_amount, current_confirmed_output_amount,
                payment_date, payment_method, payment_status, file_id, remark
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            params,
        )
        database.refresh_contract_rollups(data['contract_id'])
        return payment_application_id

    old_contract_id = old_row['contract_id']
    database.execute_write(
        '''
        UPDATE contract_payment
        SET contract_id = ?, project_period_id = ?, payment_batch_no = ?,
            before_payment_confirmed_output_amount = ?,
            before_payment_paid_amount = ?,
            current_application_amount = ?,
            current_confirmed_output_amount = ?,
            payment_date = ?, payment_method = ?, payment_status = ?,
            file_id = ?, remark = ?, updated_at = CURRENT_TIMESTAMP
        WHERE payment_application_id = ?
        ''',
        params + (payment_application_id,),
    )
    if old_contract_id and old_contract_id != data['contract_id']:
        database.refresh_contract_rollups(old_contract_id)
    database.refresh_contract_rollups(data['contract_id'])
    return payment_application_id


def validate_contract_payment_deletion(database, payment_application_id):
    rows = database.execute_query(
        'SELECT contract_id FROM contract_payment WHERE payment_application_id = ?',
        (payment_application_id,),
    )
    if not rows:
        raise ValueError('付款记录不存在或已被删除')

    contract_id = rows[0]['contract_id']
    latest_rows = database.execute_query(
        'SELECT MAX(payment_application_id) AS payment_application_id FROM contract_payment WHERE contract_id = ?',
        (contract_id,),
    )
    if latest_rows[0]['payment_application_id'] != payment_application_id:
        raise ValueError('仅可删除最后一次的付款记录')
    return contract_id


def delete_contract_payment(database, payment_application_id):
    contract_id = validate_contract_payment_deletion(database, payment_application_id)
    database.execute_write(
        'DELETE FROM contract_payment WHERE payment_application_id = ?',
        (payment_application_id,),
    )
    database.refresh_contract_rollups(contract_id)


def refresh_contract_payment_summary(database, contract_id=None):
    return database.refresh_contract_rollups(contract_id)


def sync_payment_primary_attachment(database, payment_application_id):
    attachments = list_attachments('contract_payment', payment_application_id, database=database)
    file_id = str(attachments[0]['attachment_id']) if attachments else None
    database.execute_write(
        'UPDATE contract_payment SET file_id = ?, updated_at = CURRENT_TIMESTAMP WHERE payment_application_id = ?',
        (file_id, payment_application_id),
    )
    return file_id


class DatePickerDialog:
    """Small built-in calendar popup so the Tkinter view needs no extra package."""

    def __init__(self, parent, initial_value, on_selected):
        self.parent = parent
        self.on_selected = on_selected
        try:
            selected = date.fromisoformat(str(initial_value).strip())
        except ValueError:
            selected = date.today()
        self.year = selected.year
        self.month = selected.month

        self.window = tk.Toplevel(parent)
        self.window.title('选择付款日期')
        self.window.resizable(False, False)
        self.window.transient(parent)
        self.window.grab_set()

        self.content = ttk.Frame(self.window, padding=10)
        self.content.pack(fill=tk.BOTH, expand=True)
        self.render_calendar()

    def render_calendar(self):
        for child in self.content.winfo_children():
            child.destroy()

        header = ttk.Frame(self.content)
        header.grid(row=0, column=0, columnspan=7, sticky=tk.EW, pady=(0, 6))
        ttk.Button(header, text='<', width=3, command=self.show_previous_month).pack(side=tk.LEFT)
        ttk.Label(header, text=f'{self.year}年{self.month}月', anchor=tk.CENTER).pack(
            side=tk.LEFT, fill=tk.X, expand=True
        )
        ttk.Button(header, text='>', width=3, command=self.show_next_month).pack(side=tk.RIGHT)

        for weekday, name in enumerate(('一', '二', '三', '四', '五', '六', '日')):
            ttk.Label(self.content, text=name, anchor=tk.CENTER, width=4).grid(
                row=1, column=weekday, padx=1, pady=1
            )

        first_weekday, days = monthrange(self.year, self.month)
        for day in range(1, days + 1):
            index = first_weekday + day - 1
            row, column = divmod(index, 7)
            ttk.Button(
                self.content,
                text=str(day),
                width=4,
                command=lambda selected_day=day: self.select_day(selected_day),
            ).grid(row=row + 2, column=column, padx=1, pady=1)

    def show_previous_month(self):
        if self.month == 1:
            self.year -= 1
            self.month = 12
        else:
            self.month -= 1
        self.render_calendar()

    def show_next_month(self):
        if self.month == 12:
            self.year += 1
            self.month = 1
        else:
            self.month += 1
        self.render_calendar()

    def select_day(self, selected_day):
        self.on_selected(date(self.year, self.month, selected_day).isoformat())
        self.window.destroy()


class OverLimitConfirmationDialog:
    """Require a short acknowledgement delay before recording an over-limit payment."""

    def __init__(self, parent, message, delay_seconds=5):
        self.confirmed = False
        self.remaining = delay_seconds
        self.window = create_centered_toplevel(parent)
        self.window.title('超额录入警告')
        self.window.transient(parent)
        self.window.grab_set()
        self.window.resizable(False, False)

        main = ttk.Frame(self.window, padding=16)
        main.pack(fill=tk.BOTH, expand=True)
        ttk.Label(main, text='累计金额已超出合同有效动态金额。', foreground='#C62828').pack(anchor=tk.W)
        ttk.Label(main, text=message, justify=tk.LEFT).pack(anchor=tk.W, pady=(8, 10))
        self.countdown_var = tk.StringVar()
        ttk.Label(main, textvariable=self.countdown_var).pack(anchor=tk.W)
        actions = ttk.Frame(main)
        actions.pack(fill=tk.X, pady=(12, 0))
        ttk.Button(actions, text='取消', command=self.window.destroy).pack(side=tk.RIGHT)
        self.confirm_button = ttk.Button(
            actions,
            text='确认超额录入',
            state=tk.DISABLED,
            command=self.confirm,
        )
        self.confirm_button.pack(side=tk.RIGHT, padx=(0, 6))
        self.update_countdown()

    def update_countdown(self):
        if not self.window.winfo_exists():
            return
        if self.remaining > 0:
            self.countdown_var.set(f'请等待 {self.remaining} 秒后确认录入。')
            self.remaining -= 1
            self.window.after(1000, self.update_countdown)
            return
        self.countdown_var.set('请确认是否继续超额录入。')
        self.confirm_button.configure(state=tk.NORMAL)

    def confirm(self):
        self.confirmed = True
        self.window.destroy()

    def show(self):
        self.window.wait_window()
        return self.confirmed


class PaymentEntryDialog:
    def __init__(self, parent, on_saved, payment_application_id=None):
        self.parent = parent
        self.on_saved = on_saved
        self.payment_application_id = payment_application_id
        self.file_path = None
        self.file_id = None
        self.contract_options = get_contract_options(db)

        self.window = create_centered_toplevel(parent)
        self.window.title('修改产值付款' if payment_application_id else '新建产值付款')
        self.window.geometry('1280x720')
        self.window.minsize(1160, 660)
        self.window.transient(parent)
        self.window.grab_set()

        self._setup_ui()
        if payment_application_id:
            self.load_payment(payment_application_id)

    def _setup_ui(self):
        self.configure_entry_styles()
        main = ttk.Frame(self.window, padding=12)
        main.pack(fill=tk.BOTH, expand=True)

        ttk.Label(main, text='搜索合同:').grid(row=0, column=0, sticky=tk.NE, padx=4, pady=4)
        self.contract_selector = SearchableContractSelector(
            main,
            self.contract_options,
            on_selected=self.on_contract_changed,
        )
        self.contract_selector.grid(row=0, column=1, columnspan=3, sticky=tk.EW, padx=4, pady=4)

        self.fields = {}
        field_defs = [
            ('付款批次/期次', 'payment_batch_no', 1, 0),
            ('本期付款前累计已确认产值', 'before_payment_confirmed_output_amount', 1, 1),
            ('本期付款前累计已付款', 'before_payment_paid_amount', 2, 0),
            ('本条实付款金额', 'current_application_amount', 2, 1),
            ('本条确认产值金额', 'current_confirmed_output_amount', 3, 0),
        ]
        for label, key, row, col in field_defs:
            ttk.Label(main, text=f'{label}:').grid(row=row, column=col * 2, sticky=tk.E, padx=4, pady=4)
            entry = ttk.Entry(main, width=24, style=MANUAL_ENTRY_STYLE)
            entry.grid(row=row, column=col * 2 + 1, sticky=tk.EW, padx=4, pady=4)
            self.fields[key] = entry

        for key in (
            'payment_batch_no',
            'before_payment_confirmed_output_amount',
            'before_payment_paid_amount',
        ):
            self.fields[key].configure(state='readonly', style=SYSTEM_ENTRY_STYLE)
        for key in ('current_application_amount', 'current_confirmed_output_amount'):
            self.fields[key].configure(justify=tk.RIGHT)
            self.fields[key].bind(
                '<FocusOut>',
                lambda _event, field_key=key: self.format_editable_amount(field_key),
            )

        ttk.Label(main, text='付款日期:').grid(row=3, column=2, sticky=tk.E, padx=4, pady=4)
        date_frame = ttk.Frame(main)
        date_frame.grid(row=3, column=3, sticky=tk.EW, padx=4, pady=4)
        self.fields['payment_date'] = ttk.Entry(date_frame, width=24, style=MANUAL_ENTRY_STYLE)
        self.fields['payment_date'].pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.fields['payment_date'].insert(0, date.today().isoformat())
        ttk.Button(date_frame, text='选择日期', command=self.open_date_picker).pack(side=tk.LEFT, padx=(6, 0))

        ttk.Label(main, text='付款说明:').grid(row=4, column=0, sticky=tk.NE, padx=4, pady=4)
        self.remark_text = tk.Text(main, height=4, wrap=tk.WORD, background='#EAF3FF')
        self.remark_text.grid(row=4, column=1, columnspan=3, sticky=tk.EW, padx=4, pady=4)

        file_frame = ttk.Frame(main)
        file_frame.grid(row=5, column=0, columnspan=4, sticky=tk.EW, pady=(8, 0))
        self.file_label = ttk.Label(file_frame, text='未选择附件')
        self.file_label.pack(side=tk.LEFT)
        ttk.Button(file_frame, text='选择附件', command=self.browse_file).pack(side=tk.LEFT, padx=8)

        button_frame = ttk.Frame(main)
        button_frame.grid(row=6, column=0, columnspan=4, sticky=tk.E, pady=(14, 0))
        ttk.Button(button_frame, text='取消', command=self.window.destroy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(button_frame, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=4)

        main.columnconfigure(1, weight=1)
        main.columnconfigure(3, weight=1)

    @staticmethod
    def configure_entry_styles():
        style = ttk.Style()
        style.configure(SYSTEM_ENTRY_STYLE, fieldbackground='#F2F2F7', bordercolor='#D1D1D6')
        style.map(SYSTEM_ENTRY_STYLE, fieldbackground=[('readonly', '#F2F2F7')])
        style.configure(MANUAL_ENTRY_STYLE, fieldbackground='#EAF3FF', bordercolor='#B8D9FF')
        style.map(
            MANUAL_ENTRY_STYLE,
            fieldbackground=[('readonly', '#EAF3FF'), ('focus', '#FFFFFF')],
        )

    def on_contract_changed(self, contract_id=None):
        contract_id = contract_id or self.contract_selector.get_selected_id()
        if self.payment_application_id is not None:
            row = get_payment(db, self.payment_application_id)
            if row and row['contract_id'] == contract_id:
                return
        self.refresh_auto_fields()

    def refresh_auto_fields(self):
        contract_id = self.contract_selector.get_selected_id()
        if not contract_id:
            return
        try:
            defaults = get_new_payment_defaults(db, contract_id)
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc), parent=self.window)
            return
        for key, value in defaults.items():
            entry = self.fields[key]
            entry.configure(state=tk.NORMAL)
            entry.delete(0, tk.END)
            entry.insert(0, format_payment_money(value) if 'amount' in key else value)
            entry.configure(state='readonly')

    def format_editable_amount(self, key):
        entry = self.fields[key]
        value = entry.get().strip()
        if not value:
            return
        try:
            amount = parse_non_negative_amount(value, '')
        except ValueError:
            return
        entry.delete(0, tk.END)
        entry.insert(0, format_payment_money(amount))

    def load_payment(self, payment_application_id):
        row = get_payment(db, payment_application_id)
        if not row:
            messagebox.showerror('错误', '付款记录不存在或已被删除', parent=self.window)
            self.window.destroy()
            return
        self.select_contract(row['contract_id'])
        for key, entry in self.fields.items():
            previous_state = str(entry.cget('state'))
            if previous_state == 'readonly':
                entry.configure(state=tk.NORMAL)
            entry.delete(0, tk.END)
            value = row.get(key)
            if key in {
                'before_payment_confirmed_output_amount',
                'before_payment_paid_amount',
                'current_application_amount',
                'current_confirmed_output_amount',
            }:
                value = format_payment_money(value)
            entry.insert(0, '' if value is None else str(value))
            if previous_state == 'readonly':
                entry.configure(state='readonly')
        self.remark_text.delete('1.0', tk.END)
        self.remark_text.insert('1.0', row.get('remark') or '')
        self.file_id = row.get('file_id')
        if self.file_id:
                self.file_label.config(text=f'已选: {self.file_id}')

    def open_date_picker(self):
        DatePickerDialog(self.window, self.fields['payment_date'].get(), self.set_payment_date)

    def set_payment_date(self, selected_date):
        entry = self.fields['payment_date']
        entry.delete(0, tk.END)
        entry.insert(0, selected_date)

    def select_contract(self, contract_id):
        self.contract_selector.select_contract_id(contract_id)

    def browse_file(self):
        path = filedialog.askopenfilename(parent=self.window)
        if path:
            self.file_path = path
            self.file_label.config(text=f'已选: {os.path.basename(path)}')

    def collect_values(self):
        values = {key: entry.get() for key, entry in self.fields.items()}
        values['contract_id'] = self.contract_selector.get_selected_id()
        values['payment_status'] = PAYMENT_STATUS['已付款']
        values['remark'] = self.remark_text.get('1.0', tk.END).strip()
        values['file_id'] = None if self.file_path else self.file_id
        return values

    def confirm_payment_limit(self, data):
        summary = get_contract_payment_limit_summary(
            db,
            data['contract_id'],
            data['current_application_amount'],
            data['current_confirmed_output_amount'],
            self.payment_application_id,
        )
        assessment = evaluate_contract_payment_limit(summary)
        if assessment['over_limit_items']:
            message = format_payment_limit_message(assessment, assessment['over_limit_items'])
            return OverLimitConfirmationDialog(self.window, message).show()
        if assessment['near_limit_items']:
            message = format_payment_limit_message(assessment, assessment['near_limit_items'])
            return messagebox.askokcancel(
                '额度接近提醒',
                f'累计金额已接近合同有效动态金额。\n\n{message}\n\n点击“确定”继续保存。',
                parent=self.window,
            )
        return True

    def on_save(self):
        missing = []
        if not self.contract_selector.get_selected_id():
            missing.append(self.contract_selector)
        for key in ('current_application_amount', 'current_confirmed_output_amount'):
            if not self.fields[key].get().strip():
                missing.append(self.fields[key])
        if missing:
            flash_required_fields(missing)
            return
        try:
            values = self.collect_values()
            data = validate_payment_values(values)
            if not self.confirm_payment_limit(data):
                return
            saved_id = save_contract_payment(db, values, self.payment_application_id)
            if self.file_path:
                attachment = create_attachment_record(
                    self.file_path,
                    related_table='contract_payment',
                    related_id=saved_id,
                    description='产值付款附件',
                )
                self.file_id = str(attachment['attachment_id'])
                db.execute_write(
                    '''
                    UPDATE contract_payment
                    SET file_id = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE payment_application_id = ?
                    ''',
                    (self.file_id, saved_id),
                )
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc), parent=self.window)
            return
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}', parent=self.window)
            return

        self.on_saved(saved_id)
        self.window.destroy()


class ContractPaymentView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.current_attachments = []
        self.checked_payment_ids = set()
        self.detail_vars = {}
        self.detail_warning_labels = {}
        self.detail_warning_tooltips = {}
        self.risk_tooltips = {}
        self.sort_column = 'payment_application_id'
        self.sort_descending = True
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        PaymentEntryDialog.configure_entry_styles()
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        detail_frame = ttk.LabelFrame(main, text='产值付款详情', padding=10)
        detail_frame.pack(fill=tk.X, pady=(0, 10))
        self.build_detail_fields(detail_frame)

        actions = ttk.Frame(main)
        actions.pack(fill=tk.X, pady=(0, 8))
        ttk.Button(actions, text='新建', command=self.open_new_payment).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(actions, text='修改', command=self.open_edit_payment).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=4)
        self.ledger_tools = LedgerToolController(
            self, actions, '产值付款', 'payment_application_id', self.checked_payment_ids, '付款日期', 'payment_date',
            (
                ExportColumn('contract_no', '合同编号'), ExportColumn('contract_name', '合同名称'),
                ExportColumn('project_name', '项目名称'), ExportColumn('period_name', '分期名称'),
                ExportColumn('payment_batch_no', '付款批次'),
                ExportColumn('before_payment_paid_amount', '付款前累计已付款', 'number'),
                ExportColumn('current_application_amount', '本条实付款', 'number'),
                ExportColumn('cumulative_paid_amount', '合同累计已付款', 'number'),
                ExportColumn('before_payment_confirmed_output_amount', '付款前累计确认产值', 'number'),
                ExportColumn('current_confirmed_output_amount', '本条确认产值', 'number'),
                ExportColumn('cumulative_confirmed_output_amount', '合同累计确认产值', 'number'),
                ExportColumn('payment_date', '付款日期', 'date'), ExportColumn('remark', '付款说明'),
                ExportColumn('created_at', '创建时间'), ExportColumn('updated_at', '更新时间'),
            ),
            lambda row: f'{row.get("contract_name")}_{row.get("payment_batch_no")}付款附件',
            'contract_payment', db,
            multi_filters=(('合同名称', 'contract_name', lambda rows: [row.get('contract_name') for row in rows if row.get('contract_name')]),),
        )

        list_frame = ttk.LabelFrame(main, text='产值付款清单', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        self.business_columns = LIST_COLUMNS
        self.columns = ('selected',) + self.business_columns
        self.headers = ('选择',) + LIST_HEADERS
        self.tree = ttk.Treeview(list_frame, columns=self.columns, show='headings', height=12, style='Payment.Treeview')
        for col, header_text in zip(self.columns, self.headers):
            command = '' if col == 'selected' else lambda column=col: self.on_sort(column)
            self.tree.heading(col, text=header_text, command=command)
            self.tree.column(col, width=115, anchor=tk.W, stretch=False)
        style = ttk.Style(self.tree)
        style.configure('Payment.Treeview.Heading', relief='solid', borderwidth=1)
        self.tree.column('payment_application_id', width=60, anchor=tk.CENTER)
        self.tree.column('selected', width=52, minwidth=52, stretch=False, anchor=tk.CENTER)
        self.tree.column('risk_indicator', width=64, anchor=tk.CENTER)
        self.tree.column('contract_name', width=180)
        self.tree.column('project_period', width=180)
        self.tree.column('updated_at', width=150)
        self.tree['displaycolumns'] = tuple(
            column for column in self.columns if column != 'payment_application_id'
        )
        self.tree.tag_configure('over_limit', background='#FDE2E1', foreground='#B42318')
        self.tree.tag_configure('near_limit', background='#FFF0D6', foreground='#9A5B00')

        vertical_scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        vertical_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=vertical_scrollbar.set)
        add_horizontal_scrollbar(list_frame, self.tree)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)
        self.tree.bind('<Button-1>', self.on_payment_checkbox_click, add='+')
        self.tree.bind('<Double-1>', self.on_payment_double_click, add='+')
        self.risk_cell_tooltip = TreeviewCellTooltip(self.tree, 'risk_indicator', self.risk_tooltips)

    def build_detail_fields(self, parent):
        sections = [
            ('基础信息', [
                ('付款批次/期次', 'payment_batch_no'), ('合同名称', 'contract_name'),
                ('合同编号', 'contract_no'), ('签约金额', 'contract_amount_origin'), ('纳入成本金额', 'contract_amount_cost_included'),
                ('合同动态金额', 'contract_amount_dynamic'), ('付款日期', 'payment_date'),
                ('项目分期', 'project_period'), ('成本科目归属', 'cost_category'),
            ]),
            ('双口径金额', [
                ('付款前累计确认产值', 'before_payment_confirmed_output_amount'),
                ('付款前累计已付款', 'before_payment_paid_amount'),
                ('本条实付款', 'current_application_amount'),
                ('本条确认产值', 'current_confirmed_output_amount'),
            ]),
            ('汇总结果', [
                ('合同累计已付款', 'contract_paid_amount'),
                ('付款前累计已付款比例', 'before_payment_paid_ratio'),
                ('合同累计预付款比例', 'contract_cumulative_paid_ratio'),
                ('合同累计确认产值', 'contract_output_amount_confirmed'),
            ]),
            ('记录信息', [
                ('创建时间', 'created_at'), ('更新时间', 'updated_at'),
            ]),
        ]

        row_offset = 0
        for title, fields in sections:
            ttk.Label(parent, text=title).grid(row=row_offset, column=0, sticky=tk.W, pady=(4, 1))
            for index, (label, key) in enumerate(fields):
                row = row_offset + 1 + index // 4
                col = (index % 4) * 2
                ttk.Label(parent, text=f'{label}:').grid(row=row, column=col, sticky=tk.E, padx=4, pady=2)
                value = tk.StringVar(value='')
                self.detail_vars[key] = value
                entry_style = MANUAL_ENTRY_STYLE if key in MANUAL_DETAIL_KEYS else SYSTEM_ENTRY_STYLE
                value_frame = ttk.Frame(parent)
                value_frame.grid(
                    row=row,
                    column=col + 1,
                    sticky=tk.EW,
                    padx=4,
                    pady=2,
                )
                ttk.Entry(
                    value_frame,
                    textvariable=value,
                    state='readonly',
                    width=18,
                    style=entry_style,
                ).pack(side=tk.LEFT, fill=tk.X, expand=True)
                if key in {
                    'current_application_amount',
                    'current_confirmed_output_amount',
                    'contract_paid_amount',
                    'contract_output_amount_confirmed',
                }:
                    warning_label = tk.Label(
                        value_frame,
                        text='',
                        width=3,
                        anchor=tk.CENTER,
                        font=('Segoe UI Symbol', 16, 'bold'),
                        background='#FFFFFF',
                    )
                    warning_label.pack(side=tk.RIGHT, padx=(4, 0))
                    warning_label.pack_forget()
                    self.detail_warning_labels[key] = warning_label
                    self.detail_warning_tooltips[key] = HoverTooltip(warning_label)
            row_offset += 1 + (len(fields) + 3) // 4

        ttk.Label(parent, text='付款说明:').grid(row=row_offset, column=0, sticky=tk.NE, padx=4, pady=3)
        remark_frame = ttk.Frame(parent)
        remark_frame.grid(row=row_offset, column=1, columnspan=7, sticky=tk.EW, padx=4, pady=3)
        self.remark_text = tk.Text(
            remark_frame,
            height=3,
            wrap=tk.WORD,
            relief=tk.SOLID,
            borderwidth=1,
            background='#EAF3FF',
        )
        self.remark_text.pack(side=tk.LEFT, fill=tk.X, expand=True)
        remark_scrollbar = ttk.Scrollbar(remark_frame, orient=tk.VERTICAL, command=self.remark_text.yview)
        remark_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.remark_text.configure(yscrollcommand=remark_scrollbar.set)
        make_text_readonly_selectable(self.remark_text)

        attachment_row = row_offset + 1
        ttk.Label(parent, text='付款附件:').grid(row=attachment_row, column=0, sticky=tk.NW, padx=4, pady=3)
        attachment_frame = ttk.Frame(parent)
        attachment_frame.grid(row=attachment_row, column=1, columnspan=7, sticky=tk.EW, padx=4, pady=3)
        self.attachment_tree = ttk.Treeview(
            attachment_frame,
            columns=('file_name', 'file_type', 'file_size', 'uploaded_at'),
            show='headings',
            height=3,
        )
        for column, header, width in (
            ('file_name', '文件名', 360),
            ('file_type', '格式', 90),
            ('file_size', '大小', 100),
            ('uploaded_at', '上传时间', 155),
        ):
            self.attachment_tree.heading(column, text=header)
            self.attachment_tree.column(column, width=width, stretch=column == 'file_name')
        self.attachment_tree.pack(side=tk.LEFT, fill=tk.X, expand=True)
        attachment_scrollbar = ttk.Scrollbar(
            attachment_frame,
            orient=tk.VERTICAL,
            command=self.attachment_tree.yview,
        )
        attachment_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.attachment_tree.configure(yscrollcommand=attachment_scrollbar.set)
        self.attachment_click_controller = AttachmentClickPreviewController(
            self.attachment_tree, '#1', self.get_attachment_by_item_id, parent=self.parent,
        )

        attachment_actions = ttk.Frame(parent)
        attachment_actions.grid(row=attachment_row + 1, column=1, columnspan=7, sticky=tk.W, padx=4, pady=(0, 4))
        ttk.Label(attachment_actions, text='双击文件名使用默认程序打开').pack(side=tk.LEFT, padx=(0, 12))
        ttk.Button(attachment_actions, text='上传附件', command=self.upload_payment_attachment).pack(side=tk.LEFT, padx=4)
        ttk.Button(attachment_actions, text='下载附件', command=self.download_selected_attachment).pack(side=tk.LEFT, padx=4)
        ttk.Button(attachment_actions, text='删除附件', command=self.delete_selected_attachment).pack(side=tk.LEFT, padx=4)

        for col in (0, 2, 4, 6):
            parent.columnconfigure(col, minsize=95)
        for col in (1, 3, 5, 7):
            parent.columnconfigure(col, weight=1, minsize=130)

    def refresh(self, selected_id=None):
        refresh_contract_payment_summary(db)
        target_id = selected_id if selected_id is not None else self.current_id
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.risk_tooltips.clear()

        rows = self.ledger_tools.prepare_rows(get_payment_rows(db))
        rows = sort_payment_rows(rows, self.sort_column, self.sort_descending)
        for column, header in zip(self.columns, self.headers):
            suffix = ''
            if column == self.sort_column:
                suffix = ' [降]' if self.sort_descending else ' [升]'
            self.tree.heading(column, text=header + suffix)

        selected_item = None
        for row in rows:
            risk_status = get_payment_row_risk_status(row)
            tags = (risk_status,) if risk_status != 'normal' else ()
            checked = '☑' if row['payment_application_id'] in self.checked_payment_ids else '☐'
            item_id = self.tree.insert('', tk.END, values=(checked,) + payment_list_values(row), tags=tags)
            tooltip_text = get_payment_risk_tooltip(row)
            if tooltip_text:
                self.risk_tooltips[item_id] = tooltip_text
            if row['payment_application_id'] == target_id:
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
            self.sort_descending = (
                column in NUMERIC_LIST_COLUMNS
                or column in DATE_LIST_COLUMNS
                or column == 'risk_indicator'
            )
        self.refresh()

    def on_select(self, _event):
        selected = self.tree.selection()
        if not selected:
            return
        self.current_id = int(self.tree.item(selected[0])['values'][1])
        detail = get_payment_detail(db, self.current_id)
        if not detail:
            self.clear_detail()
            return

        for key, variable in self.detail_vars.items():
            value = detail.get(key)
            if key in PAYMENT_AMOUNT_KEYS:
                variable.set(format_payment_money(value))
            elif key in PERCENTAGE_KEYS:
                variable.set(format_percentage(value))
            elif key in DETAIL_AMOUNT_KEYS:
                variable.set(format_money(value))
            else:
                variable.set('' if value is None else str(value))
        self.set_remark(detail.get('remark'))
        self.update_detail_risk_indicators(detail)
        self.load_attachments()

    def on_payment_checkbox_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell' or self.tree.identify_column(event.x) != '#1':
            return
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        payment_id = int(self.tree.item(item_id)['values'][1])
        if payment_id in self.checked_payment_ids:
            self.checked_payment_ids.remove(payment_id)
        else:
            self.checked_payment_ids.add(payment_id)
        self.tree.set(item_id, 'selected', '☑' if payment_id in self.checked_payment_ids else '☐')
        self.ledger_tools.sync_selection_button()
        return 'break'

    def on_payment_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell' or self.tree.identify_column(event.x) == '#1':
            return 'break'
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        self.tree.selection_set(item_id)
        self.tree.focus(item_id)
        self.on_select(None)
        self.open_edit_payment()
        return 'break'

    def set_remark(self, value):
        self.remark_text.configure(state=tk.NORMAL)
        self.remark_text.delete('1.0', tk.END)
        self.remark_text.insert('1.0', value or '')
        self.remark_text.configure(state=tk.NORMAL)

    def update_detail_risk_indicators(self, detail):
        assessment = get_payment_row_risk_assessment(detail)
        items_by_key = {item['key']: item for item in assessment['items']}
        field_risks = {
            'current_application_amount': 'cumulative_paid_amount',
            'contract_paid_amount': 'cumulative_paid_amount',
            'current_confirmed_output_amount': 'cumulative_confirmed_output_amount',
            'contract_output_amount_confirmed': 'cumulative_confirmed_output_amount',
        }
        for field_key, risk_key in field_risks.items():
            label = self.detail_warning_labels[field_key]
            tooltip = self.detail_warning_tooltips[field_key]
            item = items_by_key[risk_key]
            if item['status'] == 'normal':
                tooltip.set_text('')
                label.pack_forget()
                continue
            color = '#B42318' if item['status'] == 'over_limit' else '#9A5B00'
            label.configure(
                text='!!!' if item['status'] == 'over_limit' else '⚠',
                foreground=color,
            )
            tooltip.set_text(get_payment_risk_tooltip(detail, {risk_key}))
            if not label.winfo_manager():
                label.pack(side=tk.RIGHT, padx=(4, 0))

    def load_attachments(self):
        for item in self.attachment_tree.get_children():
            self.attachment_tree.delete(item)
        self.current_attachments = list_attachments('contract_payment', self.current_id)
        for attachment in self.current_attachments:
            self.attachment_tree.insert(
                '',
                tk.END,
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
        return next((row for row in self.current_attachments if str(row['attachment_id']) == str(selection[0])), None)

    def get_attachment_by_item_id(self, item_id):
        return next((row for row in self.current_attachments if str(row['attachment_id']) == str(item_id)), None)

    def upload_payment_attachment(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条产值付款记录')
            return
        path = filedialog.askopenfilename(parent=self.parent)
        if not path:
            return
        try:
            create_attachment_record(path, 'contract_payment', self.current_id, '产值付款附件')
            sync_payment_primary_attachment(db, self.current_id)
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
            sync_payment_primary_attachment(db, self.current_id)
            self.load_attachments()
        except Exception as exc:
            messagebox.showerror('错误', f'删除附件失败: {exc}')

    def on_attachment_double_click(self, _event):
        selection = self.attachment_tree.selection()
        if not selection:
            return
        attachment_id = str(selection[0])
        attachment = next(
            (row for row in self.current_attachments if str(row['attachment_id']) == attachment_id),
            None,
        )
        if not attachment:
            return
        attachment_path = attachment.get('file_path')
        if not attachment_path or not os.path.isfile(attachment_path):
            messagebox.showerror('错误', f'附件文件不存在：\n{attachment_path or ""}')
            return
        try:
            os.startfile(attachment_path)
        except Exception as exc:
            messagebox.showerror('错误', f'打开附件失败: {exc}')

    def clear_detail(self):
        self.current_id = None
        self.current_attachments = []
        for variable in self.detail_vars.values():
            variable.set('')
        for key, label in self.detail_warning_labels.items():
            self.detail_warning_tooltips[key].set_text('')
            label.pack_forget()
        self.set_remark('')
        for item in self.attachment_tree.get_children():
            self.attachment_tree.delete(item)

    def open_new_payment(self):
        PaymentEntryDialog(self.parent, lambda payment_id: self.refresh(payment_id))

    def open_edit_payment(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条付款记录')
            return
        PaymentEntryDialog(
            self.parent,
            lambda payment_id: self.refresh(payment_id),
            payment_application_id=self.current_id,
        )

    def on_delete(self):
        selected_ids = set(self.checked_payment_ids)
        if not selected_ids and self.current_id:
            selected_ids = {self.current_id}
        if not selected_ids:
            messagebox.showwarning('提示', '请先选择一条付款记录')
            return
        try:
            for payment_id in selected_ids:
                validate_contract_payment_deletion(db, payment_id)
        except ValueError as exc:
            messagebox.showwarning('提示', f'{exc}\n\n本次批量删除未执行。')
            return
        if not confirm_batch_delete(self.parent, '产值付款', len(selected_ids)):
            return
        try:
            for payment_id in selected_ids:
                delete_contract_payment(db, payment_id)
        except ValueError as exc:
            messagebox.showwarning('提示', str(exc))
            return
        except sqlite3.IntegrityError as exc:
            messagebox.showerror('错误', f'删除失败: {exc}')
            return
        self.checked_payment_ids.difference_update(selected_ids)
        self.refresh()
        messagebox.showinfo('成功', f'已删除 {len(selected_ids)} 条产值付款记录')
