"""Reusable searchable contract selector for ledger entry dialogs."""

import tkinter as tk
from tkinter import ttk


def filter_contract_options(options, keyword):
    """Match contract options by the contract and project fields users recognize."""
    text = str(keyword or '').strip().casefold()
    if not text:
        return list(options)

    matched = []
    for option in options:
        row = option.get('row', {})
        searchable = ' '.join(
            str(value or '')
            for value in (
                option.get('label'),
                row.get('contract_no'),
                row.get('contract_name'),
                row.get('project_name'),
                row.get('period_name'),
                row.get('project_period_code'),
            )
        ).casefold()
        if text in searchable:
            matched.append(option)
    return matched


def format_contract_project_period(option):
    row = option.get('row', {})
    project_period = str(row.get('project_name') or '')
    if row.get('period_name'):
        project_period = f'{project_period} / {row["period_name"]}'
    if row.get('project_period_code'):
        project_period = f'{project_period} [{row["project_period_code"]}]'
    return project_period


def contract_result_values(option):
    row = option.get('row', {})
    return (
        row.get('contract_no') or '',
        row.get('contract_name') or '',
        format_contract_project_period(option),
    )


def selected_contract_name(option):
    """Return the compact label used after a contract has been confirmed."""
    row = option.get('row', {})
    return str(row.get('contract_name') or option.get('label') or '')


def find_contract_option(options, contract_id):
    """Return a contract option by ID without changing selector state."""
    return next((item for item in options if str(item['id']) == str(contract_id)), None)


class SearchableContractSelector(ttk.Frame):
    """Entry and live result list that returns a selected contract ID."""

    def __init__(self, parent, options, on_selected=None, on_preview=None, result_height=7, **kwargs):
        super().__init__(parent, **kwargs)
        self.options = list(options)
        self.filtered_options = []
        self.on_selected = on_selected
        self.on_preview = on_preview
        self.selected_id = None
        self.pending_id = None
        self._updating = False
        self.search_var = tk.StringVar()
        self.result_height = result_height

        self.entry = ttk.Entry(self, textvariable=self.search_var)
        self.entry.grid(row=0, column=0, sticky=tk.EW)
        self.result_tree = ttk.Treeview(
            self,
            columns=('contract_no', 'contract_name', 'project_period'),
            show='headings',
            height=result_height,
            style='ContractSelector.Treeview',
        )
        self.result_tree.grid(row=1, column=0, sticky=tk.EW, pady=(3, 0))
        for column, header, width in (
            ('contract_no', '合同编号', 180),
            ('contract_name', '合同名称', 650),
            ('project_period', '项目/分期', 300),
        ):
            self.result_tree.heading(column, text=header)
            self.result_tree.column(column, width=width, stretch=column == 'contract_name')
        self.result_tree.column('#0', width=0, stretch=True)
        self.result_tree.tag_configure('selector_even', background='#FFFFFF')
        self.result_tree.tag_configure('selector_odd', background='#F7FAFE')
        style = ttk.Style(self.result_tree)
        style.configure('ContractSelector.Treeview', rowheight=34)
        style.configure('ContractSelector.Treeview.Heading', relief='solid', borderwidth=1)
        scrollbar = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.result_tree.yview)
        scrollbar.grid(row=1, column=1, sticky=tk.NS, pady=(3, 0))
        self.result_tree.configure(yscrollcommand=scrollbar.set)
        self.confirm_button = ttk.Button(
            self,
            text='确定选择',
            command=self.confirm_pending_contract,
        )
        self.confirm_button.grid(row=1, column=2, sticky=tk.NS, padx=(8, 0), pady=(3, 0))
        self.columnconfigure(0, weight=1)

        self.search_var.trace_add('write', self._on_search_changed)
        self.entry.bind('<Down>', self.focus_results)
        self.result_tree.bind('<Button-1>', self._on_result_click)
        self.result_tree.bind('<<TreeviewSelect>>', self._on_result_selected)
        self.result_tree.bind('<Return>', self._on_result_activate)
        self.refresh_results()
        self._set_confirm_button_state(False)

    def _set_confirm_button_state(self, is_confirmed):
        self.confirm_button.configure(text='取消选择' if is_confirmed else '确定选择')

    def focus_results(self, _event=None):
        children = self.result_tree.get_children()
        if children:
            self.result_tree.focus(children[0])
            self.result_tree.focus_set()
        return 'break'

    def show_expanded_results(self):
        self.result_tree.configure(show='headings', height=self.result_height)
        self.result_tree.column('#0', width=0, stretch=False)

    def _results_are_expanded(self):
        show = self.result_tree.cget('show')
        if isinstance(show, (tuple, list)):
            return any(str(item) == 'headings' for item in show)
        return 'headings' in str(show).split()

    def refresh_results(self):
        self.show_expanded_results()
        self.filtered_options = filter_contract_options(self.options, self.search_var.get())
        for item in self.result_tree.get_children():
            self.result_tree.delete(item)
        for index, option in enumerate(self.filtered_options):
            self.result_tree.insert(
                '',
                tk.END,
                iid=str(option['id']),
                values=contract_result_values(option),
                tags=('selector_even' if index % 2 == 0 else 'selector_odd',),
            )

    def _on_search_changed(self, *_args):
        if self._updating:
            return
        self.selected_id = None
        self.pending_id = None
        self._set_confirm_button_state(False)
        self.refresh_results()

    def _set_pending_item(self, item_id):
        if not self._results_are_expanded() or not item_id:
            return
        option = find_contract_option(self.options, item_id)
        if not option:
            return
        self.pending_id = option['id']
        on_preview = getattr(self, 'on_preview', None)
        if on_preview:
            on_preview(option['id'])

    def _on_result_click(self, event):
        item_id = self.result_tree.identify_row(event.y)
        if not item_id:
            return
        # Set selection here instead of relying on Treeview's later class binding.
        self.result_tree.focus(item_id)
        self.result_tree.selection_set(item_id)
        self._set_pending_item(item_id)

    def _on_result_selected(self, _event=None):
        selected = self.result_tree.selection()
        if selected:
            self._set_pending_item(selected[0])

    def _on_result_activate(self, _event=None):
        self._set_pending_item(self.result_tree.focus())
        self.confirm_pending_contract()
        return 'break'

    def confirm_pending_contract(self):
        if self.selected_id is not None:
            self.clear_selected_contract()
            return True
        item_id = None
        if self._results_are_expanded():
            selected = self.result_tree.selection()
            item_id = selected[0] if selected else self.result_tree.focus()
        option = find_contract_option(self.options, item_id or self.pending_id)
        if not option:
            return False
        self._set_option(option, notify=True)
        return True

    def clear_selected_contract(self):
        """Return the selector to its searchable, unconfirmed state."""
        self._updating = True
        self.search_var.set('')
        self._updating = False
        self.selected_id = None
        self.pending_id = None
        self._set_confirm_button_state(False)
        self.refresh_results()

    def _set_option(self, option, notify):
        self._updating = True
        self.search_var.set('')
        self._updating = False
        self.selected_id = option['id']
        self.pending_id = None
        self.filtered_options = [option]
        for item in self.result_tree.get_children():
            self.result_tree.delete(item)
        self.result_tree.configure(show='tree', height=1)
        self.result_tree.column('#0', width=900, stretch=True)
        self.result_tree.insert('', tk.END, iid=str(option['id']), text=selected_contract_name(option))
        self.result_tree.focus(str(option['id']))
        self._set_confirm_button_state(True)
        if notify and self.on_selected:
            self.on_selected(option['id'])

    def get_selected_id(self):
        return self.selected_id

    def get_pending_id(self):
        return self.pending_id

    def set_options(self, options, selected_id=None, notify=False):
        """Replace available contracts and optionally restore a confirmed selection."""
        self.options = list(options)
        if selected_id is not None:
            return self.select_contract_id(selected_id, notify=notify)
        self._updating = True
        self.search_var.set('')
        self._updating = False
        self.selected_id = None
        self.pending_id = None
        self._set_confirm_button_state(False)
        self.refresh_results()
        return True

    def select_contract_id(self, contract_id, notify=False):
        option = find_contract_option(self.options, contract_id)
        if option:
            self._set_option(option, notify=notify)
            return True
        self.selected_id = None
        self.pending_id = None
        self._set_confirm_button_state(False)
        return False
