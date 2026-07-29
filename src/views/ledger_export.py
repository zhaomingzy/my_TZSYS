"""Shared filtering and Excel/attachment export helpers for ledger views."""

import os
import re
import shutil
import unicodedata
import tkinter as tk
from dataclasses import dataclass
from datetime import date, datetime
from tkinter import filedialog, messagebox, ttk

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from src.models.attachment_manager import list_attachments
from src.services.app_settings import load_app_settings
from src.views.date_picker import DatePickerEntry
from src.views.dialog_positioning import create_centered_toplevel
from src.views.ui_theme import TickCheckbutton


INVALID_PATH_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


@dataclass(frozen=True)
class ExportColumn:
    key: str
    header: str
    kind: str = 'text'


def sanitize_path_name(value, fallback='未命名'):
    text = INVALID_PATH_CHARS.sub('_', str(value or '')).strip().rstrip('. ')
    return text[:120] or fallback


def filter_ledger_rows(rows, filters, date_key, extra_keys=(), multi_keys=()):
    project = str(filters.get('project_name') or '').strip()
    period = str(filters.get('period_name') or '').strip()
    date_from = str(filters.get('date_from') or '').strip()
    date_to = str(filters.get('date_to') or '').strip()
    result = []
    for row in rows:
        if project and str(row.get('project_name') or '') != project:
            continue
        if period and str(row.get('period_name') or '') != period:
            continue
        row_date = str(row.get(date_key) or '')[:10]
        if date_from and (not row_date or row_date < date_from):
            continue
        if date_to and (not row_date or row_date > date_to):
            continue
        if any(filters.get(key) and str(row.get(key) or '') != str(filters[key]) for key in extra_keys):
            continue
        if any(filters.get(key) and str(row.get(key) or '') not in {str(v) for v in filters[key]} for key in multi_keys):
            continue
        result.append(row)
    return result


class LedgerFilterDialog:
    def __init__(self, parent, rows, date_label, date_key, on_apply, initial=None,
                 extra_filters=(), multi_filters=()):
        self.rows = list(rows)
        self.date_key = date_key
        self.on_apply = on_apply
        self.extra_filters = tuple(extra_filters)
        self.multi_filters = tuple(multi_filters)
        self.window = create_centered_toplevel(parent)
        self.window.title('条件筛选')
        if multi_filters:
            self.window.geometry('720x560')
            self.window.minsize(680, 500)
        elif extra_filters:
            # Contract master currently adds three business filters.  Leave enough
            # room for the bottom action bar on high-DPI Windows displays.
            self.window.geometry('740x560')
            self.window.minsize(680, 500)
        else:
            self.window.geometry('620x420')
            self.window.minsize(560, 360)
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        form = ttk.Frame(self.window, padding=14)
        form.pack(fill=tk.BOTH, expand=True)
        initial = dict(initial or {})

        self.project_var = tk.StringVar(value=initial.get('project_name', ''))
        self.period_var = tk.StringVar(value=initial.get('period_name', ''))
        self.date_from_var = tk.StringVar(value=initial.get('date_from', ''))
        self.date_to_var = tk.StringVar(value=initial.get('date_to', ''))
        projects = sorted({str(row.get('project_name') or '') for row in self.rows if row.get('project_name')})
        ttk.Label(form, text='项目名称:').grid(row=0, column=0, sticky=tk.E, padx=4, pady=5)
        self.project_combo = ttk.Combobox(form, textvariable=self.project_var, values=[''] + projects, state='readonly')
        self.project_combo.grid(row=0, column=1, sticky=tk.EW, padx=4, pady=5)
        self.project_combo.bind('<<ComboboxSelected>>', self._refresh_periods)
        ttk.Label(form, text='分期名称:').grid(row=1, column=0, sticky=tk.E, padx=4, pady=5)
        self.period_combo = ttk.Combobox(form, textvariable=self.period_var, state='readonly')
        self.period_combo.grid(row=1, column=1, sticky=tk.EW, padx=4, pady=5)
        ttk.Label(form, text=f'{date_label}起:').grid(row=2, column=0, sticky=tk.E, padx=4, pady=5)
        self.date_from_entry = DatePickerEntry(form, textvariable=self.date_from_var, width=18)
        self.date_from_entry.grid(row=2, column=1, sticky=tk.EW, padx=4, pady=5)
        ttk.Label(form, text=f'{date_label}止:').grid(row=3, column=0, sticky=tk.E, padx=4, pady=5)
        self.date_to_entry = DatePickerEntry(form, textvariable=self.date_to_var, width=18)
        self.date_to_entry.grid(row=3, column=1, sticky=tk.EW, padx=4, pady=5)

        self.extra_vars = {}
        row_index = 4
        for label, key, choices in self.extra_filters:
            variable = tk.StringVar(value=initial.get(key, ''))
            self.extra_vars[key] = variable
            ttk.Label(form, text=f'{label}:').grid(row=row_index, column=0, sticky=tk.E, padx=4, pady=5)
            ttk.Combobox(form, textvariable=variable, values=[''] + list(choices), state='readonly').grid(
                row=row_index, column=1, sticky=tk.EW, padx=4, pady=5)
            row_index += 1

        self.multi_vars = {}
        for label, key, choices in self.multi_filters:
            ttk.Label(form, text=f'{label}:').grid(row=row_index, column=0, sticky=tk.NE, padx=4, pady=5)
            list_frame = ttk.Frame(form)
            list_frame.grid(row=row_index, column=1, sticky=tk.NSEW, padx=4, pady=5)
            canvas = tk.Canvas(list_frame, height=210, background='#FFFFFF', highlightthickness=1,
                               highlightbackground='#D1D1D6')
            scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=canvas.yview)
            inner = tk.Frame(canvas, background='#FFFFFF')
            window_id = canvas.create_window((0, 0), window=inner, anchor=tk.NW)
            inner.bind('<Configure>', lambda _event, target=canvas: target.configure(scrollregion=target.bbox('all')))
            canvas.bind('<Configure>', lambda event, target=canvas, item=window_id: target.itemconfigure(item, width=event.width))
            canvas.configure(yscrollcommand=scrollbar.set)
            canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
            scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
            selected = {str(value) for value in initial.get(key, ())}
            variables = {}
            for item in choices:
                variable = tk.BooleanVar(value=str(item) in selected)
                variables[item] = variable
                TickCheckbutton(inner, text=str(item), variable=variable).pack(fill=tk.X, padx=6, pady=2)
            self.multi_vars[key] = variables
            form.rowconfigure(row_index, weight=1)
            row_index += 1

        actions = ttk.Frame(form)
        actions.grid(row=row_index, column=0, columnspan=2, sticky=tk.EW, pady=(14, 0))
        ttk.Button(actions, text='取消', command=self.window.destroy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(actions, text='重置条件', command=self._reset).pack(side=tk.RIGHT, padx=4)
        ttk.Button(actions, text='应用筛选', command=self._apply).pack(side=tk.RIGHT, padx=4)
        form.columnconfigure(1, weight=1)
        self._refresh_periods()

    def _refresh_periods(self, _event=None):
        project = self.project_var.get()
        periods = sorted({str(row.get('period_name') or '') for row in self.rows
                          if row.get('period_name') and (not project or str(row.get('project_name') or '') == project)})
        self.period_combo.configure(values=[''] + periods)
        if self.period_var.get() not in periods:
            self.period_var.set('')

    def _values(self):
        values = {
            'project_name': self.project_var.get(), 'period_name': self.period_var.get(),
            'date_from': self.date_from_var.get().strip(), 'date_to': self.date_to_var.get().strip(),
        }
        values.update({key: variable.get() for key, variable in self.extra_vars.items()})
        for key, variables in self.multi_vars.items():
            values[key] = {item for item, variable in variables.items() if variable.get()}
        return values

    def _apply(self):
        values = self._values()
        for key in ('date_from', 'date_to'):
            if values[key]:
                try:
                    date.fromisoformat(values[key])
                except ValueError:
                    messagebox.showwarning('提示', '日期请使用 YYYY-MM-DD 格式', parent=self.window)
                    return
        self.on_apply(values)
        self.window.destroy()

    def _reset(self):
        self.on_apply({})
        self.window.destroy()


def export_ledger_bundle(parent, module_name, rows, id_key, checked_ids, columns,
                         folder_name, related_table, include_attachments, database):
    selected = [row for row in rows if row.get(id_key) in checked_ids]
    if not selected:
        messagebox.showwarning('提示', '请至少勾选一条清单记录', parent=parent)
        return None
    configured_dir = load_app_settings().get('default_export_dir', '')
    base = configured_dir if configured_dir and os.path.isdir(configured_dir) else filedialog.askdirectory(
        parent=parent, title='选择下载导出路径'
    )
    if not base:
        return None
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    root = os.path.join(base, f'{sanitize_path_name(module_name)}附件下载_{timestamp}')
    os.makedirs(root, exist_ok=False)

    excel_path = os.path.join(root, f'{sanitize_path_name(module_name)}导出表_{timestamp}.xlsx')
    export_rows_to_excel(excel_path, module_name, selected, columns)

    copied = 0
    missing = []
    if include_attachments:
        for row in selected:
            attachments = list_attachments(related_table, row[id_key], database=database)
            valid = [item for item in attachments if item.get('file_path') and os.path.isfile(item['file_path'])]
            missing.extend(item.get('file_name') or str(item.get('attachment_id')) for item in attachments if item not in valid)
            if not valid:
                continue
            record_dir = os.path.join(root, f'{sanitize_path_name(folder_name(row))}_{timestamp}')
            if os.path.exists(record_dir):
                record_dir += f'_{row[id_key]}'
            os.makedirs(record_dir)
            used = set()
            for attachment in valid:
                name = sanitize_path_name(attachment.get('file_name'), f'附件_{attachment["attachment_id"]}')
                stem, suffix = os.path.splitext(name)
                candidate = name
                counter = 2
                while candidate.casefold() in used or os.path.exists(os.path.join(record_dir, candidate)):
                    candidate = f'{stem}_{counter}{suffix}'
                    counter += 1
                used.add(candidate.casefold())
                shutil.copy2(attachment['file_path'], os.path.join(record_dir, candidate))
                copied += 1
    return {'root': root, 'row_count': len(selected), 'attachment_count': copied, 'missing': missing}


def export_rows_to_excel(file_path, module_name, rows, columns):
    """Write rows to a formatted Excel workbook shared by ledger exports."""
    rows = list(rows or [])
    columns = tuple(columns or [])
    if not columns:
        raise ValueError('请至少选择一个导出字段')

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = sanitize_path_name(module_name, '导出')[:31]
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(columns))
    title = sheet.cell(1, 1, f'{module_name}导出表')
    title.font = Font(name='Microsoft YaHei', size=16, bold=True, color='FFFFFF')
    title.fill = PatternFill('solid', fgColor='1F4E78')
    title.alignment = Alignment(horizontal='center', vertical='center')
    sheet.row_dimensions[1].height = 28
    header_fill = PatternFill('solid', fgColor='D9EAF7')
    thin = Side(style='thin', color='B7C9D6')
    for index, column in enumerate(columns, 1):
        cell = sheet.cell(2, index, column.header)
        cell.font = Font(name='Microsoft YaHei', bold=True, color='17365D')
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal='center', vertical='center', wrap_text=True)
        cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
    for row_index, row in enumerate(rows, 3):
        fill = PatternFill('solid', fgColor='F5F9FC') if row_index % 2 else PatternFill(fill_type=None)
        for column_index, column in enumerate(columns, 1):
            value = row.get(column.key)
            if column.kind == 'date' and value:
                try:
                    value = datetime.fromisoformat(str(value)[:10]).date()
                except ValueError:
                    pass
            elif column.kind == 'number' and value not in (None, ''):
                try:
                    value = float(str(value).replace(',', '').replace('¥', '').replace('￥', ''))
                except ValueError:
                    pass
            cell = sheet.cell(row_index, column_index, value)
            cell.fill = fill
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
            cell.alignment = Alignment(
                horizontal='right' if column.kind == 'number' else None,
                vertical='top',
                wrap_text=column.kind != 'number',
            )
            if column.kind == 'number' and isinstance(value, (int, float)):
                cell.number_format = '¥#,##0.00'
            elif column.kind == 'date' and isinstance(value, date):
                cell.number_format = 'yyyy-mm-dd'
    sheet.freeze_panes = 'A3'
    sheet.auto_filter.ref = f'A2:{get_column_letter(len(columns))}{max(2, len(rows) + 2)}'
    sheet.sheet_view.showGridLines = False
    sheet.page_setup.orientation = 'landscape'
    sheet.page_setup.fitToWidth = 1
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    # Keep layout sizing as the final formatting step, after all values and styles exist.
    _finalize_export_dimensions(sheet, columns, len(rows))
    workbook.save(file_path)
    return len(rows)


def _display_width(value):
    """Estimate Excel display width, treating full-width characters as two cells."""
    text = '' if value is None else str(value)
    return sum(2 if unicodedata.east_asian_width(char) in ('F', 'W') else 1 for char in text)


def _wrapped_line_count(value, available_width):
    """Return the number of visual lines needed after Excel text wrapping."""
    available_width = max(1, int(available_width))
    lines = ('' if value is None else str(value)).splitlines() or ['']
    return max(1, sum(max(1, (_display_width(line) + available_width - 1) // available_width) for line in lines))


def _finalize_export_dimensions(sheet, columns, data_row_count):
    """Run final column and row sizing after all worksheet formatting is complete."""
    for column_index, column in enumerate(columns, 1):
        is_number = column.kind == 'number'
        min_width = 18 if is_number else 8
        max_width = 32 if is_number else 75
        horizontal_padding = 3 if is_number else 2
        widest_value = max(
            _display_width(_cell_display_value(sheet.cell(row_index, column_index), column))
            for row_index in range(2, data_row_count + 3)
        )
        sheet.column_dimensions[get_column_letter(column_index)].width = min(
            max_width,
            max(min_width, widest_value + horizontal_padding),
        )

    for row_index in range(2, data_row_count + 3):
        line_count = max(
            _wrapped_line_count(
                sheet.cell(row_index, column_index).value,
                sheet.column_dimensions[get_column_letter(column_index)].width - 4,
            )
            for column_index in range(1, len(columns) + 1)
        )
        sheet.row_dimensions[row_index].height = max(22, 8 + line_count * 20)


def _cell_display_value(cell, column):
    """Return the visible Excel text used when sizing a column."""
    value = cell.value
    if column.kind == 'number' and isinstance(value, (int, float)):
        return f'¥{value:,.2f}'
    return value


def confirm_batch_delete(parent, module_name, count):
    first = messagebox.askyesno(
        '批量删除确认',
        f'即将删除 {count} 条{module_name}记录。\n\n此操作不可恢复，是否继续？',
        parent=parent,
        icon='warning',
    )
    if not first:
        return False
    return messagebox.askyesno(
        '再次确认删除',
        f'请再次确认：永久删除已勾选的 {count} 条{module_name}记录？',
        parent=parent,
        icon='warning',
    )


class LedgerToolController:
    """Bind shared filter/export behavior to an existing ledger view."""

    def __init__(self, view, actions, module_name, id_key, checked_ids, date_label, date_key,
                 columns, folder_name, related_table, database, extra_filters=(), multi_filters=()):
        self.view = view
        self.module_name = module_name
        self.id_key = id_key
        self.checked_ids = checked_ids
        self.date_label = date_label
        self.date_key = date_key
        self.columns = tuple(columns)
        self.folder_name = folder_name
        self.related_table = related_table
        self.database = database
        self.extra_filters = tuple(extra_filters)
        self.multi_filters = tuple(multi_filters)
        self.filters = {}
        self.raw_rows = []
        self.filtered_rows = []
        self.reset_checks = True
        self.include_attachments = tk.BooleanVar(value=True)
        ttk.Button(actions, text='条件筛选', command=self.open_filter).pack(side=tk.LEFT, padx=4)
        self.select_all_button = ttk.Button(actions, text='全选', command=self.toggle_all)
        self.select_all_button.pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='一键下载导出', command=self.export).pack(side=tk.LEFT, padx=4)
        TickCheckbutton(actions, text='附件一并打包下载', variable=self.include_attachments).pack(side=tk.LEFT, padx=8)

    def prepare_rows(self, rows):
        self.raw_rows = list(rows)
        extra_keys = tuple(key for _label, key, _choices in self._resolved_extra_filters())
        multi_keys = tuple(key for _label, key, _choices in self._resolved_multi_filters())
        self.filtered_rows = filter_ledger_rows(
            self.raw_rows, self.filters, self.date_key, extra_keys=extra_keys, multi_keys=multi_keys,
        )
        visible_ids = {row[self.id_key] for row in self.filtered_rows}
        if self.reset_checks:
            self.checked_ids.clear()
            self.reset_checks = False
        else:
            self.checked_ids.intersection_update(visible_ids)
        self.sync_selection_button()
        return self.filtered_rows

    def sync_selection_button(self):
        visible_ids = {row[self.id_key] for row in self.filtered_rows}
        all_selected = bool(visible_ids) and visible_ids.issubset(self.checked_ids)
        self.select_all_button.configure(text='取消全选' if all_selected else '全选')

    def toggle_all(self):
        visible_ids = {row[self.id_key] for row in self.filtered_rows}
        if visible_ids and visible_ids.issubset(self.checked_ids):
            self.checked_ids.difference_update(visible_ids)
        else:
            self.checked_ids.update(visible_ids)
        self.sync_selection_button()
        self.view.refresh()

    def _resolved_multi_filters(self):
        resolved = []
        for label, key, choices in self.multi_filters:
            values = choices(self.raw_rows) if callable(choices) else choices
            resolved.append((label, key, sorted(set(values))))
        return resolved

    def _resolved_extra_filters(self):
        resolved = []
        for label, key, choices in self.extra_filters:
            values = choices(self.raw_rows) if callable(choices) else choices
            resolved.append((label, key, sorted(set(values))))
        return resolved

    def open_filter(self):
        LedgerFilterDialog(
            self.view.parent,
            self.raw_rows,
            self.date_label,
            self.date_key,
            self.apply_filters,
            initial=self.filters,
            extra_filters=self._resolved_extra_filters(),
            multi_filters=self._resolved_multi_filters(),
        )

    def apply_filters(self, filters):
        self.filters = dict(filters)
        self.reset_checks = True
        self.view.refresh()

    def export(self):
        try:
            result = export_ledger_bundle(
                self.view.parent,
                self.module_name,
                self.filtered_rows,
                self.id_key,
                self.checked_ids,
                self.columns,
                self.folder_name,
                self.related_table,
                self.include_attachments.get(),
                self.database,
            )
        except Exception as exc:
            messagebox.showerror('导出失败', f'下载导出失败：{exc}', parent=self.view.parent)
            return
        if not result:
            return
        message = (
            f'已导出 {result["row_count"]} 条记录和 {result["attachment_count"]} 个附件。'
            f'\n\n保存位置：\n{result["root"]}'
        )
        if result['missing']:
            message += f'\n\n有 {len(result["missing"])} 个附件源文件缺失，已跳过。'
        self.checked_ids.clear()
        self.sync_selection_button()
        self.view.refresh()
        messagebox.showinfo('下载导出完成', message, parent=self.view.parent)
