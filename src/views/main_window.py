# ============================================================
# 主窗口 - 4 块布局
# ============================================================

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from src.utils.export_utils import export_treeview_to_csv
from src.views.project_period_view import ProjectPeriodView
from src.views.contract_master_view import ContractMasterView
from src.views.contract_non_cross_view import ContractNonCrossView
from src.views.contract_cross_view import ContractCrossView
from src.views.contract_supplement_view import ContractSupplementView
from src.views.contract_change_view import ContractChangeView
from src.views.contract_settlement_view import ContractSettlementView
from src.views.contract_payment_view import ContractPaymentView
from src.views.export_center_view import ExportCenterView
from src.views.search_view import SearchResultWindow
from src.views.ui_theme import apply_action_button_hierarchy, apply_app_style


class MainWindow:
    def __init__(self, root):
        self.root = root
        self.root.title('综合台账管理系统')
        self.root.geometry('1400x800')
        self.root.minsize(1080, 620)
        apply_app_style(self.root)
        self._setup_ui()

    def _setup_ui(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        # 顶部工具栏：品牌、核心入口和全局操作保持在同一视觉层级。
        self.toolbar = ttk.Frame(self.root, style='Toolbar.TFrame', padding=(18, 11))
        self.toolbar.grid(row=0, column=0, sticky='ew')
        self.toolbar.columnconfigure(3, weight=1)

        brand = ttk.Frame(self.toolbar, style='Toolbar.TFrame')
        brand.grid(row=0, column=0, rowspan=2, sticky='w', padx=(0, 24))
        ttk.Label(brand, text='综合台账管理系统', style='AppTitle.TLabel').pack(anchor='w')
        ttk.Label(brand, text='合同数据集中管理 · 过程记录可追溯', style='AppSubtitle.TLabel').pack(anchor='w', pady=(2, 0))

        self.btn_upload = ttk.Button(
            self.toolbar,
            text='批量识别导入',
            width=12,
            command=self.on_batch_recognize_import,
            style='Accent.TButton',
        )
        self.btn_upload.grid(row=0, column=1, rowspan=2, sticky='w', padx=(0, 16))

        self.search_var = tk.StringVar()
        self.search_entry = ttk.Entry(self.toolbar, textvariable=self.search_var, width=32)
        self.search_entry.grid(row=0, column=3, rowspan=2, sticky='ew', padx=(0, 6))
        self.search_entry.bind('<Return>', self.on_search)
        ttk.Button(self.toolbar, text='搜索', command=self.on_search, style='Primary.TButton').grid(row=0, column=4, rowspan=2, sticky='w', padx=(0, 12))
        ttk.Button(self.toolbar, text='导出合同', command=self.on_export_contracts).grid(row=0, column=5, rowspan=2, sticky='w', padx=(0, 6))
        ttk.Button(self.toolbar, text='导出当前', command=self.on_export_current_view).grid(row=0, column=6, rowspan=2, sticky='w')

        # 主体
        self.main_frame = ttk.Frame(self.root, padding=(14, 14, 14, 12))
        self.main_frame.grid(row=1, column=0, sticky='nsew')
        self.main_frame.columnconfigure(1, weight=1)
        self.main_frame.rowconfigure(0, weight=1)

        # 左侧导航
        self.nav_frame = ttk.Frame(self.main_frame, style='Nav.TFrame', padding=(8, 12))
        self.nav_frame.grid(row=0, column=0, sticky='ns', padx=(0, 14))
        ttk.Label(self.nav_frame, text='业务模块', style='NavTitle.TLabel').pack(anchor='w', padx=8, pady=(0, 8))

        nav_items = [
            ('合同台账', 'contract'),
            ('非跨期台账', 'non_cross'),
            ('跨期台账', 'cross'),
            ('补充合同', 'supplement'),
            ('变更签证', 'change'),
            ('结算台账', 'settlement'),
            ('产值付款', 'payment'),
            ('导出中心', 'export_center'),
            ('项目分期', 'project_period'),
        ]
        self.view_frames = {}
        self.nav_buttons = {}
        for label, key in nav_items:
            btn = ttk.Button(
                self.nav_frame,
                text=label,
                style='Nav.TButton',
                command=lambda k=key: self.switch_view(k),
            )
            btn.pack(fill=tk.X, pady=2)
            self.nav_buttons[key] = btn

        # 右侧内容区（标题固定，点击导航后只替换业务页面）
        self.content_frame = ttk.Frame(self.main_frame)
        self.content_frame.grid(row=0, column=1, sticky='nsew')
        self.content_frame.columnconfigure(0, weight=1)
        self.content_frame.rowconfigure(1, weight=1)
        self.content_title_var = tk.StringVar()
        self.content_hint_var = tk.StringVar()
        content_header = ttk.Frame(self.content_frame)
        content_header.grid(row=0, column=0, sticky='ew', pady=(0, 10))
        ttk.Label(content_header, textvariable=self.content_title_var, style='PageTitle.TLabel').pack(anchor='w')
        ttk.Label(content_header, textvariable=self.content_hint_var, style='PageHint.TLabel').pack(anchor='w', pady=(2, 0))
        self.content_body = ttk.Frame(self.content_frame)
        self.content_body.grid(row=1, column=0, sticky='nsew')

        # 默认进入高频业务模块，项目分期作为低频主数据维护入口放在导航底部。
        self.current_view = None
        self.current_view_instance = None
        self.switch_view('contract')

    def switch_view(self, view_key):
        """切换视图"""
        # 清除旧视图
        for child in self.content_body.winfo_children():
            child.destroy()

        page_meta = {
            'project_period': ('项目分期', '维护项目与分期基础信息，为各类合同台账提供归属依据。'),
            'contract': ('合同台账', '集中维护合同主档、履约状态与归档附件。'),
            'non_cross': ('非跨期台账', '查看非跨期合同的业务视图与金额汇总。'),
            'cross': ('跨期台账', '维护跨期合同及其项目分期分摊明细。'),
            'supplement': ('补充合同', '登记补充协议及其对合同金额的影响。'),
            'change': ('变更签证', '记录合同变更、签证内容和审批状态。'),
            'settlement': ('结算台账', '管理结算资料、金额与结算状态。'),
            'payment': ('产值付款', '跟踪付款申请、确认产值与支付进度。'),
            'export_center': ('导出中心', '选择合同汇总字段和筛选口径，预览确认后导出 CSV。'),
        }
        title, hint = page_meta.get(view_key, ('业务模块', ''))
        self.content_title_var.set(title)
        self.content_hint_var.set(hint)

        self.current_view_instance = None
        if view_key == 'project_period':
            self.current_view_instance = ProjectPeriodView(self.content_body)
        elif view_key == 'contract':
            self.current_view_instance = ContractMasterView(self.content_body)
        elif view_key == 'non_cross':
            self.current_view_instance = ContractNonCrossView(self.content_body)
        elif view_key == 'cross':
            self.current_view_instance = ContractCrossView(self.content_body)
        elif view_key == 'supplement':
            self.current_view_instance = ContractSupplementView(self.content_body)
        elif view_key == 'change':
            self.current_view_instance = ContractChangeView(self.content_body)
        elif view_key == 'settlement':
            self.current_view_instance = ContractSettlementView(self.content_body)
        elif view_key == 'payment':
            self.current_view_instance = ContractPaymentView(self.content_body)
        elif view_key == 'export_center':
            self.current_view_instance = ExportCenterView(self.content_body)
        else:
            # 未实现的页面显示占位
            ttk.Label(self.content_body, text=f'页面 [{view_key}] 开发中...',
                     font=('Microsoft YaHei', 14)).pack(expand=True)

        self.current_view = view_key
        for key, button in self.nav_buttons.items():
            button.configure(style='Active.Nav.TButton' if key == view_key else 'Nav.TButton')
        apply_action_button_hierarchy(self.content_body)

    def on_batch_recognize_import(self):
        """Open the contract-ledger batch import workflow from the toolbar."""
        self.switch_view('contract')
        self.current_view_instance.on_batch_recognize_import()

    def on_search(self, *args):
        keyword = self.search_var.get().strip()
        if keyword:
            SearchResultWindow(self.root, keyword)

    def on_export_contracts(self):
        self.switch_view('export_center')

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
        for child in self.content_body.winfo_children():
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
