# ============================================================
# 合同上传对话框
# 支持文件选择、预览、触发 OCR 识别流程
# ============================================================

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import os
import shutil
from datetime import datetime


UPLOAD_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'data', 'files')


class UploadDialog:
    """合同文件上传对话框"""

    def __init__(self, parent: tk.Toplevel):
        self.parent = parent
        self.file_path = None

        # 主框架
        main = ttk.Frame(parent, padding=20)
        main.pack(fill=tk.BOTH, expand=True)

        # 标题
        ttk.Label(main, text='上传合同文件', font=('Microsoft YaHei', 14, 'bold')).pack(pady=(0, 15))

        # 文件选择区域
        ttk.Label(main, text='选择文件:').pack(anchor=tk.W)
        self.file_frame = ttk.Frame(main)
        self.file_frame.pack(fill=tk.X, pady=(2, 8))

        self.file_var = tk.StringVar()
        ttk.Entry(self.file_frame, textvariable=self.file_var, state='readonly').pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 5))
        ttk.Button(self.file_frame, text='浏览...', command=self.browse_file).pack(side=tk.RIGHT)

        # 文件信息
        self.info_frame = ttk.Frame(main)
        self.info_frame.pack(fill=tk.X, pady=5)
        self.info_labels = {}
        for label_text in ['文件名', '大小', '类型', '路径']:
            ttk.Label(self.info_frame, text=f'{label_text}: ').grid(row=len(self.info_labels), column=0, sticky=tk.W)
            lbl = ttk.Label(self.info_frame, text='-')
            lbl.grid(row=len(self.info_labels), column=1, sticky=tk.W)
            self.info_labels[label_text] = lbl

        # 识别模式选择
        ttk.Label(main, text='识别方式:').pack(anchor=tk.W, pady=(10, 2))
        self.recognize_mode = tk.StringVar(value='auto')
        ttk.Radiobutton(main, text='自动识别 + 人工确认', variable=self.recognize_mode, value='auto').pack(anchor=tk.W)
        ttk.Radiobutton(main, text='仅上传，不识别', variable=self.recognize_mode, value='manual').pack(anchor=tk.W)

        # 按钮
        btn_frame = ttk.Frame(main)
        btn_frame.pack(fill=tk.X, pady=(15, 0))
        ttk.Button(btn_frame, text='上传并识别', command=self.upload_and_process).pack(side=tk.RIGHT, padx=(5, 0))
        ttk.Button(btn_frame, text='取消', command=parent.destroy).pack(side=tk.RIGHT)

    def browse_file(self):
        """浏览选择文件"""
        filetypes = [
            ('合同文件', '*.pdf *.doc *.docx *.xls *.xlsx *.txt *.jpg *.png *.tif'),
            ('PDF', '*.pdf'),
            ('Word', '*.doc *.docx'),
            ('Excel', '*.xls *.xlsx'),
            ('图片', '*.jpg *.jpeg *.png *.tif'),
            ('所有文件', '*.*')
        ]
        path = filedialog.askopenfilename(filetypes=filetypes)
        if path:
            self.file_path = path
            self.file_var.set(path)
            self.update_file_info(path)

    def update_file_info(self, path: str):
        """更新文件信息显示"""
        try:
            size = os.path.getsize(path)
            size_str = f'{size / 1024:.1f} KB' if size < 1024 * 1024 else f'{size / (1024 * 1024):.1f} MB'
        except OSError:
            size_str = '未知'

        ext = os.path.splitext(path)[1].lower()
        type_map = {'.pdf': 'PDF', '.doc': 'Word', '.docx': 'Word', '.xls': 'Excel',
                    '.xlsx': 'Excel', '.txt': '文本', '.jpg': '图片', '.jpeg': '图片',
                    '.png': '图片', '.tif': '图片'}
        file_type = type_map.get(ext, ext.upper()[1:])

        self.info_labels['文件名'].config(text=os.path.basename(path))
        self.info_labels['大小'].config(text=size_str)
        self.info_labels['类型'].config(text=file_type)
        self.info_labels['路径'].config(text=path)

    def upload_and_process(self):
        """上传并处理文件"""
        if not self.file_path:
            messagebox.showwarning('警告', '请先选择文件！')
            return

        # 创建存档目录
        date_folder = datetime.now().strftime('%Y%m%d')
        target_dir = os.path.join(UPLOAD_DIR, date_folder)
        os.makedirs(target_dir, exist_ok=True)

        # 复制文件
        filename = os.path.basename(self.file_path)
        target_path = os.path.join(target_dir, filename)

        # 处理重名
        base, ext = os.path.splitext(filename)
        counter = 1
        while os.path.exists(target_path):
            target_path = os.path.join(target_dir, f'{base}_{counter}{ext}')
            counter += 1

        shutil.copy2(self.file_path, target_path)

        # TODO: 触发 OCR 识别流程
        if self.recognize_mode.get() == 'auto':
            messagebox.showinfo('提示', f'文件已保存至:\n{target_path}\n\nOCR 识别功能开发中...')
        else:
            messagebox.showinfo('成功', f'文件已保存至:\n{target_path}')

        self.parent.destroy()
