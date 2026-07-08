# ============================================================
# 合同台账 - 增删改查页面
# ============================================================

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from src.models.db_manager import db
import os


class ContractMasterView:
    def __init__(self, parent):
        self.parent = parent
        self.current_id = None
        self.file_path = None

        main = ttk.Frame(parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        form_frame = ttk.LabelFrame(main, text='合同信息', padding=10)
        form_frame.pack(fill=tk.X, pady=(0, 10))

        grid = ttk.Frame(form_frame)
        grid.pack(fill=tk.X)

        self.fields = {}
        field_defs = [
            ('合同编号', 0, 0), ('合同名称', 0, 1), ('甲方单位', 1, 0), ('乙方单位', 1, 1),
            ('签约日期', 2, 0), ('履约开始', 2, 1), ('履约结束', 2, 2),
            ('原始金额', 3, 0), ('项目分期', 3, 1), ('是否跨期', 3, 2),
            ('履约状态', 4, 0), ('结算状态', 4, 1), ('付款方式', 4, 2),
        ]

        for (label_text, row, col) in field_defs:
            ttk.Label(grid, text=label_text + ':').grid(row=row, column=col*2, sticky=tk.E, padx=3, pady=2)

        for label, row, col in field_defs:
            if label not in ('是否跨期', '履约状态', '结算状态', '项目分期'):
                entry = ttk.Entry(grid, width=20)
                entry.grid(row=row, column=col*2+1, padx=3, pady=2)
                self.fields[label] = entry

        self.cross_var = tk.StringVar(value='否')
        ttk.Radiobutton(grid, text='是', variable=self.cross_var, value='是').grid(row=3, column=6, sticky=tk.W)
        ttk.Radiobutton(grid, text='否', variable=self.cross_var, value='否').grid(row=3, column=7, sticky=tk.W)
        self.fields['是否跨期'] = self.cross_var

        self.performance_combo = ttk.Combobox(grid, width=18, state='readonly')
        self.performance_combo['values'] = ('履行中', '履约结束', '违约结束', '已终止')
        self.performance_combo.set('履行中')
        self.performance_combo.grid(row=4, column=1, padx=3, pady=2)
        self.fields['履约状态'] = self.performance_combo

        self.settlement_combo = ttk.Combobox(grid, width=18, state='readonly')
        self.settlement_combo['values'] = ('未结算', '结算中', '已结算')
        self.settlement_combo.set('未结算')
        self.settlement_combo.grid(row=4, column=3, padx=3, pady=2)
        self.fields['结算状态'] = self.settlement_combo

        self.period_combo = ttk.Combobox(grid, width=18, state='readonly')
        self.period_combo.grid(row=3, column=3, padx=3, pady=2)
        self.fields['项目分期'] = self.period_combo

        self.remark_entry = ttk.Entry(grid, width=20)
        self.remark_entry.grid(row=5, column=1, padx=3, pady=2)
        self.fields['备注'] = self.remark_entry

        btn_frame = ttk.Frame(form_frame)
        btn_frame.pack(fill=tk.X, pady=(5, 0))
        self.file_label = ttk.Label(btn_frame, text='未选择文件')
        self.file_label.pack(side=tk.LEFT)
        ttk.Button(btn_frame, text='选择文件', command=self.browse_file).pack(side=tk.LEFT, padx=5)

        act_frame = ttk.Frame(form_frame)
        act_frame.pack(fill=tk.X, pady=(5, 0))
        ttk.Button(act_frame, text='新增', command=self.on_add).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='保存', command=self.on_save).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='编辑', command=self.on_edit).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='删除', command=self.on_delete).pack(side=tk.LEFT, padx=2)
        ttk.Button(act_frame, text='刷新', command=self.refresh).pack(side=tk.LEFT, padx=2)

        list_frame = ttk.LabelFrame(main, text='合同列表', padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True)

        columns = ('contract_id', 'contract_no', 'contract_name', 'contract_party_a', 'contract_party_b',
                   'sign_date', 'contract_amount_origin', 'performance_status')
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=10)
        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        headers = ('ID', '合同编号', '合同名称', '甲方', '乙方', '签约日期', '原始金额', '状态')
        for (col, hdr) in zip(columns, headers):
            self.tree.heading(col, text=hdr)
            self.tree.column(col, width=100)
        self.tree.column('contract_name', width=150)
        self.tree.column('contract_amount_origin', width=100)

        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self.tree.yview)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.bind('<<TreeviewSelect>>', self.on_select)

        self.refresh()

    def refresh(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        rows = db.execute_query('''
            SELECT c.contract_id, c.contract_no, c.contract_name, c.contract_party_a,
                   c.contract_party_b, c.sign_date, c.contract_amount_origin,
                   CASE c.performance_status WHEN 0 THEN '履行中' WHEN 1 THEN '履约结束'
                     WHEN 2 THEN '违约结束' WHEN 3 THEN '已终止' ELSE '?' END
            FROM contract_master c
            ORDER BY c.contract_id DESC
        ''')
        for r in rows:
            self.tree.insert('', tk.END, values=tuple(r.values()))

    def load_periods(self, selected_id=None):
        rows = db.execute_query('SELECT project_period_id, project_name FROM project_period ORDER BY project_period_id')
        if not rows:
            # 没有分期数据时，自动创建一个默认分期
            db.execute_write(
                'INSERT INTO project_period (project_name, project_period_status) VALUES (?, 1)',
                ('默认项目',)
            )
            rows = db.execute_query('SELECT project_period_id, project_name FROM project_period ORDER BY project_period_id')
        values = [f'{r["project_name"]} (ID:{r["project_period_id"]})' for r in rows]
        self.period_combo['values'] = values

        if selected_id:
            for value in values:
                if value.endswith(f'ID:{selected_id})'):
                    self.period_combo.set(value)
                    return
        if values and not self.period_combo.get():
            self.period_combo.set(values[0])

    def get_selected_period_id(self):
        period_text = self.period_combo.get()
        if not period_text:
            return None
        try:
            return int(period_text.split('ID:')[-1].rstrip(')'))
        except (ValueError, IndexError):
            return None

    def browse_file(self):
        path = filedialog.askopenfilename()
        if path:
            self.file_path = path
            self.file_label.config(text=f'已选: {os.path.basename(path)}')

    def on_select(self, event):
        sel = self.tree.selection()
        if not sel:
            return
        item = self.tree.item(sel[0])
        vals = item['values']
        self.current_id = vals[0]
        rows = db.execute_query('SELECT * FROM contract_master WHERE contract_id = ?', (self.current_id,))
        if not rows:
            return
        row = rows[0]
        self.clear_form()
        self.fields['合同编号'].insert(0, row['contract_no'] or '')
        self.fields['合同名称'].insert(0, row['contract_name'] or '')
        self.fields['甲方单位'].insert(0, row['contract_party_a'] or '')
        self.fields['乙方单位'].insert(0, row['contract_party_b'] or '')
        self.fields['签约日期'].insert(0, row['sign_date'] or '')
        self.fields['履约开始'].insert(0, row['start_date'] or '')
        self.fields['履约结束'].insert(0, row['end_date'] or '')
        self.fields['原始金额'].insert(0, row['contract_amount_origin'] or '')
        self.fields['付款方式'].insert(0, row['payment_method_desc'] or '')
        self.cross_var.set('是' if row['is_cross_period'] else '否')
        self.performance_combo.set({0: '履行中', 1: '履约结束', 2: '违约结束', 3: '已终止'}.get(row['performance_status'], '履行中'))
        self.settlement_combo.set({0: '未结算', 1: '结算中', 2: '已结算'}.get(row['settlement_status'], '未结算'))
        self.load_periods(row['project_period_id'])
        if row['file_id']:
            self.file_label.config(text=f'已选: {row["file_id"]}')

    def clear_form(self):
        for key, widget in self.fields.items():
            if isinstance(widget, ttk.Entry):
                widget.delete(0, tk.END)
            elif hasattr(widget, 'set'):
                if key == '履约状态':
                    widget.set('履行中')
                elif key == '结算状态':
                    widget.set('未结算')
                elif key == '项目分期':
                    widget.set('')
                else:
                    widget.set('否')
        self.file_path = None
        self.file_label.config(text='未选择文件')

    def on_add(self):
        self.current_id = None
        self.clear_form()
        self.load_periods()

    def on_edit(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条记录')
            return

    def on_save(self):
        contract_no = self.fields['合同编号'].get().strip()
        contract_name = self.fields['合同名称'].get().strip()
        if not contract_no or not contract_name:
            messagebox.showwarning('提示', '合同编号和名称不能为空')
            return

        file_id = os.path.basename(self.file_path) if self.file_path else None

        self.load_periods()
        period_id = self.get_selected_period_id()
        if not period_id:
            messagebox.showwarning('提示', '请选择项目分期')
            return

        try:
            contract_amount_origin = float(self.fields['原始金额'].get().strip() or 0)
        except ValueError:
            messagebox.showwarning('提示', '原始金额必须是数字')
            return

        params = (
            contract_no,
            contract_name,
            self.fields['甲方单位'].get().strip(),
            self.fields['乙方单位'].get().strip(),
            self.fields['签约日期'].get().strip(),
            self.fields['履约开始'].get().strip(),
            self.fields['履约结束'].get().strip(),
            contract_amount_origin,
            1 if self.cross_var.get() == '是' else 0,
            {'履行中': 0, '履约结束': 1, '违约结束': 2, '已终止': 3}.get(self.performance_combo.get(), 0),
            {'未结算': 0, '结算中': 1, '已结算': 2}.get(self.settlement_combo.get(), 0),
            self.fields['付款方式'].get().strip(),
            file_id,
            period_id
        )

        try:
            if self.current_id:
                sql = '''UPDATE contract_master
                    SET contract_no=?, contract_name=?, contract_party_a=?, contract_party_b=?,
                        sign_date=?, start_date=?, end_date=?, contract_amount_origin=?,
                        is_cross_period=?, performance_status=?, settlement_status=?,
                        payment_method_desc=?, file_id=COALESCE(?, file_id),
                        project_period_id=?, updated_at=CURRENT_TIMESTAMP
                    WHERE contract_id=?'''
                db.execute_write(sql, params + (self.current_id,))
                messagebox.showinfo('成功', '合同已更新')
            else:
                sql = '''INSERT INTO contract_master
                    (contract_no, contract_name, contract_party_a, contract_party_b, sign_date,
                     start_date, end_date, contract_amount_origin, is_cross_period,
                     performance_status, settlement_status, payment_method_desc, file_id,
                     project_period_id)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)'''
                db.execute_write(sql, params)
                messagebox.showinfo('成功', '合同已添加')
        except Exception as e:
            messagebox.showerror('错误', f'保存失败: {e}')
            return

        self.refresh()
        self.current_id = None

    def on_delete(self):
        if not self.current_id:
            messagebox.showwarning('提示', '请先选择一条记录')
            return
        if messagebox.askyesno('确认', '确定删除？'):
            db.execute_write('DELETE FROM contract_master WHERE contract_id = ?', (self.current_id,))
            messagebox.showinfo('成功', '已删除')
            self.refresh()
            self.current_id = None

