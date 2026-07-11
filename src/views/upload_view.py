# ============================================================
# 合同上传对话框
# 支持文件选择、预览、触发 OCR 识别流程
# ============================================================

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import os

from src.models.attachment_manager import create_attachment_record, get_file_metadata
from src.models.contract_recognizer import recognize_contract_file


class UploadDialog:
    """合同文件上传对话框"""

    def __init__(self, parent: tk.Toplevel, related_table='unlinked_upload', related_id=None):
        self.parent = parent
        self.file_path = None
        self.related_table = related_table
        self.related_id = related_id
        self.attachment = None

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
        self.recognize_mode = tk.StringVar(value='upload_only')
        ttk.Radiobutton(main, text='仅上传，不识别', variable=self.recognize_mode, value='upload_only').pack(anchor=tk.W)
        ttk.Radiobutton(main, text='上传并识别', variable=self.recognize_mode, value='auto_recognize').pack(anchor=tk.W)

        # 按钮
        btn_frame = ttk.Frame(main)
        btn_frame.pack(fill=tk.X, pady=(15, 0))
        ttk.Button(btn_frame, text='上传', command=self.upload_and_process).pack(side=tk.RIGHT, padx=(5, 0))
        ttk.Button(btn_frame, text='取消', command=parent.destroy).pack(side=tk.RIGHT)

    def browse_file(self):
        """浏览选择文件"""
        filetypes = [
            ('合同文件', '*.pdf *.docx'),
            ('PDF', '*.pdf'),
            ('Word', '*.docx'),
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
            metadata = get_file_metadata(path)
            size = metadata['file_size']
            size_str = f'{size / 1024:.1f} KB' if size < 1024 * 1024 else f'{size / (1024 * 1024):.1f} MB'
            file_type = metadata['file_type']
        except OSError:
            size_str = '未知'
            file_type = ''

        self.info_labels['文件名'].config(text=os.path.basename(path))
        self.info_labels['大小'].config(text=size_str)
        self.info_labels['类型'].config(text=file_type)
        self.info_labels['路径'].config(text=path)

    def upload_and_process(self):
        """上传并处理文件"""
        if not self.file_path:
            messagebox.showwarning('警告', '请先选择文件！')
            return

        try:
            self.attachment = create_attachment_record(
                self.file_path,
                related_table=self.related_table,
                related_id=self.related_id,
                description='上传并识别' if self.recognize_mode.get() == 'auto_recognize' else '仅上传，不识别',
            )
        except Exception as e:
            messagebox.showerror('错误', f'上传失败: {e}')
            return

        target_path = self.attachment['file_path']
        if self.recognize_mode.get() == 'auto_recognize':
            try:
                recognized = recognize_contract_file(target_path)
            except Exception as exc:
                messagebox.showwarning('识别未完成', f'文件已入库并保存至:\n{target_path}\n\n{exc}')
            else:
                if recognized:
                    summary = '\n'.join(f'{key}: {value}' for key, value in recognized.items())
                    messagebox.showinfo('识别完成', f'文件已入库并保存至:\n{target_path}\n\n识别结果:\n{summary}')
                else:
                    messagebox.showinfo('识别结果', f'文件已入库并保存至:\n{target_path}\n\n未识别到可用字段。')
        else:
            messagebox.showinfo('成功', f'文件已入库并保存至:\n{target_path}')

        self.parent.destroy()
