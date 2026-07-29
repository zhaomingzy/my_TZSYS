# ============================================================
# 项目分期台账 - 主数据维护页面
# ============================================================

import sqlite3
import re
import tkinter as tk
from tkinter import messagebox, ttk

from src.models.db_manager import db
from src.views.dialog_positioning import create_centered_toplevel
from src.views.ui_theme import add_horizontal_scrollbar, autofit_treeview_columns, flash_required_fields
from src.services.contract_numbering import normalize_code
from src.services.app_settings import load_app_settings
from src.services.contract_numbering import renumber_system_contracts, system_contract_count
from src.services.project_period_migration import (
    analyze_project_period_deletion,
    migrate_and_delete_project_period,
    migration_summary_lines,
)

AREA_LABELS = (
    ('用地面积', 'land_area'), ('总建筑面积', 'total_building_area'),
    ('地上建筑面积', 'above_ground_area'), ('地下建筑面积', 'underground_area'),
    ('计容面积', 'floor_area'), ('可售面积', 'saleable_area'), ('不可售面积', 'unsaleable_area'),
)

PROJECT_COLUMNS = (
    ('project_id', '项目ID', 60),
    ('project_name', '项目名称', 180),
    ('project_code', '项目编码', 100),
    ('far', '容积率', 90),
)
CODE_HINT = '仅可填入1~4位大写字母和数字'
DETAIL_COLUMNS = 3
PROJECT_DETAIL_ROWS = 9
DETAIL_ROW_HEIGHT = 25
for _prefix, _title in (('total', '项目总'), ('existing', '已有'), ('pending', '待建')):
    PROJECT_COLUMNS += tuple(
        (f'{_prefix}_{key}', f'{_title}{label.replace("面积", "")}', 110)
        for label, key in AREA_LABELS
    )


def restrict_code_entry(entry):
    """Limit code input before save; backend validation remains authoritative."""
    validator = entry.register(lambda value: not value or bool(re.fullmatch(r'[A-Z0-9]{0,4}', value)))
    entry.configure(validate='key', validatecommand=(validator, '%P'))


class ProjectEntryDialog:
    """项目总指标维护弹窗。"""

    def __init__(self, parent, on_saved, project_id=None):
        self.on_saved, self.project_id = on_saved, project_id
        self.window = create_centered_toplevel(parent)
        self.window.title('编辑项目' if project_id else '新增项目')
        self.window.transient(parent.winfo_toplevel())
        self.window.grab_set()
        self.window.minsize(720, 640)
        self.actions = ttk.Frame(self.window, padding=(12, 8, 12, 12))
        self.actions.pack(side=tk.BOTTOM, fill=tk.X)
        ttk.Button(self.actions, text='取消', command=self.window.destroy).pack(side=tk.RIGHT)
        ttk.Button(self.actions, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=(0, 6))
        form = ttk.LabelFrame(self.window, text='项目总指标（m²）', padding=12)
        form.pack(side=tk.TOP, fill=tk.BOTH, expand=True, padx=12, pady=12)
        self.fields = {}
        for row, (label, key) in enumerate((('项目名称', 'project_name'), ('项目编码', 'project_code')) + AREA_LABELS):
            ttk.Label(form, text=f'{label}:').grid(row=row, column=0, sticky=tk.E, padx=(0, 8), pady=4)
            entry = ttk.Entry(form, width=42)
            entry.grid(row=row, column=1, sticky=tk.EW, pady=4)
            self.fields[key] = entry
            if key == 'project_code':
                restrict_code_entry(entry)
                ttk.Label(form, text=CODE_HINT, foreground='#8A8A8A').grid(row=row, column=2, sticky=tk.W, padx=(8, 0))
        ttk.Label(form, text='备注:').grid(row=9, column=0, sticky=tk.NE, padx=(0, 8), pady=4)
        self.remark = tk.Text(form, width=40, height=3)
        self.remark.grid(row=9, column=1, sticky=tk.EW, pady=4)
        form.columnconfigure(1, weight=1)
        if project_id:
            row = db.get_project(project_id)
            for key, widget in self.fields.items():
                widget.insert(0, '' if row[key] is None else str(row[key]))
            self.remark.insert('1.0', row['remark'] or '')
        self.window.update_idletasks()
        width, height = 720, 640
        self.window.geometry(f'{width}x{height}+{max((self.window.winfo_screenwidth()-width)//2, 0)}+{max((self.window.winfo_screenheight()-height)//2, 0)}')

    def on_save(self):
        data = {key: widget.get().strip() for key, widget in self.fields.items()}
        data['remark'] = self.remark.get('1.0', 'end-1c').strip()
        try:
            project_id = db.save_project(self.project_id, data)
        except ValueError as exc:
            messagebox.showwarning('项目指标校验', str(exc), parent=self.window)
            return
        messagebox.showinfo('成功', '项目已保存', parent=self.window)
        self.on_saved(project_id)
        self.window.destroy()


class ProjectPeriodEntryDialog:
    """项目分期新增、编辑弹窗。"""

    STATUS_LABELS = {1: '在建', 2: '完工', 3: '终止'}
    STATUS_VALUES = {label: value for value, label in STATUS_LABELS.items()}

    def __init__(self, parent, on_saved, project_period_id=None, project_id=None):
        self.on_saved = on_saved
        self.project_period_id = project_period_id
        self.project_id = project_id
        self.selected_project_name = None
        self.selected_project_code = None

        self.window = create_centered_toplevel(parent)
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
            ('用地面积', 5), ('总建筑面积', 6), ('地上建筑面积', 7), ('地下建筑面积', 8),
            ('计容面积', 9), ('可售面积', 10), ('不可售面积', 11), ('备注', 12),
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
            if label in ('项目编码', '分期编码'):
                restrict_code_entry(widget)
                ttk.Label(form, text=CODE_HINT, foreground='#8A8A8A').grid(row=row, column=2, sticky=tk.W, padx=(8, 0))

        self.fields['项目名称'].bind('<<ComboboxSelected>>', self.on_project_selected)

        ttk.Label(form, text='分期状态:').grid(row=4, column=0, sticky=tk.E, padx=(0, 8), pady=5)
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
        elif self.project_id:
            project = db.get_project(self.project_id)
            if project:
                self.set_field_value('项目名称', project['project_name'])
                self.set_field_value('项目编码', project['project_code'])
                self.fields['项目名称'].configure(state='disabled')
                self.fields['项目编码'].configure(state='disabled')

        self.window.update_idletasks()
        width, height = 620, 700
        x = max((self.window.winfo_screenwidth() - width) // 2, 0)
        y = max((self.window.winfo_screenheight() - height) // 2, 0)
        self.window.geometry(f'{width}x{height}+{x}+{y}')

    def on_project_selected(self, _event=None):
        """Fill the established code only when the user chooses an existing project."""
        project_name = self.get_field_value('项目名称')
        project_code = db.get_project_code_by_name(project_name)
        if not project_code:
            self.selected_project_name = None
            self.selected_project_code = None
            return
        self.set_field_value('项目编码', project_code)
        self.selected_project_name = project_name
        self.selected_project_code = project_code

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
        self.project_id = row['project_id'] or self.project_id
        for label, key in AREA_LABELS:
            self.set_field_value(label, '' if row[key] is None else str(row[key]))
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
        period_areas = {key: self.get_field_value(label) for label, key in AREA_LABELS}
        if self.project_id:
            try:
                db.validate_period_areas(self.project_id, period_areas, self.project_period_id)
            except ValueError as exc:
                messagebox.showwarning('分期指标校验', str(exc), parent=self.window)
                return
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

        update_existing_project_code = (
            not self.project_period_id
            and self.selected_project_name == project_name
            and self.selected_project_code
            and project_code != self.selected_project_code
        )
        if update_existing_project_code and not messagebox.askyesno(
            '更新项目编码',
            f'“{project_name}”当前项目编码为 {self.selected_project_code}，已改为 {project_code}。\n\n'
            '是否同步更新该项目所有分期的项目编码？\n选择“否”将取消本次新增。',
            parent=self.window,
            icon='warning',
        ):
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
                           land_area=?, total_building_area=?, above_ground_area=?, underground_area=?, floor_area=?,
                           saleable_area=?, unsaleable_area=?, project_period_status=?, remark=?, updated_at=CURRENT_TIMESTAMP
                       WHERE project_period_id=?''',
                    (
                        data['project_name'], data['period_name'], data['project_period_code'], data['project_code'], data['period_code'],
                        *[period_areas[key] or None for _label, key in AREA_LABELS], data['project_period_status'], data['remark'], self.project_period_id,
                    ),
                )
                if affected:
                    renumber_system_contracts(conn, load_app_settings(), contract_ids)
                conn.commit()
                project_period_id = self.project_period_id
                success_message = '记录已更新'
            else:
                conn = db.connect()
                conn.execute('BEGIN')
                if update_existing_project_code:
                    existing_period_ids = [row['project_period_id'] for row in conn.execute(
                        'SELECT project_period_id FROM project_period WHERE project_name=?', (project_name,)
                    ).fetchall()]
                    contract_ids = [row['contract_id'] for row in conn.execute(
                        f'''SELECT contract_id FROM contract_master
                            WHERE project_period_id IN ({','.join('?' for _ in existing_period_ids)})''',
                        tuple(existing_period_ids),
                    ).fetchall()] if existing_period_ids else []
                    affected = system_contract_count(conn, contract_ids)
                    if affected and not messagebox.askyesno(
                        '确认更新关联合同编号',
                        f'项目编码更新后，将同步更新 {affected} 份系统生成合同及相关补充合同编号。\n'
                        '手动编号合同不会变化。此操作会影响搜索、导出和外部引用，建议先备份。\n\n是否继续？',
                        parent=self.window, icon='warning',
                    ):
                        conn.rollback()
                        return
                    conn.execute(
                        '''UPDATE project_period
                           SET project_code=?, project_period_code=? || '-' || COALESCE(period_code, ''),
                               updated_at=CURRENT_TIMESTAMP
                           WHERE project_name=?''',
                        (project_code, project_code, project_name),
                    )
                    if affected:
                        renumber_system_contracts(conn, load_app_settings(), contract_ids)
                cursor = conn.execute(
                    '''INSERT INTO project_period
                       (project_id, project_name, period_name, project_period_code, project_code, period_code,
                        land_area, total_building_area, above_ground_area, underground_area, floor_area, saleable_area, unsaleable_area,
                        project_period_status, remark)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''',
                    (
                        self.project_id, data['project_name'], data['period_name'], data['project_period_code'], data['project_code'], data['period_code'],
                        *[period_areas[key] or None for _label, key in AREA_LABELS], data['project_period_status'], data['remark'],
                    ),
                )
                conn.commit()
                project_period_id = cursor.lastrowid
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
        self.current_project_id = None
        self._refreshing_project_tree = False
        self._period_click_started_selected = {}

        main = ttk.Frame(parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        project_frame = ttk.LabelFrame(main, text='项目列表（先选择项目，再维护下属分期）', padding=5)
        project_frame.pack(fill=tk.X, pady=(0, 10))
        project_toolbar = ttk.Frame(project_frame)
        project_toolbar.pack(fill=tk.X, pady=(0, 5))
        ttk.Button(project_toolbar, text='新增项目', command=self.on_add_project).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(project_toolbar, text='编辑项目', command=self.on_edit_project).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(project_toolbar, text='删除项目', command=self.on_delete_project).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(project_toolbar, text='刷新', command=self.refresh).pack(side=tk.LEFT)
        project_list_area = ttk.Frame(project_frame)
        project_list_area.pack(fill=tk.BOTH, expand=True)
        project_columns = tuple(key for key, _label, _width in PROJECT_COLUMNS)
        self.project_tree = ttk.Treeview(project_list_area, columns=project_columns, show='headings', height=11, selectmode='browse')
        for key, label, width in PROJECT_COLUMNS:
            self.project_tree.heading(key, text=label)
            self.project_tree.column(key, width=width, minwidth=90, stretch=False)
        self.project_tree['displaycolumns'] = tuple(key for key in project_columns if key != 'project_id')
        self.project_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.project_tree.bind('<<TreeviewSelect>>', self.on_project_select)
        project_scrollbar = ttk.Scrollbar(project_list_area, orient=tk.VERTICAL, command=self.project_tree.yview)
        project_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.project_tree.configure(yscrollcommand=project_scrollbar.set)
        add_horizontal_scrollbar(project_list_area, self.project_tree)

        self.detail_frame = ttk.LabelFrame(main, text='项目分期信息', padding=10)
        self.detail_frame.pack(fill=tk.X, pady=(0, 10))
        self.detail_content = ttk.Frame(self.detail_frame, height=PROJECT_DETAIL_ROWS * DETAIL_ROW_HEIGHT)
        self.detail_content.pack(fill=tk.X)
        self.detail_content.grid_propagate(False)
        self.detail_vars = {}
        btn_frame = ttk.Frame(self.detail_frame)
        btn_frame.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(btn_frame, text='新增', command=self.on_add).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='编辑', command=self.on_edit).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=2)
        ttk.Button(btn_frame, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=2)

        list_frame = ttk.LabelFrame(main, text='所选项目的正常分期', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(list_frame, text='红色记录为待确认历史编码，编辑保存时需改为1～4位大写字母或数字。', foreground='#B42318').pack(anchor=tk.W, pady=(0, 4))
        columns = ('project_period_id', 'project_name', 'period_name', 'project_code', 'period_code', 'project_period_status')
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=4, selectmode='browse')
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
        self.tree.bind('<ButtonPress-1>', lambda event: self.remember_period_click(event, self.tree), add='+')
        self.tree.bind('<ButtonRelease-1>', lambda event: self.on_period_click(event, self.tree), add='+')

        virtual_frame = ttk.LabelFrame(main, text='虚拟分期（跨期合同自动生成）', padding=5)
        virtual_frame.pack(fill=tk.X, pady=(10, 0))
        virtual_columns = columns + ('period_type',)
        self.virtual_tree = ttk.Treeview(
            virtual_frame,
            columns=virtual_columns,
            show='headings',
            height=3,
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
        self.virtual_tree.bind('<ButtonPress-1>', lambda event: self.remember_period_click(event, self.virtual_tree), add='+')
        self.virtual_tree.bind('<ButtonRelease-1>', lambda event: self.on_period_click(event, self.virtual_tree), add='+')
        self.refresh()

    def refresh(self, select_id=None):
        self.refresh_project_list()
        self.refresh_period_list(select_id)

    def refresh_project_list(self):
        selected_project = self.current_project_id
        previous_yview = self.project_tree.yview()
        self._refreshing_project_tree = True
        for item in self.project_tree.get_children():
            self.project_tree.delete(item)
        for project in db.get_projects():
            summary = db.get_project_summary(project['project_id'])
            values = [project['project_id'], project['project_name'], project['project_code'], self._format_metric(summary['far'], 4)]
            for group in ('total', 'existing', 'pending'):
                source = summary if group == 'total' else summary[group]
                values.extend(self._format_metric(source[key]) for _label, key in AREA_LABELS)
            item = self.project_tree.insert('', tk.END, values=values)
            if project['project_id'] == selected_project:
                self.project_tree.selection_set(item)
                self.project_tree.focus(item)
        self._refreshing_project_tree = False
        if previous_yview and previous_yview[0] > 0:
            self.project_tree.yview_moveto(previous_yview[0])

    @staticmethod
    def _format_metric(value, digits=2):
        if value is None:
            return '未填'
        return f'{float(value):.{digits}f}'

    @classmethod
    def _format_area(cls, value):
        text = cls._format_metric(value)
        return text if text == '未填' else f'{text} m²'

    def refresh_period_list(self, select_id=None):
        for item in self.tree.get_children():
            self.tree.delete(item)
        for item in self.virtual_tree.get_children():
            self.virtual_tree.delete(item)
        rows = db.get_project_periods(include_virtual=True)
        if self.current_project_id:
            rows = [row for row in rows if row['project_id'] == self.current_project_id]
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

    def on_project_select(self, _event=None):
        if self._refreshing_project_tree:
            return
        selection = self.project_tree.selection()
        if not selection:
            return
        self.current_project_id = self.project_tree.item(selection[0])['values'][0]
        self.current_id = None
        self.show_project_detail()
        self.refresh_period_list()

    def on_add_project(self):
        ProjectEntryDialog(self.parent, self.on_project_saved)

    def on_edit_project(self):
        if not self.current_project_id:
            messagebox.showwarning('提示', '请先选择项目')
            return
        ProjectEntryDialog(self.parent, self.on_project_saved, self.current_project_id)

    def on_delete_project(self):
        if not self.current_project_id:
            messagebox.showwarning('提示', '请先选择项目')
            return
        if not messagebox.askyesno('确认', '确定删除所选项目吗？项目下存在分期时不能删除。'):
            return
        try:
            db.delete_project(self.current_project_id)
        except ValueError as exc:
            messagebox.showwarning('无法删除', str(exc))
            return
        self.current_project_id = None
        self.refresh()

    def on_project_saved(self, project_id):
        self.current_project_id = project_id
        self.refresh()
        self.show_project_detail()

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
            self.show_project_detail()
            return
        self.show_period_detail(row)

    def remember_period_click(self, event, tree):
        item_id = tree.identify_row(event.y)
        self._period_click_started_selected[tree] = bool(item_id and item_id in tree.selection())

    def on_period_click(self, event, tree):
        item_id = tree.identify_row(event.y)
        started_selected = self._period_click_started_selected.pop(tree, False)
        if not started_selected or not item_id or item_id not in tree.selection():
            return
        values = tree.item(item_id)['values']
        if values and self.current_id == values[0]:
            tree.selection_remove(item_id)
            self.current_id = None
            self.show_project_detail()

    def show_project_detail(self):
        self.detail_frame.configure(text='项目信息')
        summary = db.get_project_summary(self.current_project_id) if self.current_project_id else None
        if not summary:
            self.render_detail([])
            return
        fields = [('项目名称', summary['project_name']), ('项目编码', summary['project_code'])]
        fields.extend((f'项目{label}', self._format_area(summary[key])) for label, key in AREA_LABELS)
        fields.append(('项目容积率', self._format_metric(summary['far'], 4)))
        fields.extend((f'已有分期{label}', self._format_area(summary['existing'][key])) for label, key in AREA_LABELS)
        fields.extend((f'待建分期{label}', self._format_area(summary['pending'][key])) for label, key in AREA_LABELS)
        fields.append(('备注', summary.get('remark') or ''))
        self.render_detail(fields)

    def show_period_detail(self, row):
        self.detail_frame.configure(text='分期信息')
        land = float(row['land_area'] or 0)
        far = float(row['floor_area'] or 0) / land if land else None
        fields = [
            ('项目名称', row['project_name'] or ''), ('项目编码', row['project_code'] or ''),
            ('分期名称', row['period_name'] or ''), ('分期编码', row['period_code'] or ''),
            ('分期状态', self.STATUS_LABELS.get(row['project_period_status'], '在建')),
            ('分期类型', '虚拟分期' if row['is_virtual_cross_period'] else '正常分期'),
        ]
        fields.extend((label, self._format_area(row[key])) for label, key in AREA_LABELS)
        fields.extend((('容积率', self._format_metric(far, 4)), ('备注', row['remark'] or '')))
        self.render_detail(fields)
        self.detail_vars['项目状态'] = self.detail_vars['分期状态']

    def render_detail(self, fields):
        for child in self.detail_content.winfo_children():
            child.destroy()
        self.detail_vars = {}
        for index, (label, value) in enumerate(fields):
            row, column = divmod(index, DETAIL_COLUMNS)
            base_column = column * 2
            variable = tk.StringVar(value=str(value))
            self.detail_vars[label] = variable
            ttk.Label(self.detail_content, text=f'{label}:').grid(row=row, column=base_column, sticky=tk.NE, padx=(0, 5), pady=2)
            ttk.Label(self.detail_content, textvariable=variable, width=22, anchor=tk.W).grid(row=row, column=base_column + 1, sticky=tk.EW, padx=(0, 12), pady=2)
        for row in range(PROJECT_DETAIL_ROWS):
            self.detail_content.grid_rowconfigure(row, minsize=DETAIL_ROW_HEIGHT)
        for column in (1, 3, 5):
            self.detail_content.columnconfigure(column, weight=1)

    def clear_detail(self):
        self.render_detail([])

    def on_add(self):
        if not self.current_project_id:
            messagebox.showwarning('提示', '请先选择项目，再新增分期')
            return
        ProjectPeriodEntryDialog(self.parent, self.on_dialog_saved, project_id=self.current_project_id)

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
        try:
            analysis = analyze_project_period_deletion(db, self.current_id)
        except ValueError as exc:
            messagebox.showerror('删除失败', str(exc), parent=self.parent)
            return
        if analysis['blockers']:
            messagebox.showerror(
                '无法删除项目分期',
                '该项目分期仍被以下记录占用，系统不会自动迁移：\n\n'
                + '\n'.join(migration_summary_lines(analysis)),
                parent=self.parent,
            )
            return
        if analysis['migrations']:
            message = (
                f'即将删除项目分期“{display_name}”。\n\n'
                '系统识别到以下下游记录可迁移至其合同主档所属分期：\n'
                + '\n'.join(migration_summary_lines(analysis))
                + '\n\n确认后将迁移记录、同步更新上述编号，并删除原项目分期。此操作不可恢复，是否继续？'
            )
            if not messagebox.askyesno('确认迁移并删除', message, parent=self.parent, icon='warning'):
                return
            try:
                migrate_and_delete_project_period(db, self.current_id)
            except Exception as exc:
                messagebox.showerror('迁移删除失败', str(exc), parent=self.parent)
                return
            messagebox.showinfo('处理完成', '下游台账已迁移，原项目分期已删除。', parent=self.parent)
            self.current_id = None
            self.clear_detail()
            self.refresh()
            return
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
