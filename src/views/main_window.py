# ============================================================
# 主窗口 - 4 块布局
# ============================================================

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from src.models.db_manager import db
from src.utils.export_utils import export_dict_rows_to_csv, export_treeview_to_csv
from src.views.project_period_view import ProjectPeriodView
from src.views.contract_master_view import ContractMasterView
from src.views.contract_non_cross_view import ContractNonCrossView
from src.views.contract_cross_view import ContractCrossView
from src.views.contract_supplement_view import ContractSupplementView
from src.views.contract_change_view import ContractChangeView
from src.views.contract_settlement_view import ContractSettlementView
from src.views.contract_payment_view import ContractPaymentView
from src.views.search_view import SearchResultWindow


class MainWindow:
    def __init__(self, root):
        self.root = root
        self.root.title('综合台账管理系统')
        self.root.geometry('1400x800')
        self._setup_ui()

    def _setup_ui(self):
        # 顶部工具栏
        self.toolbar = ttk.Frame(self.root)
        self.toolbar.pack(fill=tk.X, padx=5, pady=5)

        self.btn_upload = ttk.Button(self.toolbar, text='上传合同', width=10, command=self.on_upload)
        self.btn_upload.pack(side=tk.LEFT, padx=2)

        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(self.toolbar, textvariable=self.search_var, width=40)
        self.search_entry.pack(side=tk.LEFT, padx=10)
        self.search_entry.bind('<Return>', self.on_search)
        ttk.Button(self.toolbar, text='搜索', command=self.on_search).pack(side=tk.LEFT, padx=2)
        ttk.Button(self.toolbar, text='导出合同', command=self.on_export_contracts).pack(side=tk.LEFT, padx=2)
        ttk.Button(self.toolbar, text='导出当前', command=self.on_export_current_view).pack(side=tk.LEFT, padx=2)

        # 主体
        self.main_frame = ttk.Frame(self.root)
        self.main_frame.pack(fill=tk.BOTH, expand=True, padx=5, pady=(0, 5))

        # 左侧导航
        self.nav_frame = ttk.LabelFrame(self.main_frame, text='导航')
        self.nav_frame.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 5))
        self.nav_frame.config(width=140)
        self.nav_frame.pack_propagate(False)

        nav_items = [
            ('项目分期', 'project_period'),
            ('合同台账', 'contract'),
            ('非跨期台账', 'non_cross'),
            ('跨期台账', 'cross'),
            ('补充合同', 'supplement'),
            ('变更签证', 'change'),
            ('结算台账', 'settlement'),
            ('产值付款', 'payment'),
        ]
        self.view_frames = {}
        for label, key in nav_items:
            btn = ttk.Button(self.nav_frame, text=label, width=14,
                           command=lambda k=key: self.switch_view(k))
            btn.pack(fill=tk.X, padx=5, pady=2)

        # 右侧内容区（初始为空，点击导航后加载对应页面）
        self.content_frame = ttk.Frame(self.main_frame)
        self.content_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        # 默认加载项目分期
        self.current_view = None
        self.current_view_instance = None
        self.switch_view('project_period')

    def switch_view(self, view_key):
        """切换视图"""
        # 清除旧视图
        for child in self.content_frame.winfo_children():
            child.destroy()

        self.current_view_instance = None
        if view_key == 'project_period':
            self.current_view_instance = ProjectPeriodView(self.content_frame)
        elif view_key == 'contract':
            self.current_view_instance = ContractMasterView(self.content_frame)
        elif view_key == 'non_cross':
            self.current_view_instance = ContractNonCrossView(self.content_frame)
        elif view_key == 'cross':
            self.current_view_instance = ContractCrossView(self.content_frame)
        elif view_key == 'supplement':
            self.current_view_instance = ContractSupplementView(self.content_frame)
        elif view_key == 'change':
            self.current_view_instance = ContractChangeView(self.content_frame)
        elif view_key == 'settlement':
            self.current_view_instance = ContractSettlementView(self.content_frame)
        elif view_key == 'payment':
            self.current_view_instance = ContractPaymentView(self.content_frame)
        else:
            # 未实现的页面显示占位
            ttk.Label(self.content_frame, text=f'页面 [{view_key}] 开发中...',
                     font=('Microsoft YaHei', 14)).pack(expand=True)

        self.current_view = view_key

    def on_upload(self):
        from src.views.upload_view import UploadDialog
        dialog = tk.Toplevel(self.root)
        dialog.title('上传合同文件')
        dialog.geometry('500x300')
        UploadDialog(dialog)

    def on_search(self, *args):
        keyword = self.search_var.get().strip()
        if keyword:
            SearchResultWindow(self.root, keyword)

    def on_export_contracts(self):
        path = filedialog.asksaveasfilename(
            title='导出合同主档',
            defaultextension='.csv',
            filetypes=[('CSV 文件', '*.csv'), ('所有文件', '*.*')],
            initialfile='contract_master.csv',
        )
        if not path:
            return
        try:
            db.refresh_contract_rollups()
            count = export_dict_rows_to_csv(path, db.get_contract_export_rows())
        except Exception as exc:
            messagebox.showerror('错误', f'导出失败: {exc}')
            return
        messagebox.showinfo('完成', f'已导出 {count} 条合同主档记录')

    def on_export_current_view(self):
        tree = self._find_first_treeview(self.current_view_instance)
        if tree is None:
            messagebox.showwarning('提示', '当前页面没有可导出的列表')
            return
        path = filedialog.asksaveasfilename(
            title='导出当前列表',
            defaultextension='.csv',
            filetypes=[('CSV 文件', '*.csv'), ('所有文件', '*.*')],
            initialfile=f'{self.current_view or "current"}_list.csv',
        )
        if not path:
            return
        try:
            count = export_treeview_to_csv(path, tree)
        except Exception as exc:
            messagebox.showerror('错误', f'导出失败: {exc}')
            return
        messagebox.showinfo('完成', f'已导出 {count} 条当前列表记录')

    def _find_first_treeview(self, view):
        if view is not None:
            for value in vars(view).values():
                if isinstance(value, ttk.Treeview):
                    return value
        for child in self.content_frame.winfo_children():
            tree = self._find_treeview_widget(child)
            if tree is not None:
                return tree
        return None

    def _find_treeview_widget(self, widget):
        if isinstance(widget, ttk.Treeview):
            return widget
        for child in widget.winfo_children():
            found = self._find_treeview_widget(child)
            if found is not None:
                return found
        return None

    def run(self):
        self.root.mainloop()
