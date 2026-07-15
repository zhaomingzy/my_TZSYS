import calendar
import tkinter as tk
from datetime import date
from tkinter import ttk


class DatePickerEntry(ttk.Frame):
    """Compact date entry with a dependency-free calendar popup."""

    def __init__(self, parent, textvariable=None, width=14, entry_style=None, **kwargs):
        super().__init__(parent, **kwargs)
        self.variable = textvariable or tk.StringVar()
        entry_options = {'textvariable': self.variable, 'width': width}
        if entry_style:
            entry_options['style'] = entry_style
        self.entry = ttk.Entry(self, **entry_options)
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.button = ttk.Button(
            self,
            text='日历',
            width=4,
            command=self.open_calendar,
        )
        self.button.pack(side=tk.LEFT, padx=(4, 0))

    def open_calendar(self):
        try:
            selected_date = date.fromisoformat(self.variable.get().strip())
        except ValueError:
            selected_date = date.today()
        DatePickerPopup(self, self.variable, selected_date)


class DatePickerPopup:
    WEEKDAY_LABELS = ('一', '二', '三', '四', '五', '六', '日')

    def __init__(self, anchor, variable, selected_date):
        self.anchor = anchor
        self.variable = variable
        self.year = selected_date.year
        self.month = selected_date.month

        self.window = tk.Toplevel(anchor)
        self.window.title('选择日期')
        self.window.resizable(False, False)
        self.window.transient(anchor.winfo_toplevel())
        self.window.bind('<Escape>', lambda _event: self.window.destroy())

        header = ttk.Frame(self.window, padding=(6, 6, 6, 2))
        header.pack(fill=tk.X)
        ttk.Button(header, text='<', width=3, command=lambda: self.change_month(-1)).pack(side=tk.LEFT)
        self.year_var = tk.StringVar(value=str(self.year))
        self.month_var = tk.StringVar(value=str(self.month))
        current_year = date.today().year
        self.year_combo = ttk.Combobox(
            header,
            textvariable=self.year_var,
            values=tuple(str(year) for year in range(current_year - 30, current_year + 31)),
            width=6,
            state='readonly',
        )
        self.year_combo.pack(side=tk.LEFT, padx=(8, 2))
        ttk.Label(header, text='年').pack(side=tk.LEFT)
        self.month_combo = ttk.Combobox(
            header,
            textvariable=self.month_var,
            values=tuple(str(month) for month in range(1, 13)),
            width=3,
            state='readonly',
        )
        self.month_combo.pack(side=tk.LEFT, padx=(6, 2))
        ttk.Label(header, text='月').pack(side=tk.LEFT)
        self.year_combo.bind('<<ComboboxSelected>>', self.select_year_or_month)
        self.month_combo.bind('<<ComboboxSelected>>', self.select_year_or_month)
        ttk.Button(header, text='>', width=3, command=lambda: self.change_month(1)).pack(side=tk.RIGHT)

        weekday_frame = ttk.Frame(self.window, padding=(6, 2, 6, 0))
        weekday_frame.pack(fill=tk.X)
        for column, label in enumerate(self.WEEKDAY_LABELS):
            ttk.Label(weekday_frame, text=label, anchor=tk.CENTER, width=4).grid(
                row=0, column=column
            )

        self.days_frame = ttk.Frame(self.window, padding=(6, 2, 6, 4))
        self.days_frame.pack()
        ttk.Button(self.window, text='今天', command=self.select_today).pack(pady=(0, 6))

        self.render_month()
        self.window.update_idletasks()
        x = anchor.winfo_rootx()
        y = anchor.winfo_rooty() + anchor.winfo_height()
        self.window.geometry(f'+{x}+{y}')
        self.window.grab_set()
        self.window.focus_set()

    def change_month(self, offset):
        month_index = self.year * 12 + self.month - 1 + offset
        self.year, zero_based_month = divmod(month_index, 12)
        self.month = zero_based_month + 1
        self.year_var.set(str(self.year))
        self.month_var.set(str(self.month))
        self.render_month()

    def select_year_or_month(self, _event=None):
        try:
            year = int(self.year_var.get())
            month = int(self.month_var.get())
            if 1900 <= year <= 2100 and 1 <= month <= 12:
                self.year = year
                self.month = month
                self.render_month()
        except ValueError:
            return

    def render_month(self):
        self.year_var.set(str(self.year))
        self.month_var.set(str(self.month))
        for child in self.days_frame.winfo_children():
            child.destroy()

        for row_index, week in enumerate(calendar.monthcalendar(self.year, self.month)):
            for column, day in enumerate(week):
                if day:
                    ttk.Button(
                        self.days_frame,
                        text=str(day),
                        width=3,
                        command=lambda selected_day=day: self.select_date(selected_day),
                    ).grid(row=row_index, column=column, padx=1, pady=1)
                else:
                    ttk.Label(self.days_frame, text='', width=4).grid(
                        row=row_index, column=column, padx=1, pady=1
                    )

    def select_date(self, day):
        self.variable.set(date(self.year, self.month, day).isoformat())
        self.window.destroy()

    def select_today(self):
        self.variable.set(date.today().isoformat())
        self.window.destroy()
