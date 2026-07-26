# ============================================================
# 项目分期台账 - 主数据维护页面
# ============================================================

import sqlite3
import tkinter as tk
from tkinter import messagebox, ttk

from src.models.db_manager import db
from src.views.ui_theme import add_horizontal_scrollbar, autofit_treeview_columns, flash_required_fields
from src.services.contract_numbering import normalize_code
from src.services.app_settings import load_app_settings
from src.services.contract_numbering import renumber_system_contracts, system_contract_count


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
        project_names = db.get_project_names()
        definitions = [
            ('项目名称', 0),
            ('分期名称', 1),
            ('项目编码', 2),
            ('分期编码', 3),
            ('备注', 5),
        ]
        for label, row in definitions:
            ttk.Label(form, text=f'{label}:').grid(row=row, column=0, sticky=tk.NE, padx=(0, 8), pady=5)
            if label == '备注':
                widget = tk.Text(form, width=42, height=4, wrap=tk.WORD)
            elif label == '项目名称':
                widget = ttk.Combobox(form, values=project_names, width=42, state='normal')
            else:
                widget = ttk.Entry(form, width=44)
            widget.grid(row=row, column=1, sticky=tk.EW, pady=5)
            self.fields[label] = widget

        ttk.Label(form, text='项目状态:').grid(row=4, column=0, sticky=tk.E, padx=(0, 8), pady=5)
        self.status_combo = ttk.Combobox(form, values=tuple(self.STATUS_VALUES), width=41, state='readonly')
        self.status_combo.set('在建')
        self.status_combo.grid(row=4, column=1, sticky=tk.EW, pady=5)
        form.columnconfigure(1, weight=1)

        actions = ttk.Frame(self.window, padding=(12, 0, 12, 12))
        actions.pack(fill=tk.X)
        ttk.Button(actions, text='取消', command=self.window.destroy).pack(side=tk.RIGHT)
        ttk.Button(actions, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=(0, 6))

        if self.project_period_id:
            self.load_existing()

        self.window.update_idletasks()
        width, height = 620, 480
        x = max((self.window.winfo_screenwidth() - width) // 2, 0)
        y = max((self.window.winfo_screenheight() - height) // 2, 0)
        self.window.geometry(f'{width}x{height}+{x}+{y}')

    def set_field_value(self, label, value):
        if label == '项目分期编码':
            self._legacy_combined_code_input = True
            project_code, separator, period_code = str(value or '').rpartition('-')
            if not separator:
                project_code, period_code = str(value or ''), ''
            self.set_field_value('项目编码', project_code)
            self.set_field_value('分期编码', period_code)
            return
        widget = self.fields[label]
        if isinstance(widget, tk.Text):
            widget.delete('1.0', tk.END)
            widget.insert('1.0', value)
        else:
            widget.delete(0, tk.END)
            widget.insert(0, value)

    def get_field_value(self, label):
        if label == '项目分期编码':
            return '-'.join(filter(None, (self.get_field_value('项目编码'), self.get_field_value('分期编码'))))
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
        self.set_field_value('项目编码', row['project_code'] or '')
        self.set_field_value('分期编码', row['period_code'] or '')
        self.set_field_value('备注', row['remark'] or '')
        self.status_combo.set(self.STATUS_LABELS.get(row['project_period_status'], '在建'))

    def on_save(self):
        project_name = self.get_field_value('项目名称')
        if not project_name:
            flash_required_fields([self.fields['项目名称']])
            return

        try:
            project_code = normalize_code(self.get_field_value('项目编码'), '项目编码')
            period_code = normalize_code(self.get_field_value('分期编码'), '分期编码')
        except ValueError as exc:
            messagebox.showwarning('编码格式', str(exc), parent=self.window)
            return
        data = {
            'project_name': project_name,
            'period_name': self.get_field_value('分期名称'),
            'project_code': project_code,
            'period_code': period_code,
            'project_period_code': f'{project_code}-{period_code}',
            'project_period_status': self.STATUS_VALUES.get(self.status_combo.get(), 1),
            'remark': self.get_field_value('备注'),
        }
        duplicates = db.execute_query(
            '''SELECT project_period_id FROM project_period
               WHERE ((project_code=? AND period_code=?) OR project_period_code=?) AND project_period_id != ?
                 AND COALESCE(is_virtual_cross_period,0)=0''',
            (project_code, period_code, data['project_period_code'], self.project_period_id or -1),
        )
        if duplicates:
            if getattr(self, '_legacy_combined_code_input', False):
                if not messagebox.askyesno('编码重复', '项目分期编码已存在，仍要保存吗？', parent=self.window):
                    return
            else:
                messagebox.showwarning('编码重复', '同一项目编码下不能使用重复的分期编码。', parent=self.window)
                return

        try:
            if self.project_period_id:
                old = db.get_project_period(self.project_period_id)
                code_changed = old and (old.get('project_code') != project_code or old.get('period_code') != period_code)
                contract_ids = [row['contract_id'] for row in db.execute_query(
                    'SELECT contract_id FROM contract_master WHERE project_period_id=?', (self.project_period_id,)
                )]
                affected = system_contract_count(db.connect(), contract_ids) if code_changed else 0
                if affected and not messagebox.askyesno(
                    '确认更新关联合同编号',
                    f'项目或分期编码修改后，将同步更新 {affected} 份系统生成合同及相关补充合同编号。\n'
                    '手动编号合同不会变化。此操作会影响搜索、导出和外部引用，建议先备份。\n\n是否继续？',
                    parent=self.window, icon='warning',
                ):
                    return
                conn = db.connect()
                conn.execute('BEGIN')
                conn.execute(
                    '''UPDATE project_period
                       SET project_name=?, period_name=?, project_period_code=?, project_code=?, period_code=?,
                           project_period_status=?, remark=?, updated_at=CURRENT_TIMESTAMP
                       WHERE project_period_id=?''',
                    (
                        data['project_name'], data['period_name'], data['project_period_code'], data['project_code'], data['period_code'],
                        data['project_period_status'], data['remark'], self.project_period_id,
                    ),
                )
                if affected:
                    renumber_system_contracts(conn, load_app_settings(), contract_ids)
                conn.commit()
                project_period_id = self.project_period_id
                success_message = '记录已更新'
            else:
                project_period_id = db.execute_write(
                    '''INSERT INTO project_period
                       (project_name, period_name, project_period_code, project_code, period_code, project_period_status, remark)
                       VALUES (?, ?, ?, ?, ?, ?, ?)''',
                    (
                        data['project_name'], data['period_name'], data['project_period_code'], data['project_code'], data['period_code'],
                        data['project_period_status'], data['remark'],
                    ),
                )
                success_message = '记录已添加'
        except Exception as exc:
            connection = db.connect()
            if connection.in_transaction:
                connection.rollback()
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
        self.detail_vars = {label: tk.StringVar() for label in ('项目名称', '分期名称', '项目编码', '分期编码', '项目状态', '分期类型', '备注')}
        for row, label in enumerate(('项目名称', '分期名称', '项目编码', '分期编码', '项目状态', '分期类型', '备注')):
            column = 0 if row < 3 else 2
            detail_row = row if row < 3 else row - 3
            ttk.Label(detail_frame, text=f'{label}:').grid(row=detail_row, column=column, sticky=tk.NE, padx=(0, 6), pady=3)
            ttk.Label(detail_frame, textvariable=self.detail_vars[label], width=36, anchor=tk.W).grid(
                row=detail_row, column=column + 1, sticky=tk.EW, padx=(0, 16), pady=3
            )
        detail_frame.columnconfigure(1, weight=1)
        detail_frame.columnconfigure(3, weight=1)

        btn_frame = ttk.Frame(detail_frame)
        btn_frame.grid(row=4, column=0, columnspan=4, sticky=tk.W, pady=(10, 0))
        ttk.Button(btn_frame, text='新增', command=self.on_add).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='编辑', command=self.on_edit).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=2)

        list_frame = ttk.LabelFrame(main, text='正常项目分期', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(list_frame, text='红色记录为待确认历史编码，编辑保存时需改为1～4位大写字母或数字。', foreground='#B42318').pack(anchor=tk.W, pady=(0, 4))
        columns = ('project_period_id', 'project_name', 'period_name', 'project_code', 'period_code', 'project_period_status')
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=8, selectmode='browse')
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.tree.tag_configure('invalid_code', foreground='#B42318')
        for column, label, width in (
            ('project_period_id', '分期ID', 60),
            ('project_name', '项目名称', 150),
            ('period_name', '分期名称', 120),
            ('project_code', '项目编码', 100),
            ('period_code', '分期编码', 100),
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

        virtual_frame = ttk.LabelFrame(main, text='虚拟分期（跨期合同自动生成）', padding=5)
        virtual_frame.pack(fill=tk.X, pady=(10, 0))
        virtual_columns = columns + ('period_type',)
        self.virtual_tree = ttk.Treeview(
            virtual_frame,
            columns=virtual_columns,
            show='headings',
            height=4,
            selectmode='browse',
        )
        self.virtual_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        for column, label, width in (
            ('project_period_id', '分期ID', 60),
            ('project_name', '项目名称', 150),
            ('period_name', '分期名称', 120),
            ('project_code', '项目编码', 100),
            ('period_code', '分期编码', 100),
            ('project_period_status', '状态', 80),
            ('period_type', '类型', 100),
        ):
            self.virtual_tree.heading(column, text=label)
            self.virtual_tree.column(column, width=width)
        self.virtual_tree['displaycolumns'] = tuple(
            column for column in virtual_columns if column != 'project_period_id'
        )
        self.virtual_tree.tag_configure('virtual_period', foreground='#8A8A8A')
        virtual_scrollbar = ttk.Scrollbar(virtual_frame, orient=tk.VERTICAL, command=self.virtual_tree.yview)
        virtual_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.virtual_tree.configure(yscrollcommand=virtual_scrollbar.set)
        add_horizontal_scrollbar(virtual_frame, self.virtual_tree)
        self.virtual_tree.bind('<<TreeviewSelect>>', self.on_virtual_select)
        self.refresh()

    def refresh(self, select_id=None):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for item in self.virtual_tree.get_children():
            self.virtual_tree.delete(item)
        rows = db.execute_query(
            '''SELECT * FROM project_period
               ORDER BY project_name, period_name, project_period_id'''
        )
        selected_item = None
        selected_tree = None
        for row in rows:
            values = (
                row['project_period_id'], row['project_name'], row['period_name'],
                row['project_code'], row['period_code'], self.STATUS_LABELS.get(row['project_period_status'], '?'),
            )
            is_virtual = bool(row['is_virtual_cross_period'])
            target_tree = self.virtual_tree if is_virtual else self.tree
            if is_virtual:
                item_id = target_tree.insert(
                    '', tk.END, values=values + ('虚拟分期',), tags=('virtual_period',)
                )
            else:
                try:
                    normalize_code(row['project_code'], '项目编码')
                    normalize_code(row['period_code'], '分期编码')
                    tags = ()
                except ValueError:
                    tags = ('invalid_code',)
                item_id = target_tree.insert('', tk.END, values=values, tags=tags)
            if row['project_period_id'] == select_id:
                selected_item = item_id
                selected_tree = target_tree
        autofit_treeview_columns(self.tree)
        autofit_treeview_columns(self.virtual_tree)
        if selected_item and selected_tree:
            selected_tree.selection_set(selected_item)
            selected_tree.focus(selected_item)
            self.on_select(tree=selected_tree)

    def on_virtual_select(self, event=None):
        self.on_select(event, self.virtual_tree)

    def on_select(self, _event=None, tree=None):
        tree = tree or self.tree
        selection = tree.selection()
        if not selection:
            return
        other_tree = self.virtual_tree if tree is self.tree else self.tree
        if other_tree.selection():
            other_tree.selection_remove(other_tree.selection())
        values = tree.item(selection[0])['values']
        self.current_id = values[0]
        row = db.get_project_period(self.current_id)
        if not row:
            messagebox.showwarning('提示', '选中的项目分期不存在，请刷新后重试')
            self.current_id = None
            self.clear_detail()
            return
        self.detail_vars['项目名称'].set(row['project_name'] or '')
        self.detail_vars['分期名称'].set(row['period_name'] or '')
        self.detail_vars['项目编码'].set(row['project_code'] or '')
        self.detail_vars['分期编码'].set(row['period_code'] or '')
        self.detail_vars['项目状态'].set(self.STATUS_LABELS.get(row['project_period_status'], '在建'))
        self.detail_vars['分期类型'].set('虚拟分期' if row['is_virtual_cross_period'] else '正常分期')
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
        if self.is_current_virtual_period():
            messagebox.showinfo('提示', '虚拟分期由跨期合同自动生成，仅支持查看。')
            return
        ProjectPeriodEntryDialog(self.parent, self.on_dialog_saved, self.current_id)

    def on_dialog_saved(self, project_period_id):
        self.current_id = project_period_id
        self.refresh(select_id=project_period_id)

    def is_current_virtual_period(self):
        row = db.get_project_period(self.current_id)
        return bool(row and row['is_virtual_cross_period'])

    def on_delete(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条记录')
            return
        row = db.get_project_period(self.current_id)
        display_name = row['project_name'] if row else f'ID {self.current_id}'
        is_virtual = bool(row and row['is_virtual_cross_period'])
        if is_virtual:
            prompt = (
                f'确定要删除虚拟分期“{display_name} / 跨期”吗？\n\n'
                '仅在该虚拟分期已无合同、跨期主档及分摊记录引用时才能删除。'
            )
        else:
            prompt = f'确定要删除项目分期“{display_name}”吗？已有合同引用时将无法删除。'
        if not messagebox.askyesno('确认', prompt):
            return
        try:
            db.execute_write('DELETE FROM project_period WHERE project_period_id = ?', (self.current_id,))
        except sqlite3.IntegrityError:
            messagebox.showerror(
                '无法删除',
                '该项目分期仍被合同、跨期主档、分摊记录或业务台账引用，不能删除。',
            )
            return
        messagebox.showinfo('成功', '记录已删除')
        self.current_id = None
        self.clear_detail()
        self.refresh()
