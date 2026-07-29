"""Shared spreadsheet import flow for ledger views."""

import csv
import os
import re
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from src.views.dialog_positioning import create_centered_toplevel


UNMAPPED = '（不导入）'


def _text(value):
    return '' if value is None else str(value).strip()


def normalize_project_period_label(value):
    """Remove source-system visual markers without guessing multi-project ownership."""
    text = _text(value).replace('　', ' ')
    return re.sub(r'\*+$', '', text).strip()


def project_period_match_key(value):
    """Compare source project/period labels despite visual separators such as '-' or '/'."""
    return re.sub(r'[\s/\\\-]', '', normalize_project_period_label(value))


def project_names_in_source_label(value, project_names):
    """Return distinct system project names found in source order."""
    source_key = project_period_match_key(value)
    matches = []
    seen = set()
    for project_name in project_names:
        name = _text(project_name)
        key = project_period_match_key(name)
        position = source_key.find(key) if key else -1
        if position >= 0 and name not in seen:
            matches.append((position, name))
            seen.add(name)
    return [name for _, name in sorted(matches)]


def source_project_names(value):
    """Extract project names from semicolon-separated source project/period pairs."""
    names = []
    seen = set()
    for segment in re.split(r'[;；\r\n]+', _text(value)):
        segment = segment.strip()
        if not segment:
            continue
        project_name = re.split(r'\s*[-－]\s*', segment, maxsplit=1)[0].strip().rstrip('*').strip()
        if project_name and project_name not in seen:
            names.append(project_name)
            seen.add(project_name)
    return names


def source_project_period_count(value):
    """Count non-empty source project/period pairs before project names are de-duplicated."""
    return sum(1 for segment in re.split(r'[;；\r\n]+', _text(value)) if segment.strip())


class _HtmlTableParser(HTMLParser):
    """Extract rows from HTML exports that are commonly saved with an .xls suffix."""

    def __init__(self):
        super().__init__()
        self.rows = []
        self._row = None
        self._cell = None

    def handle_starttag(self, tag, attrs):
        if tag == 'tr':
            self._row = []
        elif tag in ('td', 'th') and self._row is not None:
            self._cell = []
        elif tag == 'br' and self._cell is not None:
            self._cell.append(' ')

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)

    def handle_endtag(self, tag):
        if tag in ('td', 'th') and self._cell is not None and self._row is not None:
            self._row.append(''.join(self._cell).strip())
            self._cell = None
        elif tag == 'tr' and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None


def _read_html_table(path):
    for encoding in ('utf-8-sig', 'gbk', 'utf-8'):
        try:
            with open(path, 'r', encoding=encoding) as source:
                content = source.read()
            break
        except UnicodeDecodeError:
            content = None
    if content is None:
        raise ValueError('HTML 表格编码无法识别')
    parser = _HtmlTableParser()
    parser.feed(content)
    rows = [row for row in parser.rows if any(_text(value) for value in row)]
    if not rows:
        raise ValueError('HTML 表格中未找到可导入的数据')
    # Nested layout tables can produce short decorative rows; the widest table is the data table.
    width = max(len(row) for row in rows)
    data_rows = [row for row in rows if len(row) >= width]
    return [row[:width] for row in data_rows]


def read_ledger_file(path):
    extension = os.path.splitext(path)[1].lower()
    if extension == '.csv':
        for encoding in ('utf-8-sig', 'gbk', 'utf-8'):
            try:
                with open(path, 'r', encoding=encoding, newline='') as source:
                    rows = list(csv.reader(source))
                break
            except UnicodeDecodeError:
                rows = None
        if rows is None:
            raise ValueError('CSV 编码无法识别，请保存为 UTF-8 或 GBK 后重试')
    elif extension == '.xlsx':
        workbook = load_workbook(path, read_only=True, data_only=True)
        sheet = workbook.active
        rows = [list(row) for row in sheet.iter_rows(values_only=True)]
        workbook.close()
    elif extension == '.xls':
        with open(path, 'rb') as source:
            signature = source.read(512).lstrip(b'\xef\xbb\xbf\x00\t\r\n ')
        if signature.lower().startswith((b'<html', b'<!doctype html')):
            rows = _read_html_table(path)
        else:
            try:
                import xlrd
            except ImportError as exc:
                raise ValueError('读取 .xls 需要 xlrd 依赖，请安装依赖后重试，或另存为 .xlsx') from exc
            workbook = xlrd.open_workbook(path)
            sheet = workbook.sheet_by_index(0)
            rows = [sheet.row_values(index) for index in range(sheet.nrows)]
    else:
        raise ValueError('仅支持 .xlsx、.xls、.csv 文件')
    if not rows:
        raise ValueError('导入文件为空')
    headers = [_text(value) or f'未命名列{index + 1}' for index, value in enumerate(rows[0])]
    return headers, rows[1:]


def normalize_date(value):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float)) and value > 20000:
        return (date(1899, 12, 30) + timedelta(days=float(value))).isoformat()
    text = _text(value)
    if not text:
        return ''
    candidate = text.replace('年', '-').replace('月', '-').replace('日', '')
    candidate = re.sub(r'[./]', '-', candidate)
    for pattern in ('%Y-%m-%d', '%Y%m%d'):
        try:
            return datetime.strptime(candidate, pattern).date().isoformat()
        except ValueError:
            pass
    raise ValueError('日期应为 YYYY-MM-DD，例如 2022-01-03')


def normalize_amount(value, allow_negative=False):
    text = _text(value).replace(',', '').replace('￥', '').replace('¥', '').replace('元', '')
    if not text:
        return ''
    multiplier = 10000 if '万' in text else 1
    text = text.replace('万', '').strip()
    try:
        amount = float(text) * multiplier
    except ValueError as exc:
        raise ValueError('金额应为数字，例如 1234.56') from exc
    if not allow_negative and amount < 0:
        raise ValueError('金额不能为负数')
    return f'{amount:.2f}'


def normalize_boolean(value):
    text = _text(value).lower()
    if text in ('', '否', 'n', 'no', '0', 'false'):
        return '0'
    if text in ('是', 'y', 'yes', '1', 'true'):
        return '1'
    raise ValueError('应填写“是”或“否”')


def write_unimported_contract_report(source_path, headers, skipped_rows):
    """Write source rows that did not reach contract_master for reconciliation."""
    if not skipped_rows:
        return ''
    directory = os.path.dirname(source_path)
    stem = os.path.splitext(os.path.basename(source_path))[0]
    output_path = os.path.join(directory, f'{stem}_未导入合同.xlsx')
    if os.path.exists(output_path):
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        output_path = os.path.join(directory, f'{stem}_未导入合同_{timestamp}.xlsx')
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = '未导入合同'
    output_headers = list(headers) + ['源文件行号', '未导入原因']
    sheet.append(output_headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color='FFFFFF')
        cell.fill = PatternFill('solid', fgColor='B42318')
    for row_number, row, reason in skipped_rows:
        sheet.append([_text(row[index]) if index < len(row) else '' for index in range(len(headers))] + [row_number, reason])
    sheet.freeze_panes = 'A2'
    for column in sheet.columns:
        letter = column[0].column_letter
        width = min(42, max(12, max(len(_text(cell.value)) for cell in column) + 2))
        sheet.column_dimensions[letter].width = width
    workbook.save(output_path)
    return output_path


def normalize_mapped_row(headers, row, mapping, fields):
    source = {header: row[index] if index < len(row) else '' for index, header in enumerate(headers)}
    values, errors = {}, []
    for field in fields:
        key = field['key']
        header = mapping.get(key, UNMAPPED)
        raw = '' if header == UNMAPPED else source.get(header, '')
        try:
            kind = field.get('kind', 'text')
            if kind == 'date':
                value = normalize_date(raw)
            elif kind == 'amount':
                value = normalize_amount(raw, field.get('allow_negative', False))
            elif kind == 'boolean':
                value = normalize_boolean(raw)
            else:
                value = _text(raw)
            if field.get('required') and not value:
                errors.append(f"缺少必填字段：{field['label']}")
            values[key] = value
        except ValueError as exc:
            errors.append(f"{field['label']}：{exc}")
            values[key] = _text(raw)
    return values, errors


class LedgerImportDialog:
    """Map a spreadsheet then give the owning view normalized records to persist."""

    def __init__(self, parent, title, fields, on_import):
        self.parent = parent
        self.title = title
        self.fields = fields
        self.on_import = on_import
        self.path = ''
        self.headers = []
        self.rows = []
        self.mapping_vars = {}
        self.window = create_centered_toplevel(parent)
        self.window.title(f'{title} - 台账导入')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        screen_width = self.window.winfo_screenwidth()
        screen_height = self.window.winfo_screenheight()
        width = min(max(1120, int(screen_width * 0.88)), screen_width - 80)
        height = min(max(720, int(screen_height * 0.84)), screen_height - 100)
        x = max(20, (screen_width - width) // 2)
        y = max(20, (screen_height - height) // 2)
        self.window.geometry(f'{width}x{height}+{x}+{y}')
        self.window.minsize(820, 520)
        body = ttk.Frame(self.window, padding=12)
        body.pack(fill=tk.BOTH, expand=True)
        if title == '合同台账':
            notice = ttk.LabelFrame(body, text='导入说明', padding=(10, 6))
            notice.pack(fill=tk.X, pady=(0, 8))
            ttk.Label(
                notice,
                text=(
                    '合同名称包含“补充合同”或“补充协议”的记录会在本次台账导入中批量跳过。'
                    '如需独立执行的补充合同，请单独录入系统。'
                ),
                foreground='#9A6700', wraplength=max(760, width - 100), justify=tk.LEFT,
            ).pack(anchor=tk.W)
        top = ttk.Frame(body)
        top.pack(fill=tk.X)
        self.path_var = tk.StringVar(value='请选择 Excel 或 CSV 文件')
        ttk.Label(top, textvariable=self.path_var).pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Button(top, text='选择文件', command=self.choose_file).pack(side=tk.RIGHT)
        self.mapping_frame = ttk.LabelFrame(body, text='表头映射', padding=8)
        self.mapping_frame.pack(fill=tk.X, pady=(10, 8))
        preview_frame = ttk.Frame(body)
        preview_frame.pack(fill=tk.BOTH, expand=True)
        self.preview = ttk.Treeview(preview_frame, show='headings', height=13)
        self.preview.grid(row=0, column=0, sticky=tk.NSEW)
        self.preview_vertical_scrollbar = ttk.Scrollbar(preview_frame, orient=tk.VERTICAL, command=self.preview.yview)
        self.preview_vertical_scrollbar.grid(row=0, column=1, sticky=tk.NS)
        self.preview_horizontal_scrollbar = ttk.Scrollbar(preview_frame, orient=tk.HORIZONTAL, command=self.preview.xview)
        self.preview_horizontal_scrollbar.grid(row=1, column=0, sticky=tk.EW)
        self.preview.configure(
            yscrollcommand=self.preview_vertical_scrollbar.set,
            xscrollcommand=self.preview_horizontal_scrollbar.set,
        )
        preview_frame.rowconfigure(0, weight=1)
        preview_frame.columnconfigure(0, weight=1)
        actions = ttk.Frame(body)
        actions.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(actions, text='取消', command=self.window.destroy).pack(side=tk.RIGHT)
        self.import_button = ttk.Button(actions, text='确认映射并导入', command=self.import_rows, state=tk.DISABLED)
        self.import_button.pack(side=tk.RIGHT, padx=(0, 6))

    def choose_file(self):
        path = filedialog.askopenfilename(
            parent=self.window,
            filetypes=[('表格文件', '*.xlsx *.xls *.csv'), ('Excel', '*.xlsx *.xls'), ('CSV', '*.csv')],
        )
        if not path:
            return
        try:
            self.headers, self.rows = read_ledger_file(path)
        except Exception as exc:
            messagebox.showerror('导入失败', str(exc), parent=self.window)
            return
        self.path = path
        self.path_var.set(f'{os.path.basename(path)}，共 {len(self.rows)} 行')
        self.build_mapping()
        self.build_preview()
        self.import_button.configure(state=tk.NORMAL)

    def build_mapping(self):
        for child in self.mapping_frame.winfo_children():
            child.destroy()
        self.mapping_vars.clear()
        source_options = (UNMAPPED,) + tuple(self.headers)
        for index, field in enumerate(self.fields):
            row, column = divmod(index, 3)
            label = field['label'] + (' *' if field.get('required') else '')
            ttk.Label(self.mapping_frame, text=label).grid(row=row, column=column * 2, sticky=tk.W, padx=(0, 4), pady=3)
            variable = tk.StringVar(value=self.default_header(field))
            combo = ttk.Combobox(self.mapping_frame, textvariable=variable, values=source_options, state='readonly', width=18)
            if field.get('disabled'):
                variable.set(UNMAPPED)
                combo.configure(state='disabled')
            combo.grid(row=row, column=column * 2 + 1, sticky=tk.EW, padx=(0, 10), pady=3)
            self.mapping_vars[field['key']] = variable
        # Only value columns expand.  Keeping label columns fixed makes each
        # field name sit directly beside its mapping control on wide screens.
        for column in range(6):
            self.mapping_frame.columnconfigure(column, weight=1 if column % 2 else 0)

    def default_header(self, field):
        candidates = {field['label'], field['key'], *field.get('aliases', ())}
        normalized = {re.sub(r'[\s_（）()]', '', candidate).lower() for candidate in candidates}
        for header in self.headers:
            if re.sub(r'[\s_（）()]', '', header).lower() in normalized:
                return header
        return UNMAPPED

    def build_preview(self):
        self.preview.delete(*self.preview.get_children())
        columns = tuple(f'c{index}' for index in range(len(self.headers)))
        self.preview.configure(columns=columns)
        for column, header in zip(columns, self.headers):
            self.preview.heading(column, text=header)
            self.preview.column(column, width=150, stretch=False)
        for row in self.rows[:200]:
            self.preview.insert('', tk.END, values=[_text(value) for value in row])

    def import_rows(self):
        mapping = {key: variable.get() for key, variable in self.mapping_vars.items()}
        mapping['_source_path'] = self.path
        try:
            result = self.on_import(self.headers, self.rows, mapping)
        except Exception as exc:
            messagebox.showerror('导入失败', str(exc), parent=self.window)
            return
        messagebox.showinfo('台账导入完成', result, parent=self.window)
        self.window.destroy()
