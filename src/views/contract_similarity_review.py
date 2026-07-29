import tkinter as tk
from tkinter import ttk

from src.views.dialog_positioning import create_centered_toplevel


class ContractSimilarityReviewDialog:
    """Review high-similarity imports before any contract is written."""

    def __init__(self, parent, entries):
        self.entries = list(entries)
        self.decisions = {entry['key']: False for entry in self.entries}
        self.confirmed = False
        self.window = create_centered_toplevel(parent)
        self.window.title('疑似重复合同核对')
        self.window.geometry('1120x620')
        self.window.minsize(920, 500)
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text='严格重复记录必须跳过；高相似度记录默认跳过，可选择继续导入。').pack(anchor=tk.W, pady=(0, 8))
        columns = ('decision', 'source', 'contract_name', 'matched_no', 'matched_name', 'similarity', 'reason')
        self.tree = ttk.Treeview(frame, columns=columns, show='headings')
        headers = ('处理', '来源', '待导入合同', '匹配合同编号', '匹配合同名称', '相似度', '匹配原因')
        widths = (90, 180, 210, 150, 210, 90, 300)
        for column, header, width in zip(columns, headers, widths):
            self.tree.heading(column, text=header)
            self.tree.column(column, width=width, anchor=tk.W)
        scrollbar = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.pack(fill=tk.BOTH, expand=True)
        for entry in sorted(self.entries, key=lambda item: (item['match']['strict'], item['match']['similarity']), reverse=True):
            match = entry['match']
            decision = '强制跳过' if match['strict'] else '跳过'
            self.tree.insert('', tk.END, iid=str(entry['key']), values=(
                decision, entry['source'], entry['proposal']['contract_name'], match['contract_no'],
                match['contract_name'], f"{match['similarity']:.1f}%", entry['reason'],
            ))
        actions = ttk.Frame(frame)
        actions.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(actions, text='取消导入', command=self.window.destroy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(actions, text='确认处理', command=self._confirm).pack(side=tk.RIGHT, padx=4)
        ttk.Button(actions, text='设为跳过', command=lambda: self._set_selected(False)).pack(side=tk.LEFT, padx=4)
        ttk.Button(actions, text='设为继续导入', command=lambda: self._set_selected(True)).pack(side=tk.LEFT, padx=4)

    def _set_selected(self, continue_import):
        for item_id in self.tree.selection():
            entry = next((item for item in self.entries if str(item['key']) == str(item_id)), None)
            if not entry or entry['match']['strict']:
                continue
            self.decisions[entry['key']] = continue_import
            self.tree.set(item_id, 'decision', '继续导入' if continue_import else '跳过')

    def _confirm(self):
        self.confirmed = True
        self.window.destroy()

    def show(self):
        self.window.wait_window()
        return self.decisions if self.confirmed else None
