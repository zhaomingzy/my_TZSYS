# ============================================================
# 项目分期台账 - 增删改查页面
# ============================================================

import tkinter as tk
from tkinter import ttk, messagebox
import sqlite3
from src.models.db_manager import db
from src.views.ui_theme import add_horizontal_scrollbar, autofit_treeview_columns


class ProjectPeriodView:
    """项目分期台账管理页面"""

    STATUS_LABELS = {1: '在建', 2: '完工', 3: '终止'}
    STATUS_VALUES = {label: value for value, label in STATUS_LABELS.items()}

    def __init__(self, parent):
        self.parent = parent
        self.current_id = None

        # 主框架
        main = ttk.Frame(parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        # 上半部分：表单
        form_frame = ttk.LabelFrame(main, text='项目分期信息', padding=10)
        form_frame.pack(fill=tk.X, pady=(0, 10))

        grid = ttk.Frame(form_frame)
        grid.pack(fill=tk.X)

        self.fields = {}
        labels = [
            ('项目名称', 0, 0), ('分期名称', 0, 1), ('项目分期编码', 1, 0),
            ('项目状态', 1, 1), ('备注', 2, 0)
        ]
        for (label_text, row, col) in labels:
            ttk.Label(grid, text=label_text + ':').grid(row=row, column=col*2, sticky=tk.E, padx=5, pady=3)
            entry = ttk.Entry(grid, width=30)
            entry.grid(row=row, column=col*2+1, padx=5, pady=3)
            self.fields[label_text] = entry

        # 状态下拉框
        self.status_combo = ttk.Combobox(grid, width=28, state='readonly')
        self.status_combo['values'] = tuple(self.STATUS_VALUES.keys())
        self.status_combo.set('在建')
        self.status_combo.grid(row=1, column=3, padx=5, pady=3)
        self.fields['项目状态'] = self.status_combo

        # 按钮行
        btn_frame = ttk.Frame(form_frame)
        btn_frame.pack(fill=tk.X, pady=(10, 0))

        ttk.Button(btn_frame, text='新增', command=self.on_add).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='保存', command=self.on_save).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='编辑', command=self.on_edit).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=2)

        # 下半部分：数据列表
        list_frame = ttk.LabelFrame(main, text='项目分期列表', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        columns = ('project_period_id', 'project_name', 'period_name', 'project_period_code', 'project_period_status')
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=8, selectmode='browse')
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.tree.heading('project_period_id', text='分期ID')
        self.tree.heading('project_name', text='项目名称')
        self.tree.heading('period_name', text='分期名称')
        self.tree.heading('project_period_code', text='项目编码')
        self.tree.heading('project_period_status', text='状态')

        self.tree.column('project_period_id', width=60)
        self.tree.column('project_name', width=150)
        self.tree.column('period_name', width=120)
        self.tree.column('project_period_code', width=120)
        self.tree.column('project_period_status', width=80)
        self.tree['displaycolumns'] = tuple(
            column for column in columns if column != 'project_period_id'
        )

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scrollbar.set)
        add_horizontal_scrollbar(list_frame, self.tree)

        self.tree.bind('<<TreeviewSelect>>', self.on_select)

        self.refresh()

    def refresh(self):
        """刷新列表"""
        for item in self.tree.get_children():
            self.tree.delete(item)
        rows = db.execute_query('SELECT * FROM project_period ORDER BY project_period_id DESC')
        for r in rows:
            self.tree.insert('', tk.END, values=(
                r['project_period_id'], r['project_name'], r['period_name'],
                r['project_period_code'], self.STATUS_LABELS.get(r['project_period_status'], '?')
            ))
        autofit_treeview_columns(self.tree)

    def on_select(self, event):
        """选中行时填充表单"""
        selection = self.tree.selection()
        if not selection:
            return
        item = self.tree.item(selection[0])
        vals = item['values']
        self.current_id = vals[0]
        row = db.get_project_period(self.current_id)
        if not row:
            messagebox.showwarning('提示', '选中的项目分期不存在，请刷新后重试')
            self.current_id = None
            return
        self.clear_form()
        self.fields['项目名称'].insert(0, row['project_name'] or '')
        self.fields['分期名称'].insert(0, row['period_name'] or '')
        self.fields['项目分期编码'].insert(0, row['project_period_code'] or '')
        self.status_combo.set(self.STATUS_LABELS.get(row['project_period_status'], '在建'))
        self.fields['备注'].insert(0, row['remark'] or '')

    def clear_form(self):
        """清空表单"""
        for entry in self.fields.values():
            if isinstance(entry, ttk.Entry):
                entry.delete(0, tk.END)

    def on_add(self):
        """新增模式"""
        self.current_id = None
        self.clear_form()
        self.status_combo.set('在建')

    def on_edit(self):
        """编辑模式"""
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条记录')
            return

    def on_save(self):
        """保存数据"""
        project_name = self.fields['项目名称'].get().strip()
        if not project_name:
            messagebox.showwarning('提示', '项目名称不能为空')
            return

        data = {
            'project_name': project_name,
            'period_name': self.fields['分期名称'].get().strip(),
            'project_period_code': self.fields['项目分期编码'].get().strip(),
            'project_period_status': self.STATUS_VALUES.get(self.status_combo.get(), 1),
            'remark': self.fields['备注'].get().strip(),
        }

        if db.project_period_code_exists(data['project_period_code'], self.current_id):
            if not messagebox.askyesno('编码重复', '项目分期编码已存在，仍要保存吗？'):
                return

        try:
            if self.current_id:
                # 更新
                sql = '''UPDATE project_period
                         SET project_name=?, period_name=?, project_period_code=?,
                             project_period_status=?, remark=?, updated_at=CURRENT_TIMESTAMP
                         WHERE project_period_id=?'''
                db.execute_write(sql, (
                    data['project_name'], data['period_name'], data['project_period_code'],
                    data['project_period_status'], data['remark'], self.current_id
                ))
                messagebox.showinfo('成功', '记录已更新')
            else:
                # 新增
                sql = '''INSERT INTO project_period (project_name, period_name, project_period_code,
                         project_period_status, remark) VALUES (?, ?, ?, ?, ?)'''
                db.execute_write(sql, (
                    data['project_name'], data['period_name'], data['project_period_code'],
                    data['project_period_status'], data['remark']
                ))
                messagebox.showinfo('成功', '记录已添加')
        except Exception as e:
            messagebox.showerror('错误', f'保存失败: {e}')
            return

        self.refresh()
        self.current_id = None

    def on_delete(self):
        """删除记录"""
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条记录')
            return
        row = db.get_project_period(self.current_id)
        display_name = row['project_name'] if row else f'ID {self.current_id}'
        if messagebox.askyesno('确认', f'确定要删除项目分期“{display_name}”吗？已有合同引用时将无法删除。'):
            try:
                db.execute_write('DELETE FROM project_period WHERE project_period_id = ?', (self.current_id,))
            except sqlite3.IntegrityError:
                messagebox.showerror('无法删除', '该项目分期已被合同或业务台账引用，不能删除。')
                return
            messagebox.showinfo('成功', '记录已删除')
            self.refresh()
            self.current_id = None
            self.clear_form()
