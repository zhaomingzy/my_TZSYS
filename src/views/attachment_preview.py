import glob
import os
import shutil
import tempfile
import tkinter as tk
from tkinter import messagebox, ttk

from docx import Document
from openpyxl import load_workbook
from PIL import Image, ImageTk

from src.models.contract_recognizer import find_executable, get_pdf_page_count, render_pdf_pages
from src.views.dialog_positioning import create_centered_toplevel


EXCEL_PREVIEW_MAX_ROWS = 500
EXCEL_PREVIEW_MAX_COLUMNS = 50
# Windows double-click time is capped at 500ms.  Keep the delayed preview past
# that window so a double-click can always cancel its preceding single-click.
ATTACHMENT_CLICK_DELAY_MS = 600
_OPEN_PREVIEW_DIALOGS = {}


def normalize_preview_path(file_path):
    return os.path.normcase(os.path.abspath(str(file_path or '')))


def mousewheel_scroll_units(delta):
    """Translate Windows wheel deltas into Tk scroll units."""
    if not delta:
        return 0
    return -max(1, abs(int(delta)) // 120) if delta > 0 else max(1, abs(int(delta)) // 120)


def bind_preview_mousewheel(widget, vertical_scroll, horizontal_scroll=None):
    """Use wheel for vertical movement and Shift+wheel for horizontal movement."""
    def on_vertical(event):
        units = mousewheel_scroll_units(event.delta)
        if units:
            vertical_scroll(units, 'units')
        return 'break'

    def on_horizontal(event):
        if horizontal_scroll is None:
            return 'break'
        units = mousewheel_scroll_units(event.delta)
        if units:
            horizontal_scroll(units, 'units')
        return 'break'

    widget.bind('<MouseWheel>', on_vertical, add='+')
    widget.bind('<Shift-MouseWheel>', on_horizontal, add='+')


def open_attachment_with_default_application(file_path, opener=None):
    if not file_path or not os.path.isfile(file_path):
        raise FileNotFoundError(file_path or '')
    (opener or os.startfile)(file_path)


def open_attachment_preview_dialog(parent, file_path):
    if not file_path or not os.path.isfile(file_path):
        raise FileNotFoundError(file_path or '')
    registry_key = normalize_preview_path(file_path)
    existing = _OPEN_PREVIEW_DIALOGS.get(registry_key)
    if existing and existing.exists():
        existing.focus()
        return existing
    dialog = AttachmentPreviewDialog(parent, file_path)
    _OPEN_PREVIEW_DIALOGS[registry_key] = dialog
    return dialog


def close_attachment_preview_dialog(file_path):
    registry_key = normalize_preview_path(file_path)
    existing = _OPEN_PREVIEW_DIALOGS.get(registry_key)
    if existing and existing.exists():
        existing.close()
        return True
    _OPEN_PREVIEW_DIALOGS.pop(registry_key, None)
    return False


class AttachmentClickPreviewController:
    """Open an attachment from a list only when its filename is double-clicked."""

    def __init__(self, tree, filename_column, attachment_provider, parent=None):
        self.tree = tree
        self.filename_column = filename_column
        self.attachment_provider = attachment_provider
        self.parent = parent or tree.winfo_toplevel()
        tree.bind('<Double-1>', self.on_double_click, add='+')

    def on_double_click(self, event):
        if self.tree.identify_region(event.x, event.y) != 'cell':
            return 'break'
        if self.tree.identify_column(event.x) != self.filename_column:
            return 'break'
        item_id = self.tree.identify_row(event.y)
        if not item_id:
            return 'break'
        self.tree.selection_set(item_id)
        self.tree.focus(item_id)
        attachment = self.attachment_provider(item_id)
        self.open_external_attachment(attachment)
        return 'break'

    def open_external_attachment(self, attachment):
        if not self.ensure_attachment_file(attachment):
            return
        try:
            open_attachment_with_default_application(attachment['file_path'])
        except Exception as exc:
            messagebox.showerror('打开附件失败', str(exc), parent=self.parent)

    def ensure_attachment_file(self, attachment):
        path = attachment['file_path'] if attachment else ''
        if path and os.path.isfile(path):
            return True
        messagebox.showerror('错误', f'附件文件不存在：\n{path}', parent=self.parent)
        return False


class AttachmentLinkPreviewController:
    """Apply the same delayed single/double click behavior to an attachment label."""

    def __init__(self, widget, file_path_provider, parent=None):
        self.widget = widget
        self.file_path_provider = file_path_provider
        self.parent = parent or widget.winfo_toplevel()
        self.pending_after_id = None
        widget.bind('<ButtonRelease-1>', self.on_single_click)
        widget.bind('<Double-1>', self.on_double_click)

    def on_single_click(self, _event=None):
        if not self.file_path_provider():
            return 'break'
        self.cancel_pending_preview()
        self.pending_after_id = self.widget.after(ATTACHMENT_CLICK_DELAY_MS, self.open_system_preview)
        return 'break'

    def on_double_click(self, _event=None):
        self.cancel_pending_preview()
        path = self.file_path_provider() or ''
        if not path:
            return 'break'
        if not os.path.isfile(path):
            messagebox.showerror('错误', f'附件文件不存在：\n{path}', parent=self.parent)
            return 'break'
        try:
            close_attachment_preview_dialog(path)
            open_attachment_with_default_application(path)
        except Exception as exc:
            messagebox.showerror('打开附件失败', str(exc), parent=self.parent)
        return 'break'

    def cancel_pending_preview(self):
        if self.pending_after_id:
            try:
                self.widget.after_cancel(self.pending_after_id)
            except tk.TclError:
                pass
            self.pending_after_id = None

    def open_system_preview(self):
        self.pending_after_id = None
        path = self.file_path_provider() or ''
        if not path or not os.path.isfile(path):
            messagebox.showerror('错误', f'附件文件不存在：\n{path}', parent=self.parent)
            return
        try:
            open_attachment_preview_dialog(self.parent, path)
        except Exception as exc:
            messagebox.showerror('附件预览失败', str(exc), parent=self.parent)


def get_attachment_preview_kind(file_path):
    extension = os.path.splitext(str(file_path or ''))[1].lower()
    if extension == '.pdf':
        return 'pdf'
    if extension == '.docx':
        return 'docx'
    if extension == '.xlsx':
        return 'xlsx'
    if extension == '.xls':
        return 'xls'
    if extension in {'.png', '.jpg', '.jpeg', '.bmp', '.gif', '.tif', '.tiff'}:
        return 'image'
    if extension in {'.txt', '.csv', '.log', '.md'}:
        return 'text'
    return 'unsupported'


def extract_docx_preview_text(file_path):
    document = Document(file_path)
    lines = [paragraph.text.strip() for paragraph in document.paragraphs if paragraph.text.strip()]
    for table_index, table in enumerate(document.tables, start=1):
        if lines:
            lines.append('')
        lines.append(f'表格 {table_index}')
        for row in table.rows:
            lines.append(' | '.join(cell.text.strip().replace('\n', ' ') for cell in row.cells))
    return '\n'.join(lines) or '该 Word 文档没有可读取的文字或表格内容。'


def read_excel_preview(file_path, sheet_name=None, max_rows=EXCEL_PREVIEW_MAX_ROWS, max_columns=EXCEL_PREVIEW_MAX_COLUMNS):
    workbook = load_workbook(file_path, read_only=True, data_only=True)
    try:
        sheet_names = list(workbook.sheetnames)
        selected_sheet = sheet_name if sheet_name in sheet_names else sheet_names[0]
        worksheet = workbook[selected_sheet]
        iterator = worksheet.iter_rows(values_only=True)
        rows = []
        truncated = False
        for row_index, row in enumerate(iterator):
            if row_index >= max_rows:
                truncated = True
                break
            if len(row) > max_columns:
                truncated = True
            rows.append(tuple('' if value is None else str(value) for value in row[:max_columns]))
        max_width = max((len(row) for row in rows), default=0)
        headers = tuple(f'列 {index + 1}' for index in range(max_width))
        normalized_rows = [row + ('',) * (max_width - len(row)) for row in rows]
        return {
            'sheet_names': sheet_names,
            'selected_sheet': selected_sheet,
            'headers': headers,
            'rows': normalized_rows,
            'truncated': truncated,
        }
    finally:
        workbook.close()


class AttachmentPreviewDialog:
    """A non-modal, read-only attachment preview for recognition review."""

    def __init__(self, parent, file_path):
        self.file_path = file_path
        self.registry_key = normalize_preview_path(file_path)
        self.preview_kind = get_attachment_preview_kind(file_path)
        self.window = create_centered_toplevel(parent)
        self.window.title(f'附件预览 - {os.path.basename(file_path)}')
        self.window.transient(parent.winfo_toplevel())
        screen_width = self.window.winfo_screenwidth()
        screen_height = self.window.winfo_screenheight()
        preview_width = max(720, min(1080, screen_width - 80))
        preview_height = max(620, min(1100, screen_height - 70))
        self.window.geometry(f'{preview_width}x{preview_height}')
        self.window.minsize(min(820, preview_width), min(700, preview_height))
        self.window.protocol('WM_DELETE_WINDOW', self.close)

        self.pdf_temp_dir = None
        self.pdf_page = 1
        self.pdf_page_count = 1
        # At this initial scale, a portrait A4 page fits vertically in the taller preview window.
        self.pdf_zoom = 55
        self.pdf_image = None
        self.pdf_canvas = None
        self.pdf_page_var = tk.StringVar()

        main = ttk.Frame(self.window, padding=10)
        main.pack(fill=tk.BOTH, expand=True)
        ttk.Label(main, text=os.path.basename(file_path), font=('Microsoft YaHei', 11, 'bold')).pack(anchor=tk.W)
        self.content = ttk.Frame(main)
        self.content.pack(fill=tk.BOTH, expand=True, pady=(8, 0))

        try:
            self.render()
        except Exception as exc:
            self.show_message(f'无法预览该附件：{exc}')

    def render(self):
        if self.preview_kind == 'pdf':
            self.render_pdf()
        elif self.preview_kind == 'docx':
            self.render_text(extract_docx_preview_text(self.file_path))
        elif self.preview_kind == 'xlsx':
            self.render_excel()
        elif self.preview_kind == 'xls':
            self.show_message('旧版 .xls 文件暂不支持系统内预览，请转换为 .xlsx 后再查看。')
        elif self.preview_kind == 'image':
            self.render_image()
        elif self.preview_kind == 'text':
            self.render_text(self.read_text_file())
        else:
            self.show_message('该文件类型暂不支持系统内预览。')

    def show_message(self, message):
        ttk.Label(self.content, text=message, foreground='#C62828', wraplength=860, justify=tk.LEFT).pack(
            anchor=tk.W, padx=12, pady=12,
        )

    def exists(self):
        try:
            return bool(self.window.winfo_exists())
        except tk.TclError:
            return False

    def focus(self):
        if not self.exists():
            return
        self.window.deiconify()
        self.window.lift()
        self.window.focus_force()

    def render_text(self, content):
        frame = ttk.Frame(self.content)
        frame.pack(fill=tk.BOTH, expand=True)
        scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        text = tk.Text(frame, wrap=tk.WORD, yscrollcommand=scrollbar.set, background='#FFFFFF')
        text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.configure(command=text.yview)
        bind_preview_mousewheel(text, text.yview_scroll)
        text.insert('1.0', content)
        text.configure(state=tk.DISABLED)

    def read_text_file(self):
        for encoding in ('utf-8-sig', 'gb18030', 'utf-8'):
            try:
                with open(self.file_path, 'r', encoding=encoding) as source:
                    return source.read()
            except UnicodeDecodeError:
                continue
        with open(self.file_path, 'r', encoding='utf-8', errors='replace') as source:
            return source.read()

    def render_image(self):
        with Image.open(self.file_path) as source:
            image = source.convert('RGB')
        image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
        self.pdf_image = ImageTk.PhotoImage(image)
        canvas, _x_scrollbar, _y_scrollbar = self.create_scrollable_canvas()
        canvas.create_image(0, 0, anchor=tk.NW, image=self.pdf_image)
        canvas.configure(scrollregion=(0, 0, image.width, image.height))

    def create_scrollable_canvas(self):
        frame = ttk.Frame(self.content)
        frame.pack(fill=tk.BOTH, expand=True)
        x_scrollbar = ttk.Scrollbar(frame, orient=tk.HORIZONTAL)
        x_scrollbar.pack(side=tk.BOTTOM, fill=tk.X)
        y_scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL)
        y_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        canvas = tk.Canvas(frame, background='#E5E5EA', xscrollcommand=x_scrollbar.set, yscrollcommand=y_scrollbar.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        x_scrollbar.configure(command=canvas.xview)
        y_scrollbar.configure(command=canvas.yview)
        bind_preview_mousewheel(canvas, canvas.yview_scroll, canvas.xview_scroll)
        return canvas, x_scrollbar, y_scrollbar

    def render_pdf(self):
        pdftoppm = find_executable('pdftoppm')
        if not pdftoppm:
            self.show_message('未找到 PDF 渲染组件，无法进行系统内预览。')
            return
        self.pdf_page_count = max(get_pdf_page_count(self.file_path), 1)
        toolbar = ttk.Frame(self.content)
        toolbar.pack(fill=tk.X, pady=(0, 6))
        self.previous_button = ttk.Button(toolbar, text='上一页', command=lambda: self.change_pdf_page(-1))
        self.previous_button.pack(side=tk.LEFT)
        self.next_button = ttk.Button(toolbar, text='下一页', command=lambda: self.change_pdf_page(1))
        self.next_button.pack(side=tk.LEFT, padx=(4, 12))
        ttk.Label(toolbar, textvariable=self.pdf_page_var).pack(side=tk.LEFT)
        ttk.Button(toolbar, text='缩小', command=lambda: self.change_pdf_zoom(-25)).pack(side=tk.RIGHT)
        ttk.Button(toolbar, text='放大', command=lambda: self.change_pdf_zoom(25)).pack(side=tk.RIGHT, padx=(0, 4))
        self.pdf_canvas, _x_scrollbar, _y_scrollbar = self.create_scrollable_canvas()
        self.render_pdf_page()

    def change_pdf_page(self, offset):
        target = self.pdf_page + offset
        if 1 <= target <= self.pdf_page_count:
            self.pdf_page = target
            self.render_pdf_page()

    def change_pdf_zoom(self, offset):
        self.pdf_zoom = max(50, min(200, self.pdf_zoom + offset))
        self.render_pdf_page()

    def render_pdf_page(self):
        if not self.pdf_temp_dir:
            self.pdf_temp_dir = tempfile.mkdtemp(prefix='ledger_attachment_preview_')
        pdftoppm = find_executable('pdftoppm')
        prefix = os.path.join(self.pdf_temp_dir, f'page_{self.pdf_page}_{self.pdf_zoom}')
        output_paths = glob.glob(f'{prefix}-*.png')
        if not output_paths:
            result = render_pdf_pages(
                pdftoppm, self.file_path, prefix, self.pdf_page, self.pdf_page,
                dpi=max(72, int(130 * self.pdf_zoom / 100)),
            )
            if result.returncode != 0:
                raise ValueError(result.stderr.strip() or result.stdout.strip() or 'PDF 页面渲染失败')
            output_paths = glob.glob(f'{prefix}-*.png')
        if not output_paths:
            raise ValueError('未生成 PDF 预览页面')
        with Image.open(output_paths[0]) as source:
            image = source.convert('RGB')
        self.pdf_image = ImageTk.PhotoImage(image)
        self.pdf_canvas.delete('all')
        self.pdf_canvas.create_image(0, 0, anchor=tk.NW, image=self.pdf_image)
        self.pdf_canvas.configure(scrollregion=(0, 0, image.width, image.height))
        self.pdf_page_var.set(f'第 {self.pdf_page} / {self.pdf_page_count} 页  {self.pdf_zoom}%')
        self.previous_button.configure(state=tk.NORMAL if self.pdf_page > 1 else tk.DISABLED)
        self.next_button.configure(state=tk.NORMAL if self.pdf_page < self.pdf_page_count else tk.DISABLED)

    def render_excel(self):
        toolbar = ttk.Frame(self.content)
        toolbar.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(toolbar, text='工作表:').pack(side=tk.LEFT)
        self.sheet_combo = ttk.Combobox(toolbar, state='readonly', width=30)
        self.sheet_combo.pack(side=tk.LEFT, padx=(4, 12))
        self.excel_notice = ttk.Label(toolbar, foreground='#8A5A00')
        self.excel_notice.pack(side=tk.LEFT)
        self.excel_tree = ttk.Treeview(self.content, show='headings')
        y_scrollbar = ttk.Scrollbar(self.content, orient=tk.VERTICAL, command=self.excel_tree.yview)
        x_scrollbar = ttk.Scrollbar(self.content, orient=tk.HORIZONTAL, command=self.excel_tree.xview)
        self.excel_tree.configure(yscrollcommand=y_scrollbar.set, xscrollcommand=x_scrollbar.set)
        bind_preview_mousewheel(self.excel_tree, self.excel_tree.yview_scroll, self.excel_tree.xview_scroll)
        y_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        x_scrollbar.pack(side=tk.BOTTOM, fill=tk.X)
        self.excel_tree.pack(fill=tk.BOTH, expand=True)
        data = read_excel_preview(self.file_path)
        self.sheet_combo['values'] = data['sheet_names']
        self.sheet_combo.set(data['selected_sheet'])
        self.sheet_combo.bind('<<ComboboxSelected>>', lambda _event: self.load_excel_sheet())
        self.populate_excel_tree(data)

    def load_excel_sheet(self):
        self.populate_excel_tree(read_excel_preview(self.file_path, self.sheet_combo.get()))

    def populate_excel_tree(self, data):
        headers = data['headers'] or ('无数据',)
        self.excel_tree.configure(columns=headers)
        for column in headers:
            self.excel_tree.heading(column, text=column)
            self.excel_tree.column(column, width=140, stretch=False, anchor=tk.W)
        for item in self.excel_tree.get_children():
            self.excel_tree.delete(item)
        for row in data['rows']:
            self.excel_tree.insert('', tk.END, values=row)
        self.excel_notice.config(
            text=(f'仅显示前 {EXCEL_PREVIEW_MAX_ROWS} 行、{EXCEL_PREVIEW_MAX_COLUMNS} 列' if data['truncated'] else '')
        )

    def close(self):
        if self.pdf_temp_dir:
            shutil.rmtree(self.pdf_temp_dir, ignore_errors=True)
            self.pdf_temp_dir = None
        if _OPEN_PREVIEW_DIALOGS.get(self.registry_key) is self:
            _OPEN_PREVIEW_DIALOGS.pop(self.registry_key, None)
        self.window.destroy()
