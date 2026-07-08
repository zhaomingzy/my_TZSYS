# ============================================================
# 主窗口 - 4 块布局
# ============================================================

import tkinter as tk
from tkinter import ttk, messagebox
from src.views.project_period_view import ProjectPeriodView
from src.views.contract_master_view import ContractMasterView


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
        self.search_var.trace_add('write', self.on_search)
        ttk.Entry(self.toolbar, textvariable=self.search_var, width=40).pack(side=tk.LEFT, padx=10)
        ttk.Label(self.toolbar, text='搜索...').pack(side=tk.LEFT)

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
        self.switch_view('project_period')

    def switch_view(self, view_key):
        """切换视图"""
        # 清除旧视图
        for child in self.content_frame.winfo_children():
            child.destroy()

        if view_key == 'project_period':
            ProjectPeriodView(self.content_frame)
        elif view_key == 'contract':
            ContractMasterView(self.content_frame)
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
            messagebox.showinfo('提示', f'搜索功能开发中: {keyword}')

    def run(self):
        self.root.mainloop()
