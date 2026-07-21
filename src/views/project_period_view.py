# ============================================================
# 项目分期台账 - 主数据维护页面
# ============================================================

import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from src.models.db_manager import db
from src.views.ui_theme import add_horizontal_scrollbar, autofit_treeview_columns, flash_required_fields


class ProjectPeriodEntryDialog:
    """项目分期新增、编辑弹窗。"""

    STATUS_LABELS = {1: '在建', 2: '完工', 3: '终止'}
    STATUS_VALUES = {label: value for value, label in STATUS_LABELS.items()}

    def __init__(self, parent, on_saved, project_period_id=None):
        self.on_saved = on_saved
        self.project_period_id = project_period_id

        self.window = tk.Toplevel(parent)
        self.window.title('编辑项目分期' if project_period_id else '新建项目分期')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.resizable(False, False)

        form = ttk.LabelFrame(self.window, text='项目分期信息', padding=12)
        form.pack(fill=tk.BOTH, expand=True, padx=12, pady=12)

        self.fields = {}
        definitions = [
            ('项目名称', 0),
            ('分期名称', 1),
            ('项目分期编码', 2),
            ('备注', 4),
        ]
        for label, row in definitions:
            ttk.Label(form, text=f'{label}:').grid(row=row, column=0, sticky=tk.NE, padx=(0, 8), pady=5)
            if label == '备注':
                widget = tk.Text(form, width=42, height=4, wrap=tk.WORD)
            else:
                widget = ttk.Entry(form, width=44)
            widget.grid(row=row, column=1, sticky=tk.EW, pady=5)
            self.fields[label] = widget

        ttk.Label(form, text='项目状态:').grid(row=3, column=0, sticky=tk.E, padx=(0, 8), pady=5)
        self.status_combo = ttk.Combobox(form, values=tuple(self.STATUS_VALUES), width=41, state='readonly')
        self.status_combo.set('在建')
        self.status_combo.grid(row=3, column=1, sticky=tk.EW, pady=5)
        form.columnconfigure(1, weight=1)

        actions = ttk.Frame(self.window, padding=(12, 0, 12, 12))
        actions.pack(fill=tk.X)
        ttk.Button(actions, text='取消', command=self.window.destroy).pack(side=tk.RIGHT)
        ttk.Button(actions, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=(0, 6))

        if self.project_period_id:
            self.load_existing()

    def set_field_value(self, label, value):
        widget = self.fields[label]
        if isinstance(widget, tk.Text):
            widget.delete('1.0', tk.END)
            widget.insert('1.0', value)
        else:
            widget.delete(0, tk.END)
            widget.insert(0, value)

    def get_field_value(self, label):
        widget = self.fields[label]
        if isinstance(widget, tk.Text):
            return widget.get('1.0', 'end-1c').strip()
        return widget.get().strip()

    def load_existing(self):
        row = db.get_project_period(self.project_period_id)
        if not row:
            messagebox.showerror('错误', '未找到要编辑的项目分期记录', parent=self.window)
            self.window.destroy()
            return
        self.set_field_value('项目名称', row['project_name'] or '')
        self.set_field_value('分期名称', row['period_name'] or '')
        self.set_field_value('项目分期编码', row['project_period_code'] or '')
        self.set_field_value('备注', row['remark'] or '')
        self.status_combo.set(self.STATUS_LABELS.get(row['project_period_status'], '在建'))

    def on_save(self):
        project_name = self.get_field_value('项目名称')
        if not project_name:
            flash_required_fields([self.fields['项目名称']])
            return

        data = {
            'project_name': project_name,
            'period_name': self.get_field_value('分期名称'),
            'project_period_code': self.get_field_value('项目分期编码'),
            'project_period_status': self.STATUS_VALUES.get(self.status_combo.get(), 1),
            'remark': self.get_field_value('备注'),
        }
        if db.project_period_code_exists(data['project_period_code'], self.project_period_id):
            if not messagebox.askyesno('编码重复', '项目分期编码已存在，仍要保存吗？', parent=self.window):
                return

        try:
            if self.project_period_id:
                db.execute_write(
                    '''UPDATE project_period
                       SET project_name=?, period_name=?, project_period_code=?,
                           project_period_status=?, remark=?, updated_at=CURRENT_TIMESTAMP
                       WHERE project_period_id=?''',
                    (
                        data['project_name'], data['period_name'], data['project_period_code'],
                        data['project_period_status'], data['remark'], self.project_period_id,
                    ),
                )
                project_period_id = self.project_period_id
                success_message = '记录已更新'
            else:
                project_period_id = db.execute_write(
                    '''INSERT INTO project_period
                       (project_name, period_name, project_period_code, project_period_status, remark)
                       VALUES (?, ?, ?, ?, ?)''',
                    (
                        data['project_name'], data['period_name'], data['project_period_code'],
                        data['project_period_status'], data['remark'],
                    ),
                )
                success_message = '记录已添加'
        except Exception as exc:
            messagebox.showerror('错误', f'保存失败: {exc}', parent=self.window)
            return

        messagebox.showinfo('成功', success_message, parent=self.window)
        self.on_saved(project_period_id)
        self.window.destroy()


class ProjectPeriodView:
    """项目分期主数据管理页面。"""

    STATUS_LABELS = ProjectPeriodEntryDialog.STATUS_LABELS

    def __init__(self, parent):
        self.parent = parent
        self.current_id = None

        main = ttk.Frame(parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        detail_frame = ttk.LabelFrame(main, text='项目分期信息', padding=10)
        detail_frame.pack(fill=tk.X, pady=(0, 10))
        self.detail_vars = {label: tk.StringVar() for label in ('项目名称', '分期名称', '项目分期编码', '项目状态', '备注')}
        for row, label in enumerate(('项目名称', '分期名称', '项目分期编码', '项目状态', '备注')):
            column = 0 if row < 3 else 2
            detail_row = row if row < 3 else row - 3
            ttk.Label(detail_frame, text=f'{label}:').grid(row=detail_row, column=column, sticky=tk.NE, padx=(0, 6), pady=3)
            ttk.Label(detail_frame, textvariable=self.detail_vars[label], width=36, anchor=tk.W).grid(
                row=detail_row, column=column + 1, sticky=tk.EW, padx=(0, 16), pady=3
            )
        detail_frame.columnconfigure(1, weight=1)
        detail_frame.columnconfigure(3, weight=1)

        btn_frame = ttk.Frame(detail_frame)
        btn_frame.grid(row=3, column=0, columnspan=4, sticky=tk.W, pady=(10, 0))
        ttk.Button(btn_frame, text='新增', command=self.on_add).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='编辑', command=self.on_edit).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=2)

        list_frame = ttk.LabelFrame(main, text='项目分期列表', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)
        columns = ('project_period_id', 'project_name', 'period_name', 'project_period_code', 'project_period_status')
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=8, selectmode='browse')
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for column, label, width in (
            ('project_period_id', '分期ID', 60),
            ('project_name', '项目名称', 150),
            ('period_name', '分期名称', 120),
            ('project_period_code', '项目编码', 120),
            ('project_period_status', '状态', 80),
        ):
            self.tree.heading(column, text=label)
            self.tree.column(column, width=width)
        self.tree['displaycolumns'] = tuple(column for column in columns if column != 'project_period_id')
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scrollbar.set)
        add_horizontal_scrollbar(list_frame, self.tree)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)
        self.refresh()

    def refresh(self, select_id=None):
        for item in self.tree.get_children():
            self.tree.delete(item)
        rows = db.execute_query('SELECT * FROM project_period ORDER BY project_period_id DESC')
        selected_item = None
        for row in rows:
            item_id = self.tree.insert('', tk.END, values=(
                row['project_period_id'], row['project_name'], row['period_name'],
                row['project_period_code'], self.STATUS_LABELS.get(row['project_period_status'], '?'),
            ))
            if row['project_period_id'] == select_id:
                selected_item = item_id
        autofit_treeview_columns(self.tree)
        if selected_item:
            self.tree.selection_set(selected_item)
            self.tree.focus(selected_item)
            self.on_select()

    def on_select(self, _event=None):
        selection = self.tree.selection()
        if not selection:
            return
        values = self.tree.item(selection[0])['values']
        self.current_id = values[0]
        row = db.get_project_period(self.current_id)
        if not row:
            messagebox.showwarning('提示', '选中的项目分期不存在，请刷新后重试')
            self.current_id = None
            self.clear_detail()
            return
        self.detail_vars['项目名称'].set(row['project_name'] or '')
        self.detail_vars['分期名称'].set(row['period_name'] or '')
        self.detail_vars['项目分期编码'].set(row['project_period_code'] or '')
        self.detail_vars['项目状态'].set(self.STATUS_LABELS.get(row['project_period_status'], '在建'))
        self.detail_vars['备注'].set(row['remark'] or '')

    def clear_detail(self):
        for variable in self.detail_vars.values():
            variable.set('')

    def on_add(self):
        ProjectPeriodEntryDialog(self.parent, self.on_dialog_saved)

    def on_edit(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条记录')
            return
        ProjectPeriodEntryDialog(self.parent, self.on_dialog_saved, self.current_id)

    def on_dialog_saved(self, project_period_id):
        self.current_id = project_period_id
        self.refresh(select_id=project_period_id)

    def on_delete(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条记录')
            return
        row = db.get_project_period(self.current_id)
        display_name = row['project_name'] if row else f'ID {self.current_id}'
        if not messagebox.askyesno('确认', f'确定要删除项目分期“{display_name}”吗？已有合同引用时将无法删除。'):
            return
        try:
            db.execute_write('DELETE FROM project_period WHERE project_period_id = ?', (self.current_id,))
        except sqlite3.IntegrityError:
            messagebox.showerror('无法删除', '该项目分期已被合同或业务台账引用，不能删除。')
            return
        messagebox.showinfo('成功', '记录已删除')
        self.current_id = None
        self.clear_detail()
        self.refresh()
