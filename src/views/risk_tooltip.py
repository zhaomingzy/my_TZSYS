"""Small reusable Tkinter hover tooltips for ledger risk indicators."""

import tkinter as tk
from tkinter import ttk


class HoverTooltip:
    def __init__(self, widget, text=''):
        self.widget = widget
        self.text = text
        self.tooltip = None
        widget.bind('<Enter>', self.show, add='+')
        widget.bind('<Leave>', self.hide, add='+')

    def set_text(self, text):
        self.text = text
        if not text:
            self.hide()

    def show(self, event=None):
        if not self.text or self.tooltip:
            return
        self.tooltip = tk.Toplevel(self.widget)
        self.tooltip.wm_overrideredirect(True)
        x = self.widget.winfo_rootx() + self.widget.winfo_width() + 6
        y = self.widget.winfo_rooty() + 4
        self.tooltip.wm_geometry(f'+{x}+{y}')
        ttk.Label(
            self.tooltip,
            text=self.text,
            justify=tk.LEFT,
            padding=(8, 4),
            relief=tk.SOLID,
            borderwidth=1,
            background='#FFF8DC',
        ).pack()

    def hide(self, _event=None):
        if self.tooltip:
            self.tooltip.destroy()
            self.tooltip = None


class TreeviewCellTooltip:
    def __init__(self, tree, column_name, text_by_item):
        self.tree = tree
        self.column_name = column_name
        self.text_by_item = text_by_item
        self.tooltip = None
        self.current_key = None
        tree.bind('<Motion>', self.on_motion, add='+')
        tree.bind('<Leave>', self.hide, add='+')
        tree.bind('<ButtonPress>', self.hide, add='+')

    def on_motion(self, event):
        row_id = self.tree.identify_row(event.y)
        column_id = self.tree.identify_column(event.x)
        if not row_id or not column_id:
            self.hide()
            return
        try:
            column_index = int(column_id.replace('#', '')) - 1
        except ValueError:
            self.hide()
            return
        columns = self.tree['displaycolumns']
        if columns == '#all':
            columns = self.tree['columns']
        if column_index < 0 or column_index >= len(columns) or columns[column_index] != self.column_name:
            self.hide()
            return
        text = self.text_by_item.get(row_id)
        if not text:
            self.hide()
            return
        key = (row_id, column_id, text)
        if key != self.current_key:
            self.show(event, text, key)
        else:
            self.move(event)

    def show(self, event, text, key):
        self.hide()
        self.current_key = key
        self.tooltip = tk.Toplevel(self.tree)
        self.tooltip.wm_overrideredirect(True)
        self.tooltip.wm_geometry(f'+{event.x_root + 12}+{event.y_root + 14}')
        ttk.Label(
            self.tooltip,
            text=text,
            justify=tk.LEFT,
            padding=(8, 4),
            relief=tk.SOLID,
            borderwidth=1,
            background='#FFF8DC',
        ).pack()

    def move(self, event):
        if self.tooltip:
            self.tooltip.wm_geometry(f'+{event.x_root + 12}+{event.y_root + 14}')

    def hide(self, _event=None):
        self.current_key = None
        if self.tooltip:
            self.tooltip.destroy()
            self.tooltip = None
