"""Shared ttk presentation helpers for the ledger desktop application."""

import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk


COLORS = {
    # iOS-inspired semantic colors: grouped background, white cards and system blue.
    'canvas': '#F2F2F7',
    'surface': '#FFFFFF',
    'field': '#F2F2F7',
    'border': '#D1D1D6',
    'text': '#1C1C1E',
    'muted': '#6C6C70',
    'primary': '#007AFF',
    'primary_active': '#0066D6',
    'accent': '#0A84FF',
    'accent_active': '#0070E0',
    'danger': '#FF3B30',
    'danger_active': '#D92D24',
    'header': '#F8F8FA',
    'header_text': '#1C1C1E',
    'selection': '#DCEBFF',
}

FONT = ('Segoe UI', 10)
FONT_BOLD = ('Segoe UI Semibold', 10)


def make_text_readonly_selectable(widget):
    """Keep a Text widget non-editable while allowing selection and copy."""
    widget.configure(state=tk.NORMAL, cursor='xterm')

    def block_edit(event):
        if event.state & 0x4 and event.keysym.lower() in {'c', 'insert'}:
            return None
        if event.keysym in {
            'Left', 'Right', 'Up', 'Down', 'Home', 'End', 'Prior', 'Next',
            'Shift_L', 'Shift_R', 'Control_L', 'Control_R', 'Alt_L', 'Alt_R',
        }:
            return None
        return 'break'

    widget.bind('<KeyPress>', block_edit, add='+')
    widget.bind('<<Paste>>', lambda _event: 'break', add='+')
    widget.bind('<<Cut>>', lambda _event: 'break', add='+')


def visible_treeview_columns(tree):
    """Return data columns in the same order as the Treeview currently shows."""
    display_columns = tree['displaycolumns']
    if display_columns == '#all' or display_columns == ('#all',):
        return tuple(tree['columns'])
    return tuple(display_columns)


class TreeviewColumnWidthController:
    """Keep ledger columns fixed-width while the user resizes one heading."""

    def __init__(self, tree):
        self.tree = tree
        self.resizing = False
        self._lock_all_columns()
        tree.bind('<ButtonPress-1>', self._on_button_press, add='+')
        tree.bind('<ButtonRelease-1>', self._on_button_release, add='+')

    def _lock_all_columns(self):
        for column in tree_columns(self.tree):
            self.tree.column(column, stretch=False)

    def _on_button_press(self, event):
        self.resizing = self.tree.identify_region(event.x, event.y) == 'separator'
        if self.resizing:
            self._lock_all_columns()

    def _on_button_release(self, _event):
        if not self.resizing:
            return
        self.resizing = False
        self.tree.after_idle(self._capture_manual_widths)

    def _capture_manual_widths(self):
        try:
            self._lock_all_columns()
            self.tree._manual_treeview_column_widths = {
                column: int(self.tree.column(column, 'width'))
                for column in tree_columns(self.tree)
            }
        except tk.TclError:
            return


def tree_columns(tree):
    """Return Treeview data columns, excluding the optional #0 tree column."""
    return tuple(tree['columns'])


class TickCheckbutton(tk.Frame):
    """Theme-safe checkbox with an explicit check mark instead of ttk's x glyph."""

    def __init__(self, parent, text='', variable=None, **kwargs):
        super().__init__(parent, background=COLORS['surface'], **kwargs)
        self.variable = variable or tk.BooleanVar()
        self.mark = tk.Canvas(self, width=18, height=18, background=COLORS['surface'], highlightthickness=0, cursor='hand2')
        self.mark.pack(side=tk.LEFT, padx=(0, 6))
        self.label = tk.Label(self, text=text, background=COLORS['surface'], foreground=COLORS['text'], font=FONT, anchor='w', cursor='hand2')
        self.label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.mark.bind('<Button-1>', self._toggle)
        self.label.bind('<Button-1>', self._toggle)
        self.variable.trace_add('write', lambda *_args: self._draw())
        self._draw()

    def _toggle(self, _event=None):
        self.variable.set(not self.variable.get())

    def _draw(self):
        self.mark.delete('all')
        if self.variable.get():
            self.mark.create_rectangle(2, 2, 16, 16, fill=COLORS['primary'], outline=COLORS['primary'])
            self.mark.create_line(5, 9, 8, 13, 14, 6, fill='white', width=2, capstyle=tk.ROUND, joinstyle=tk.ROUND)
        else:
            self.mark.create_rectangle(2, 2, 16, 16, fill=COLORS['surface'], outline=COLORS['border'])


class TreeviewCellTooltip:
    """Show the complete value only when a Treeview cell is visually truncated."""

    def __init__(self, tree, delay=450):
        self.tree = tree
        self.delay = delay
        self.popup = None
        self.after_id = None
        self.pending = None
        style_name = tree.cget('style') or 'Treeview'
        self.font = tkfont.Font(font=ttk.Style(tree).lookup(style_name, 'font') or 'TkDefaultFont')
        tree.bind('<Motion>', self._on_motion, add='+')
        tree.bind('<Leave>', self._hide, add='+')
        tree.bind('<ButtonPress>', self._hide, add='+')
        tree.bind('<Destroy>', self._on_destroy, add='+')

    def _on_motion(self, event):
        item_id = self.tree.identify_row(event.y)
        column_token = self.tree.identify_column(event.x)
        if not item_id or not column_token or self.tree.identify_region(event.x, event.y) != 'cell':
            self._hide()
            return
        if column_token == '#0':
            self._hide()
            return
        try:
            column_index = int(column_token[1:]) - 1
            column_id = visible_treeview_columns(self.tree)[column_index]
        except (IndexError, ValueError):
            self._hide()
            return
        value = str(self.tree.set(item_id, column_id) or '')
        visible_width = int(self.tree.column(column_id, 'width'))
        if not value or self.font.measure(value) <= max(visible_width - 16, 0):
            self._hide()
            return

        pending = (item_id, column_id, value, event.x_root, event.y_root)
        if pending[:3] == (self.pending or ())[:3]:
            if self.popup is not None:
                self.popup.geometry(f'+{event.x_root + 12}+{event.y_root + 18}')
            return
        self._hide()
        self.pending = pending
        self.after_id = self.tree.after(self.delay, self._show_pending)

    def _show_pending(self):
        self.after_id = None
        if not self.pending:
            return
        try:
            if not self.tree.winfo_exists():
                return
            _item_id, _column_id, value, x_root, y_root = self.pending
            self.popup = tk.Toplevel(self.tree)
            self.popup.wm_overrideredirect(True)
            self.popup.wm_attributes('-topmost', True)
        except tk.TclError:
            self.popup = None
            return
        label = tk.Label(
            self.popup,
            text=value,
            background='#1C1C1E',
            foreground='white',
            font=FONT,
            justify=tk.LEFT,
            wraplength=520,
            padx=9,
            pady=6,
            relief='solid',
            borderwidth=1,
        )
        label.pack()
        self.popup.geometry(f'+{x_root + 12}+{y_root + 18}')

    def _hide(self, _event=None):
        if self.after_id is not None:
            try:
                self.tree.after_cancel(self.after_id)
            except tk.TclError:
                pass
            self.after_id = None
        self.pending = None
        if self.popup is not None:
            try:
                self.popup.destroy()
            except tk.TclError:
                pass
            self.popup = None

    def _on_destroy(self, _event=None):
        self.pending = None
        self.after_id = None
        if self.popup is not None:
            try:
                self.popup.destroy()
            except tk.TclError:
                pass
            self.popup = None


def install_treeview_cell_tooltips(tree):
    """Attach standard full-value hover and fixed-width resize behavior."""
    if not getattr(tree, '_cell_tooltip', None):
        tree._cell_tooltip = TreeviewCellTooltip(tree)
    if not getattr(tree, '_column_width_controller', None):
        tree._column_width_controller = TreeviewColumnWidthController(tree)
    return tree._cell_tooltip


def apply_app_style(root):
    """Configure the restrained, data-first visual language used by every view."""
    root.configure(background=COLORS['canvas'])
    style = ttk.Style(root)
    # ``main`` initializes ttkbootstrap's Cosmo theme.  Preserve it and layer
    # the application's established styles on top so non-dashboard views keep
    # their current visual language.  Tests and direct view construction still
    # receive the deterministic clam fallback.
    if style.theme_use() != 'cosmo':
        try:
            style.theme_use('clam')
        except Exception:
            pass

    style.configure('.', font=FONT, foreground=COLORS['text'])
    style.configure('TFrame', background=COLORS['canvas'])
    style.configure('Surface.TFrame', background=COLORS['surface'])
    style.configure('Toolbar.TFrame', background=COLORS['header'])
    style.configure('Nav.TFrame', background=COLORS['surface'])
    style.configure(
        'DashboardFilter.TFrame',
        background='#FBFCFE',
        bordercolor='#DCE4EE',
        borderwidth=1,
        relief='solid',
    )
    style.configure('DashboardFilterBody.TFrame', background='#FBFCFE')

    style.configure('TLabel', background=COLORS['canvas'], foreground=COLORS['text'])
    style.configure('Toolbar.TLabel', background=COLORS['header'], foreground=COLORS['header_text'])
    style.configure('AppTitle.TLabel', background=COLORS['header'], foreground=COLORS['header_text'], font=('Segoe UI Semibold', 17))
    style.configure('AppSubtitle.TLabel', background=COLORS['header'], foreground=COLORS['muted'], font=('Segoe UI', 9))
    style.configure('PageTitle.TLabel', background=COLORS['canvas'], foreground=COLORS['text'], font=('Segoe UI Semibold', 18))
    style.configure(
        'DashboardPageTitle.TLabel', background=COLORS['primary'], foreground='#FFFFFF',
        font=('Segoe UI Semibold', 18), padding=(14, 6),
    )
    style.configure('PageHint.TLabel', background=COLORS['canvas'], foreground=COLORS['muted'], font=('Segoe UI', 9))
    style.configure('NavSectionHeader.TFrame', background='#FF8A1F')
    style.configure('NavSectionAccent.TFrame', background='#FFFFFF')
    style.configure(
        'NavSectionTitle.TLabel', background='#FF8A1F', foreground='#FFFFFF',
        font=('Segoe UI Semibold', 17), padding=(0, 6),
    )
    style.configure('Surface.TLabel', background=COLORS['surface'], foreground=COLORS['text'])
    style.configure('DashboardFilter.TLabel', background='#FBFCFE', foreground='#47566A')
    style.configure(
        'DashboardFilterTitle.TLabel',
        background='#FBFCFE',
        foreground='#17365D',
        font=('Segoe UI Semibold', 10),
    )
    style.configure('Metric.TFrame', background=COLORS['surface'], borderwidth=1, relief='solid')
    style.configure('MetricTitle.TLabel', background=COLORS['surface'], foreground=COLORS['muted'], font=('Segoe UI', 9))
    style.configure('MetricValue.TLabel', background=COLORS['surface'], foreground=COLORS['text'], font=('Segoe UI Semibold', 14))

    style.configure('TLabelframe', background=COLORS['surface'], bordercolor='#E5E5EA', relief='flat', borderwidth=1)
    style.configure('SearchTarget.TLabelframe', background=COLORS['surface'], bordercolor='#007AFF', relief='solid', borderwidth=2)
    style.configure('TLabelframe.Label', background=COLORS['surface'], foreground=COLORS['primary'], font=FONT_BOLD)

    style.configure('TEntry', fieldbackground=COLORS['field'], bordercolor=COLORS['field'], padding=(9, 6))
    style.configure('Search.TEntry', foreground=COLORS['text'])
    style.configure('SearchPlaceholder.TEntry', foreground='#8E8E93')
    # Explicit foreground mappings are required by the ``clam`` theme: without
    # them a readonly Combobox can inherit the white foreground used by a
    # previously focused control, making the selected filter value invisible.
    style.configure(
        'TCombobox',
        foreground=COLORS['text'],
        fieldbackground=COLORS['field'],
        bordercolor=COLORS['field'],
        selectforeground=COLORS['text'],
        selectbackground=COLORS['selection'],
        padding=(8, 5),
    )
    style.map('TEntry', bordercolor=[('focus', COLORS['primary'])])
    style.map(
        'TCombobox',
        foreground=[
            ('disabled', '#8E8E93'),
            ('readonly', COLORS['text']),
            ('focus', COLORS['text']),
            ('active', COLORS['text']),
        ],
        fieldbackground=[
            ('focus', COLORS['surface']),
            ('readonly', COLORS['field']),
        ],
        bordercolor=[('focus', COLORS['primary'])],
        selectforeground=[('readonly', COLORS['text'])],
        selectbackground=[('readonly', COLORS['selection'])],
    )

    style.configure('TButton', background=COLORS['surface'], foreground=COLORS['primary'], bordercolor=COLORS['surface'], padding=(10, 6), relief='flat')
    style.map('TButton', background=[('active', '#F2F2F7'), ('pressed', '#E5E5EA')])
    style.configure('Secondary.TButton', background='#EAF3FF', foreground=COLORS['primary'], bordercolor='#EAF3FF')
    style.map('Secondary.TButton', background=[('active', '#D9E9FF'), ('pressed', '#C9E0FF')])
    style.configure('Primary.TButton', background=COLORS['primary'], foreground='white', bordercolor=COLORS['primary'])
    style.map('Primary.TButton', background=[('active', COLORS['primary_active']), ('pressed', COLORS['primary_active'])])
    style.configure('Accent.TButton', background=COLORS['accent'], foreground='white', bordercolor=COLORS['accent'])
    style.map('Accent.TButton', background=[('active', COLORS['accent_active']), ('pressed', COLORS['accent_active'])])
    style.configure('Danger.TButton', background='#FFF0EF', foreground=COLORS['danger'], bordercolor='#FFF0EF')
    style.map('Danger.TButton', background=[('active', '#FFE2E0'), ('pressed', '#FFD5D1')])
    style.configure('Nav.TButton', background=COLORS['surface'], foreground=COLORS['text'], borderwidth=0, anchor='w', padding=(13, 9))
    style.map('Nav.TButton', background=[('active', '#F2F2F7')])
    style.configure('Active.Nav.TButton', background='#E5F0FF', foreground=COLORS['primary'], font=FONT_BOLD, borderwidth=0, anchor='w', padding=(13, 9))
    style.map('Active.Nav.TButton', background=[('active', '#D8E9FF')])

    style.configure('Treeview', background=COLORS['surface'], fieldbackground=COLORS['surface'], foreground=COLORS['text'], bordercolor='#E5E5EA', rowheight=34, font=FONT)
    style.map('Treeview', background=[('selected', COLORS['selection'])], foreground=[('selected', COLORS['text'])])
    style.configure('Treeview.Heading', background='#F2F2F7', foreground=COLORS['muted'], relief='flat', font=FONT_BOLD, padding=(10, 9))
    style.map('Treeview.Heading', background=[('active', '#E5E5EA')])
    style.configure(
        'TScrollbar',
        background='#C7C7CC',
        troughcolor=COLORS['canvas'],
        bordercolor=COLORS['canvas'],
        width=18,
        arrowsize=18,
        padding=1,
    )


def apply_action_button_hierarchy(container, _visited=None):
    """Assign consistent visual priority without changing each view's commands."""
    if _visited is None:
        _visited = set()
    widget_path = str(container)
    if widget_path in _visited:
        return
    _visited.add(widget_path)
    if container.__class__.__module__.startswith('tkinterweb'):
        return
    try:
        children = container.winfo_children()
    except tk.TclError:
        return
    for child in children:
        if isinstance(child, ttk.Treeview):
            install_treeview_cell_tooltips(child)
        if isinstance(child, ttk.Button) and not getattr(child, '_preserve_action_style', False):
            label = child.cget('text')
            if label in {'保存', '上传'}:
                child.configure(style='Primary.TButton')
            elif label == '删除' or label.startswith('删除'):
                child.configure(style='Danger.TButton')
            elif '批量识别导入' in label:
                child.configure(style='Accent.TButton')
            elif label in {'新增', '编辑', '刷新'} or label.startswith('补齐') or label.startswith('新增分摊') or label.startswith('编辑分摊'):
                child.configure(style='Secondary.TButton')
        apply_action_button_hierarchy(child, _visited)


def add_horizontal_scrollbar(container, tree, auto_hide=False):
    """Keep wide financial ledgers usable when the application window is narrow."""
    install_treeview_cell_tooltips(tree)
    scrollbar = ttk.Scrollbar(container, orient='horizontal', command=tree.xview)
    scrollbar.pack(side='bottom', fill='x')
    if not auto_hide:
        tree.configure(xscrollcommand=scrollbar.set)
        return scrollbar

    def update_scrollbar(first, last):
        scrollbar.set(first, last)
        if float(first) > 0 or float(last) < 1:
            if not scrollbar.winfo_manager():
                scrollbar.pack(side='bottom', fill='x')
        elif scrollbar.winfo_manager():
            scrollbar.pack_forget()

    tree.configure(xscrollcommand=update_scrollbar)
    return scrollbar


def flash_required_fields(widgets):
    """Briefly highlight missing required controls and focus the first one."""
    targets = []
    for widget in widgets:
        target = getattr(widget, 'entry', widget)
        if target and target.winfo_exists():
            targets.append(target)
    if not targets:
        return

    original_styles = {}
    original_text_options = {}
    style = ttk.Style()
    for target in targets:
        if isinstance(target, (ttk.Entry, ttk.Combobox)):
            original = target.cget('style') or target.winfo_class()
            error_style = f'ValidationError.{original}'
            style.configure(error_style, fieldbackground='#FFF0F0', bordercolor=COLORS['danger'])
            style.map(error_style, fieldbackground=[('focus', '#FFF7F7'), ('readonly', '#FFF0F0')])
            original_styles[target] = (original, error_style)
        elif isinstance(target, tk.Text):
            original_text_options[target] = (
                target.cget('background'), target.cget('highlightbackground'), target.cget('highlightcolor'),
            )

    def paint(active, remaining):
        for target, (original, error_style) in original_styles.items():
            if target.winfo_exists():
                target.configure(style=error_style if active else original)
        for target, original in original_text_options.items():
            if target.winfo_exists():
                if active:
                    target.configure(background='#FFF0F0', highlightbackground=COLORS['danger'], highlightcolor=COLORS['danger'])
                else:
                    target.configure(background=original[0], highlightbackground=original[1], highlightcolor=original[2])
        if remaining:
            targets[0].after(180, lambda: paint(not active, remaining - 1))

    paint(True, 3)
    try:
        targets[0].focus_set()
    except tk.TclError:
        pass


def mark_review_fields(widgets):
    """Apply persistent red review styling to OCR fields that need human verification."""
    style = ttk.Style()
    for widget in widgets:
        target = getattr(widget, 'entry', widget)
        if isinstance(target, (ttk.Entry, ttk.Combobox)):
            base_style = target.cget('style') or target.winfo_class()
            review_style = f'ReviewRisk.{base_style}'
            style.configure(review_style, fieldbackground='#FFF0F0', bordercolor='#C62828')
            style.map(review_style, fieldbackground=[('focus', '#FFF7F7'), ('readonly', '#FFF0F0')])
            target.configure(style=review_style)
        elif isinstance(target, tk.Text):
            target.configure(background='#FFF0F0', highlightbackground='#C62828', highlightcolor='#C62828')


def select_all_on_focus(widgets):
    """Select OCR values on focus so review edits can replace them immediately."""
    for widget in widgets:
        target = getattr(widget, 'entry', widget)
        if getattr(target, '_review_select_all_bound', False):
            continue

        def on_focus(_event, focused=target):
            def select():
                if not focused.winfo_exists():
                    return
                try:
                    if isinstance(focused, tk.Text):
                        focused.tag_add('sel', '1.0', 'end-1c')
                    else:
                        focused.selection_range(0, tk.END)
                        focused.icursor(tk.END)
                except tk.TclError:
                    return
            focused.after_idle(select)

        target.bind('<FocusIn>', on_focus, add='+')
        target._review_select_all_bound = True


def autofit_treeview_columns(tree, min_width=72, max_width=280, sample_size=40):
    """Fit a ledger's columns to visible headers and rows within readable limits.

    ttk.Treeview cells are single-line widgets and cannot wrap text natively.
    A maximum width works with the horizontal scrollbar instead of creating
    inconsistent row heights or hiding financial values.
    """
    style = ttk.Style(tree)
    body_font = tkfont.Font(font=style.lookup('Treeview', 'font') or 'TkDefaultFont')
    heading_font = tkfont.Font(font=style.lookup('Treeview.Heading', 'font') or 'TkDefaultFont')

    # Measuring every cell makes opening a ledger grow with every historical
    # row.  A bounded sample preserves sensible widths while keeping navigation
    # work predictable for large datasets.
    items = tree.get_children('')[:max(0, int(sample_size))]
    manual_widths = getattr(tree, '_manual_treeview_column_widths', {})
    for column in tree_columns(tree):
        if column in manual_widths:
            tree.column(column, width=manual_widths[column], stretch=False)
            continue
        heading = tree.heading(column, 'text') or ''
        width = heading_font.measure(str(heading)) + 26
        for item in items:
            value = tree.set(item, column)
            width = max(width, body_font.measure(str(value)) + 24)
        tree.column(column, width=max(min_width, min(width, max_width)), stretch=False)
