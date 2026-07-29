# ============================================================
# 跨期分摊 - 跨期合同 + 项目分期分摊明细
# ============================================================

import tkinter as tk
from tkinter import ttk, messagebox

from src.models.db_manager import db
from src.views.dialog_positioning import create_centered_toplevel
from src.views.ui_theme import add_horizontal_scrollbar, autofit_treeview_columns, flash_required_fields


def format_money(value):
    return f'{float(value or 0):,.2f}'


def format_ratio(value):
    return f'{float(value or 0):.2f}%'


def parse_non_negative_decimal(value, field_name):
    text = str(value or '').strip()
    if text == '':
        return 0.0
    try:
        number = float(text)
    except ValueError as exc:
        raise ValueError(f'{field_name}必须是数字') from exc
    if number < 0:
        raise ValueError(f'{field_name}不能为负')
    return number


def parse_decimal(value, field_name):
    text = str(value or '').strip()
    if text == '':
        return 0.0
    try:
        return float(text)
    except ValueError as exc:
        raise ValueError(f'{field_name}必须是数字') from exc


def ensure_cross_master_record(database, contract_id):
    """Create or refresh one cross-period master row for a marked contract."""
    database.execute_write(
        '''
        UPDATE contract_cross_master
        SET project_period_id = (
                SELECT c.project_period_id
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            contract_no = (
                SELECT c.contract_no
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            contract_name = (
                SELECT c.contract_name
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            origin_contract_amount = (
                SELECT c.contract_amount_origin
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            dynamic_contract_amount = (
                SELECT c.contract_amount_dynamic
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            settlement_status = (
                SELECT c.settlement_status
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            updated_at = CURRENT_TIMESTAMP
        WHERE contract_id = ?
          AND EXISTS (
              SELECT 1
              FROM contract_master c
              WHERE c.contract_id = contract_cross_master.contract_id
                AND COALESCE(c.is_cross_period, 0) = 1
          )
        ''',
        (contract_id,),
    )
    database.execute_write(
        '''
        INSERT INTO contract_cross_master (
            contract_id, project_period_id, contract_no, contract_name,
            origin_contract_amount, dynamic_contract_amount, settlement_status
        )
        SELECT
            c.contract_id, c.project_period_id, c.contract_no, c.contract_name,
            c.contract_amount_origin, c.contract_amount_dynamic, c.settlement_status
        FROM contract_master c
        WHERE c.contract_id = ?
          AND COALESCE(c.is_cross_period, 0) = 1
          AND NOT EXISTS (
              SELECT 1
              FROM contract_cross_master m
              WHERE m.contract_id = c.contract_id
          )
        ''',
        (contract_id,),
    )
    rows = database.execute_query(
        '''
        SELECT cross_master_id
        FROM contract_cross_master
        WHERE contract_id = ?
        ''',
        (contract_id,),
    )
    cross_master_id = rows[0]['cross_master_id'] if rows else None
    if cross_master_id:
        database.ensure_cross_allocation_modes(cross_master_id)
    return cross_master_id


def ensure_all_cross_master_records(database):
    """Backfill missing master rows for contracts marked as cross-period."""
    database.execute_write(
        '''
        UPDATE contract_cross_master
        SET project_period_id = (
                SELECT c.project_period_id
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            contract_no = (
                SELECT c.contract_no
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            contract_name = (
                SELECT c.contract_name
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            origin_contract_amount = (
                SELECT c.contract_amount_origin
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            dynamic_contract_amount = (
                SELECT c.contract_amount_dynamic
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            settlement_status = (
                SELECT c.settlement_status
                FROM contract_master c
                WHERE c.contract_id = contract_cross_master.contract_id
            ),
            updated_at = CURRENT_TIMESTAMP
        WHERE EXISTS (
            SELECT 1
            FROM contract_master c
            WHERE c.contract_id = contract_cross_master.contract_id
              AND COALESCE(c.is_cross_period, 0) = 1
        )
        '''
    )
    before = database.execute_query(
        'SELECT COUNT(*) AS cnt FROM contract_cross_master'
    )[0]['cnt']
    database.execute_write(
        '''
        INSERT INTO contract_cross_master (
            contract_id, project_period_id, contract_no, contract_name,
            origin_contract_amount, dynamic_contract_amount, settlement_status
        )
        SELECT
            c.contract_id, c.project_period_id, c.contract_no, c.contract_name,
            c.contract_amount_origin, c.contract_amount_dynamic, c.settlement_status
        FROM contract_master c
        LEFT JOIN contract_cross_master m ON m.contract_id = c.contract_id
        WHERE COALESCE(c.is_cross_period, 0) = 1
          AND m.cross_master_id IS NULL
        '''
    )
    after = database.execute_query(
        'SELECT COUNT(*) AS cnt FROM contract_cross_master'
    )[0]['cnt']
    for row in database.execute_query('SELECT cross_master_id FROM contract_cross_master'):
        database.ensure_cross_allocation_modes(row['cross_master_id'])
    return after - before


def get_cross_master_rows(database):
    return database.execute_query(
        '''
        SELECT
            m.cross_master_id,
            c.contract_id,
            m.project_period_id,
            m.contract_no,
            m.contract_name,
            p.project_name,
            p.period_name,
            c.contract_amount_origin AS origin_contract_amount,
            COALESCE(c.contract_amount_non_cost, 0) AS non_cost_contract_amount,
            (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS cost_included_contract_amount,
            COALESCE(s.supplement_amount, 0) AS supplement_amount,
            COALESCE(ch.change_amount, 0) AS change_amount,
            c.contract_amount_dynamic AS dynamic_contract_amount,
            c.settlement_amount,
            COALESCE(pay.application_amount, 0) AS application_amount,
            c.output_amount_confirmed,
            c.paid_amount,
            m.settlement_status,
            COUNT(a.allocation_id) AS allocation_count,
            COALESCE(SUM(a.allocation_ratio), 0) AS allocation_ratio_total,
            m.updated_at
        FROM contract_cross_master m
        JOIN contract_master c ON c.contract_id = m.contract_id
        JOIN project_period p ON p.project_period_id = m.project_period_id
        LEFT JOIN contract_cross_allocation a ON a.cross_master_id = m.cross_master_id
        LEFT JOIN (
            SELECT contract_id, SUM(supplement_amount) AS supplement_amount
            FROM contract_supplement GROUP BY contract_id
        ) s ON s.contract_id = c.contract_id
        LEFT JOIN (
            SELECT contract_id, SUM(change_amount) AS change_amount
            FROM contract_change GROUP BY contract_id
        ) ch ON ch.contract_id = c.contract_id
        LEFT JOIN (
            SELECT contract_id, SUM(current_application_amount) AS application_amount
            FROM contract_payment GROUP BY contract_id
        ) pay ON pay.contract_id = c.contract_id
        WHERE COALESCE(c.is_cross_period, 0) = 1
        GROUP BY m.cross_master_id
        ORDER BY m.cross_master_id DESC
        '''
    )


def get_cross_allocations(database, cross_master_id):
    return database.execute_query(
        '''
        SELECT
            a.allocation_id,
            a.cross_master_id,
            a.project_period_id,
            p.project_name,
            p.period_name,
            p.project_period_code,
            a.allocation_ratio,
            a.allocated_origin_amount,
            a.allocated_cost_included_amount,
            a.allocated_supplement_amount,
            a.allocated_change_amount,
            a.allocated_dynamic_amount,
            a.allocated_settlement_amount,
            a.allocated_output_amount,
            a.allocated_confirmed_output_amount,
            a.allocated_paid_amount,
            a.updated_at
        FROM contract_cross_allocation a
        JOIN project_period p ON p.project_period_id = a.project_period_id
        WHERE a.cross_master_id = ?
        ORDER BY a.allocation_id
        ''',
        (cross_master_id,),
    )


def get_cross_master(database, cross_master_id):
    rows = database.execute_query(
        '''
        SELECT m.*, c.is_cross_period, p.project_name AS owner_project_name,
               COALESCE(c.contract_amount_non_cost, 0) AS non_cost_contract_amount,
               (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS cost_included_contract_amount
        FROM contract_cross_master m
        JOIN contract_master c ON c.contract_id = m.contract_id
        JOIN project_period p ON p.project_period_id = m.project_period_id
        WHERE m.cross_master_id = ?
        ''',
        (cross_master_id,),
    )
    return rows[0] if rows else None


def get_cross_project_allocation_label(database, cross_master_id):
    """Describe whether a cross-period contract allocates into other projects."""
    master = get_cross_master(database, cross_master_id)
    if not master:
        return ''
    rows = database.execute_query(
        '''
        SELECT DISTINCT p.project_name
        FROM contract_cross_allocation a
        JOIN project_period p ON p.project_period_id = a.project_period_id
        WHERE a.cross_master_id = ?
          AND p.project_name != ?
        ORDER BY p.project_name
        ''',
        (cross_master_id, master['owner_project_name']),
    )
    if not rows:
        return '主属项目内分摊'
    names = '、'.join(row['project_name'] for row in rows)
    return f'跨项目分摊：{names}'


def save_cross_allocation(
    database,
    cross_master_id,
    project_period_id,
    allocation_ratio,
    allocated_origin_amount,
    allocation_id=None,
    origin_input_mode='ratio',
    manual_values=None,
):
    cross_master = get_cross_master(database, cross_master_id)
    if not cross_master:
        raise ValueError('跨期主档不存在')
    if int(cross_master['is_cross_period'] or 0) != 1:
        raise ValueError('合同未标记为跨期')
    target_period = database.get_project_period(project_period_id)
    if not target_period:
        raise ValueError('项目分期不存在')
    if int(target_period['is_virtual_cross_period'] or 0) == 1:
        raise ValueError('分摊目标必须选择真实项目分期，不能选择虚拟跨期分期')

    cost_included_total = float(cross_master['cost_included_contract_amount'] or 0)
    signing_total = float(cross_master['origin_contract_amount'] or 0)
    if str(allocated_origin_amount or '').strip().startswith('-'):
        raise ValueError('纳入成本分摊金额不能为负')
    if origin_input_mode == 'amount':
        amount = parse_non_negative_decimal(allocated_origin_amount, '纳入成本分摊金额')
        if not cost_included_total and amount:
            raise ValueError('纳入成本金额为 0 时，分期纳入成本分摊金额只能为 0')
        ratio = amount / cost_included_total * 100 if cost_included_total else 0
    else:
        ratio = parse_non_negative_decimal(allocation_ratio, '分摊比例')
        amount = cost_included_total * ratio / 100
    signing_amount = signing_total * ratio / 100

    duplicate_params = [cross_master_id, project_period_id]
    duplicate_sql = '''
        SELECT allocation_id
        FROM contract_cross_allocation
        WHERE cross_master_id = ?
          AND project_period_id = ?
    '''
    if allocation_id is not None:
        duplicate_sql += ' AND allocation_id != ?'
        duplicate_params.append(allocation_id)
    duplicate = database.execute_query(duplicate_sql, tuple(duplicate_params))
    if duplicate:
        raise ValueError('同一跨期主档下项目分期不能重复')

    manual_values = manual_values or {}
    manual_columns = {
        'supplement': 'allocated_supplement_amount',
        'change': 'allocated_change_amount',
        'settlement': 'allocated_settlement_amount',
        'application': 'allocated_output_amount',
        'confirmed_output': 'allocated_confirmed_output_amount',
        'paid': 'allocated_paid_amount',
    }
    modes = database.get_cross_allocation_modes(cross_master_id)
    manual_updates = {}
    for field_key, column in manual_columns.items():
        if modes.get(field_key) != 'manual' or field_key not in manual_values:
            continue
        parser = parse_decimal if field_key == 'change' else parse_non_negative_decimal
        manual_updates[column] = parser(manual_values[field_key], f'{field_key}分摊金额')

    if allocation_id is None:
        columns = ['cross_master_id', 'project_period_id', 'allocation_ratio', 'allocated_origin_amount', 'allocated_cost_included_amount', *manual_updates]
        values = [cross_master_id, project_period_id, ratio, signing_amount, amount, *manual_updates.values()]
        new_id = database.execute_write(
            f'''INSERT INTO contract_cross_allocation ({', '.join(columns)})
                VALUES ({', '.join('?' for _ in columns)})''',
            tuple(values),
        )
        allocation_id = new_id
    else:
        assignments = [
            'project_period_id = ?',
            'allocation_ratio = ?',
            'allocated_origin_amount = ?',
            'allocated_cost_included_amount = ?',
            *[f'{column} = ?' for column in manual_updates],
            'updated_at = CURRENT_TIMESTAMP',
        ]
        database.execute_write(
            f'''UPDATE contract_cross_allocation
                SET {', '.join(assignments)}
                WHERE allocation_id = ? AND cross_master_id = ?''',
            (project_period_id, ratio, signing_amount, amount, *manual_updates.values(), allocation_id, cross_master_id),
        )
    database.refresh_cross_allocation_rollups(cross_master['contract_id'])
    return allocation_id, get_allocation_ratio_total(database, cross_master_id)


def delete_cross_allocation(database, allocation_id):
    database.execute_write(
        'DELETE FROM contract_cross_allocation WHERE allocation_id = ?',
        (allocation_id,),
    )


def get_allocation_ratio_total(database, cross_master_id):
    rows = database.execute_query(
        '''
        SELECT COALESCE(SUM(allocation_ratio), 0) AS total_ratio
        FROM contract_cross_allocation
        WHERE cross_master_id = ?
        ''',
        (cross_master_id,),
    )
    return float(rows[0]['total_ratio'] or 0)


def get_remaining_allocation_defaults(database, cross_master_id):
    master = get_cross_master(database, cross_master_id)
    if not master:
        return {'allocation_ratio': '0.0000', 'allocated_origin_amount': '0.00', 'origin_input_mode': 'amount'}
    rows = database.execute_query(
        '''
        SELECT
            COALESCE(SUM(allocation_ratio), 0) AS ratio_total,
            COALESCE(SUM(allocated_cost_included_amount), 0) AS amount_total
        FROM contract_cross_allocation
        WHERE cross_master_id = ?
        ''',
        (cross_master_id,),
    )
    ratio_total = float(rows[0]['ratio_total'] or 0)
    amount_total = float(rows[0]['amount_total'] or 0)
    origin_amount = float(master['cost_included_contract_amount'] or 0)
    remaining_ratio = max(0, 100 - ratio_total)
    remaining_amount = max(0, origin_amount - amount_total)
    return {
        'allocation_ratio': f'{remaining_ratio:.4f}',
        'allocated_origin_amount': f'{remaining_amount:.2f}',
        'origin_input_mode': 'amount',
    }


MODE_FIELD_LABELS = {
    'supplement': '补充金额',
    'change': '变更金额',
    'settlement': '结算金额',
    'application': '申报金额',
    'confirmed_output': '确认产值',
    'paid': '已付款金额',
}

ALLOCATION_FIELD_CONFIG = {
    'origin': ('纳入成本金额', 'allocated_cost_included_amount', 'cost_included_contract_amount'),
    'supplement': ('补充金额', 'allocated_supplement_amount', 'supplement_amount'),
    'change': ('变更金额', 'allocated_change_amount', 'change_amount'),
    'settlement': ('结算金额', 'allocated_settlement_amount', 'settlement_amount'),
    'application': ('申报金额', 'allocated_output_amount', 'application_amount'),
    'confirmed_output': ('确认产值', 'allocated_confirmed_output_amount', 'output_amount_confirmed'),
    'paid': ('已付款金额', 'allocated_paid_amount', 'paid_amount'),
}


def get_allocation_field_summaries(database, cross_master_id, allocations=None, modes=None):
    """Return allocation totals and remaining amounts for every business field."""
    master = get_cross_master(database, cross_master_id)
    if not master:
        return []
    detail = database.get_contract_detail(master['contract_id']) or {}
    allocations = allocations if allocations is not None else get_cross_allocations(database, cross_master_id)
    modes = modes if modes is not None else database.get_cross_allocation_modes(cross_master_id)
    summaries = []
    for key, (label, column, source_key) in ALLOCATION_FIELD_CONFIG.items():
        source = master if key == 'origin' else detail
        total = float(source[source_key] or 0)
        mode = 'manual' if key == 'origin' else modes.get(key, 'ratio')
        if mode == 'ratio':
            # The editor may be validating unsaved origin-ratio changes. Use
            # the draft ratios here because automatic amounts are recalculated
            # from them immediately after the save.
            allocated = total * sum(
                float(row['allocation_ratio'] or 0) for row in allocations
            ) / 100
        else:
            allocated = sum(float(row[column] or 0) for row in allocations)
        complete = abs(allocated - total) < 0.01
        summaries.append({
            'key': key,
            'label': label,
            'column': column,
            'total': total,
            'allocated': allocated,
            'remaining': total - allocated,
            'complete': complete,
            'mode': mode,
        })
    return summaries


def get_incomplete_allocation_labels(completion):
    return [
        '纳入成本金额' if key == 'origin' else MODE_FIELD_LABELS[key]
        for key, complete in completion.items() if not complete
    ]


def get_allocation_warning_text(incomplete_labels):
    if not incomplete_labels:
        return ''
    return '未分摊完成：' + '、'.join(incomplete_labels)


def get_allocation_completion(database, cross_master_id):
    return {
        row['key']: row['complete']
        for row in get_allocation_field_summaries(database, cross_master_id)
    }


class TreeviewCellTooltip:
    def __init__(self, tree, column_name, text_by_item):
        self.tree = tree
        self.column_name = column_name
        self.text_by_item = text_by_item
        self.tooltip = None
        self.current_key = None
        tree.bind('<Motion>', self.on_motion, add='+')
        tree.bind('<Leave>', self.hide, add='+')
        tree.bind('<ButtonPress>', self.hide, add='+')

    def on_motion(self, event):
        row_id = self.tree.identify_row(event.y)
        column_id = self.tree.identify_column(event.x)
        if not row_id or not column_id:
            self.hide()
            return
        try:
            column_index = int(column_id.replace('#', '')) - 1
        except ValueError:
            self.hide()
            return
        columns = self.tree['columns']
        if column_index < 0 or column_index >= len(columns):
            self.hide()
            return
        if columns[column_index] != self.column_name:
            self.hide()
            return
        text = self.text_by_item.get(row_id)
        if not text:
            self.hide()
            return
        key = (row_id, column_id, text)
        if key != self.current_key:
            self.show(event, text, key)
        else:
            self.move(event)

    def show(self, event, text, key):
        self.hide()
        self.current_key = key
        self.tooltip = tk.Toplevel(self.tree)
        self.tooltip.wm_overrideredirect(True)
        self.tooltip.wm_geometry(f'+{event.x_root + 12}+{event.y_root + 14}')
        ttk.Label(
            self.tooltip,
            text=text,
            padding=(8, 4),
            relief=tk.SOLID,
            borderwidth=1,
            background='#FFF8DC',
        ).pack()

    def move(self, event):
        if self.tooltip:
            self.tooltip.wm_geometry(f'+{event.x_root + 12}+{event.y_root + 14}')

    def hide(self, event=None):
        self.current_key = None
        if self.tooltip:
            self.tooltip.destroy()
            self.tooltip = None


class AllocationModeDialog:
    def __init__(self, parent, modes):
        self.result = None
        self.dialog = create_centered_toplevel(parent)
        self.dialog.title('分摊模式设置')
        self.dialog.transient(parent)
        self.dialog.grab_set()
        mode_labels = {'ratio': '按比例分摊', 'manual': '手工分摊'}
        self.vars = {
            key: tk.StringVar(value=mode_labels.get(modes.get(key, 'ratio'), '按比例分摊'))
            for key in MODE_FIELD_LABELS
        }
        frame = ttk.Frame(self.dialog, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text='纳入成本金额固定为手工分摊；其他字段默认按比例分摊。').grid(
            row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 8)
        )
        for index, (key, label) in enumerate(MODE_FIELD_LABELS.items(), start=1):
            ttk.Label(frame, text=f'{label}:').grid(row=index, column=0, sticky=tk.E, padx=4, pady=4)
            ttk.Combobox(
                frame,
                textvariable=self.vars[key],
                values=('按比例分摊', '手工分摊'),
                state='readonly',
                width=16,
            ).grid(row=index, column=1, sticky=tk.W, padx=4, pady=4)
        buttons = ttk.Frame(frame)
        buttons.grid(row=len(MODE_FIELD_LABELS) + 1, column=0, columnspan=2, sticky=tk.E, pady=(10, 0))
        ttk.Button(buttons, text='取消', command=self.dialog.destroy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(buttons, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=4)
        self.dialog.wait_window()

    def on_save(self):
        mode_values = {'按比例分摊': 'ratio', '手工分摊': 'manual'}
        self.result = {key: mode_values[variable.get()] for key, variable in self.vars.items()}
        self.dialog.destroy()


class AllocationDialog:
    def __init__(self, parent, title, period_options, initial=None, origin_amount=0, modes=None):
        self.result = None
        self.period_options = period_options
        self.dialog = create_centered_toplevel(parent)
        self.dialog.title(title)
        self.dialog.geometry('560x460')
        self.dialog.transient(parent)
        self.dialog.grab_set()

        initial = initial or {}
        self.origin_amount = float(origin_amount or 0)
        self.modes = modes or {}
        self._syncing = False
        self.period_var = tk.StringVar()
        origin_mode = '按金额' if initial.get('origin_input_mode') == 'amount' else '按比例'
        self.origin_mode_var = tk.StringVar(value=origin_mode)
        self.ratio_var = tk.StringVar(value=str(initial.get('allocation_ratio', 100)))
        self.amount_var = tk.StringVar(value=str(initial.get('allocated_cost_included_amount', initial.get('allocated_origin_amount', 0))))
        self.manual_vars = {}

        frame = ttk.Frame(self.dialog, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)

        ttk.Label(frame, text='目标项目分期').grid(row=0, column=0, sticky=tk.W, pady=6)
        self.period_combo = ttk.Combobox(
            frame,
            textvariable=self.period_var,
            values=[option['label'] for option in self.period_options],
            state='readonly',
            width=42,
        )
        self.period_combo.grid(row=0, column=1, sticky=tk.EW, pady=6)

        ttk.Label(frame, text='分摊比例(%)').grid(row=1, column=0, sticky=tk.W, pady=6)
        self.ratio_entry = ttk.Entry(frame, textvariable=self.ratio_var)
        self.ratio_entry.grid(row=1, column=1, sticky=tk.EW, pady=6)

        ttk.Label(frame, text='纳入成本分摊金额').grid(row=2, column=0, sticky=tk.W, pady=6)
        self.amount_entry = ttk.Entry(frame, textvariable=self.amount_var)
        self.amount_entry.grid(row=2, column=1, sticky=tk.EW, pady=6)
        ttk.Label(frame, text='原始输入方式').grid(row=3, column=0, sticky=tk.W, pady=6)
        ttk.Combobox(
            frame,
            textvariable=self.origin_mode_var,
            values=('按比例', '按金额'),
            state='readonly',
            width=16,
        ).grid(row=3, column=1, sticky=tk.W, pady=6)

        row = 4
        for key, label in MODE_FIELD_LABELS.items():
            if self.modes.get(key) != 'manual':
                continue
            ttk.Label(frame, text=f'{label}手工分摊').grid(row=row, column=0, sticky=tk.W, pady=4)
            variable = tk.StringVar(value=str(initial.get(f'allocated_{key}_amount', 0)))
            if key == 'application':
                variable.set(str(initial.get('allocated_output_amount', 0)))
            elif key == 'confirmed_output':
                variable.set(str(initial.get('allocated_confirmed_output_amount', 0)))
            elif key == 'paid':
                variable.set(str(initial.get('allocated_paid_amount', 0)))
            self.manual_vars[key] = variable
            ttk.Entry(frame, textvariable=variable).grid(row=row, column=1, sticky=tk.EW, pady=4)
            row += 1

        buttons = ttk.Frame(frame)
        buttons.grid(row=row, column=0, columnspan=2, sticky=tk.E, pady=(14, 0))
        ttk.Button(buttons, text='取消', command=self.dialog.destroy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(buttons, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=4)

        frame.columnconfigure(1, weight=1)
        self.ratio_entry.bind('<FocusOut>', lambda _event: self.sync_origin_values('ratio'))
        self.amount_entry.bind('<FocusOut>', lambda _event: self.sync_origin_values('amount'))
        self._select_initial_period(initial.get('project_period_id'))
        self.dialog.wait_window()

    def _select_initial_period(self, project_period_id):
        if project_period_id is None and self.period_options:
            self.period_combo.current(0)
            return
        for index, option in enumerate(self.period_options):
            if option['id'] == project_period_id:
                self.period_combo.current(index)
                return

    def on_save(self):
        index = self.period_combo.current()
        if index < 0:
            flash_required_fields([self.period_combo])
            return
        self.result = {
            'project_period_id': self.period_options[index]['id'],
            'allocation_ratio': self.ratio_var.get(),
            'allocated_origin_amount': self.amount_var.get(),
            'allocated_cost_included_amount': self.amount_var.get(),
            'origin_input_mode': 'amount' if self.origin_mode_var.get() == '按金额' else 'ratio',
            'manual_values': {key: variable.get() for key, variable in self.manual_vars.items()},
        }
        self.dialog.destroy()

    def sync_origin_values(self, changed_field):
        if self._syncing:
            return
        self._syncing = True
        try:
            if changed_field == 'ratio':
                ratio = parse_non_negative_decimal(self.ratio_var.get(), '分摊比例')
                self.amount_var.set(f'{self.origin_amount * ratio / 100:.2f}')
                self.origin_mode_var.set('按比例')
            else:
                amount = parse_non_negative_decimal(self.amount_var.get(), '纳入成本分摊金额')
                ratio = amount / self.origin_amount * 100 if self.origin_amount else 0
                self.ratio_var.set(f'{ratio:.4f}')
                self.origin_mode_var.set('按金额')
        except ValueError:
            pass
        finally:
            self._syncing = False


class IncompleteFieldsAllocationDialog:
    """Batch editor that keeps allocation changes as drafts until Save is pressed."""
    def __init__(self, parent, database, cross_master_id, manage_all=False):
        self.database = database
        self.cross_master_id = cross_master_id
        self.manage_all = manage_all
        self.master = get_cross_master(database, cross_master_id)
        self.modes = database.get_cross_allocation_modes(cross_master_id)
        self.rows = [dict(row) for row in get_cross_allocations(database, cross_master_id)]
        self.deleted_allocation_ids = []
        self.period_options = database.get_project_period_options(include_inactive=True)
        owner_project_name = self.master['owner_project_name'] if self.master else ''
        if owner_project_name:
            owner_options = [
                option for option in self.period_options
                if option['row']['project_name'] == owner_project_name
            ]
            other_options = [
                option for option in self.period_options
                if option['row']['project_name'] != owner_project_name
            ]
            self.period_options = owner_options + other_options
        summaries = get_allocation_field_summaries(database, cross_master_id)
        self.field_keys = (
            [row['key'] for row in summaries]
            if manage_all else [
                row['key'] for row in summaries
                if row['key'] != 'origin' and row['mode'] == 'manual' and not row['complete']
            ]
        )
        self.current_field_key = self.field_keys[0] if self.field_keys else None
        self.detail_vars = {}
        self._refreshing = False
        self.result = False

        self.dialog = create_centered_toplevel(parent)
        self.dialog.title('编辑分摊' if manage_all else '未完成字段分摊')
        self.dialog.geometry('960x680')
        self.dialog.minsize(820, 560)
        self.dialog.transient(parent)
        self.dialog.grab_set()
        self._setup_ui()
        self.refresh_fields()
        self.dialog.wait_window()

    def _setup_ui(self):
        frame = ttk.Frame(self.dialog, padding=12)
        frame.pack(fill=tk.BOTH, expand=True)
        title = '编辑分摊' if self.manage_all else '未完成字段分摊'
        description = (
            '纳入成本金额用于维护分摊项目分期；业务字段可按纳入成本比例自动分摊。'
            if self.manage_all else '仅显示尚未完成的手工分摊字段；请在已固化的项目分期范围内补录金额。'
        )
        ttk.Label(frame, text=title, font=('Microsoft YaHei', 12, 'bold')).pack(anchor=tk.W)
        ttk.Label(frame, text=description).pack(anchor=tk.W, pady=(2, 8))

        fields_frame = ttk.LabelFrame(frame, text='全部分摊字段' if self.manage_all else '未完成手工字段', padding=5)
        fields_frame.pack(fill=tk.X)
        columns = ('field', 'total', 'allocated', 'remaining', 'status', 'mode')
        headers = ('字段', '合同总额', '已分摊', '剩余未分摊', '状态', '分摊模式')
        self.field_tree = ttk.Treeview(fields_frame, columns=columns, show='headings', height=6)
        self.field_tree.pack(side=tk.LEFT, fill=tk.X, expand=True)
        for column, header in zip(columns, headers):
            self.field_tree.heading(column, text=header)
            self.field_tree.column(column, width=130, anchor=tk.W)
        self.field_tree.column('field', width=110)
        self.field_tree.column('status', width=90)
        self.field_tree.column('mode', width=130)
        self.field_tree.bind('<<TreeviewSelect>>', self.on_field_select)

        mode_bar = ttk.Frame(frame)
        mode_bar.pack(fill=tk.X, pady=(8, 4))
        self.selected_field_text = tk.StringVar(value='')
        ttk.Label(mode_bar, textvariable=self.selected_field_text, font=('Microsoft YaHei', 10, 'bold')).pack(side=tk.LEFT)
        ttk.Label(mode_bar, text='分摊模式').pack(side=tk.RIGHT, padx=(0, 5))
        self.mode_var = tk.StringVar()
        self.mode_combo = ttk.Combobox(
            mode_bar, textvariable=self.mode_var, values=('手工分摊', '按纳入成本比例自动分摊'),
            state='readonly', width=20,
        )
        self.mode_combo.pack(side=tk.RIGHT)
        self.mode_combo.bind('<<ComboboxSelected>>', self.on_mode_changed)

        self.detail_frame = ttk.LabelFrame(frame, text='目标项目分期', padding=5)
        self.detail_frame.pack(fill=tk.BOTH, expand=True, pady=(2, 0))
        detail_header = ttk.Frame(self.detail_frame)
        detail_header.pack(fill=tk.X)
        self.detail_summary = tk.StringVar(value='')
        ttk.Label(detail_header, textvariable=self.detail_summary).pack(side=tk.LEFT)
        if self.manage_all:
            ttk.Button(detail_header, text='+ 新增项目分期', command=self.on_add_draft).pack(side=tk.RIGHT)
        self.detail_body = ttk.Frame(self.detail_frame)
        self.detail_body.pack(fill=tk.BOTH, expand=True, pady=(6, 0))

        buttons = ttk.Frame(frame)
        buttons.pack(fill=tk.X, pady=(10, 0))
        ttk.Button(buttons, text='取消', command=self.dialog.destroy).pack(side=tk.RIGHT, padx=4)
        ttk.Button(buttons, text='保存', command=self.on_save).pack(side=tk.RIGHT, padx=4)

    def _summaries(self):
        return get_allocation_field_summaries(
            self.database, self.cross_master_id, self.rows, self.modes
        )

    def _summary(self, key):
        return next(row for row in self._summaries() if row['key'] == key)

    def refresh_fields(self):
        selected = self.current_field_key
        self._refreshing = True
        for item in self.field_tree.get_children():
            self.field_tree.delete(item)
        for summary in self._summaries():
            if summary['key'] not in self.field_keys:
                continue
            mode_text = '基础分摊' if summary['key'] == 'origin' else (
                '手工分摊' if summary['mode'] == 'manual' else '按纳入成本比例自动分摊'
            )
            self.field_tree.insert(
                '', tk.END, iid=summary['key'],
                values=(summary['label'], format_money(summary['total']), format_money(summary['allocated']),
                        format_money(summary['remaining']), '已完成' if summary['complete'] else '未完成', mode_text),
            )
        if selected and self.field_tree.exists(selected):
            self.field_tree.selection_set(selected)
            self.field_tree.focus(selected)
        elif self.field_keys:
            self.current_field_key = self.field_keys[0]
            self.field_tree.selection_set(self.current_field_key)
        self._refreshing = False
        self.refresh_detail()

    def on_field_select(self, event=None):
        if self._refreshing:
            return
        selection = self.field_tree.selection()
        if not selection:
            return
        # refresh_fields() reselects the active row. Tk emits the selection
        # event after that refresh, so ignore the no-op event to avoid a loop.
        if selection[0] == self.current_field_key:
            return
        # Values are committed on entry focus-out and once again at Save time.
        # Do not refresh the field tree here: that would emit another select
        # event while the user is changing rows.
        self.current_field_key = selection[0]
        self.refresh_detail()

    def refresh_detail(self):
        for widget in self.detail_body.winfo_children():
            widget.destroy()
        self.detail_vars = {}
        if not self.current_field_key:
            self.selected_field_text.set('没有需要补齐的字段')
            self.mode_combo.configure(state='disabled')
            return
        summary = self._summary(self.current_field_key)
        is_origin = summary['key'] == 'origin'
        is_manual = summary['mode'] == 'manual'
        self.selected_field_text.set(f'当前字段：{summary["label"]}')
        self.detail_summary.set(
            f'总额 {format_money(summary["total"])}，已分摊 {format_money(summary["allocated"])}，'
            f'当前剩余 {format_money(summary["remaining"])}'
        )
        if is_origin:
            self.mode_var.set('基础分摊')
            self.mode_combo.configure(state='disabled')
            headers = ('目标项目分期', '分摊比例(%)', '纳入成本分摊金额')
        else:
            self.mode_var.set('手工分摊' if is_manual else '按纳入成本比例自动分摊')
            self.mode_combo.configure(state='readonly' if self.manage_all else 'disabled')
            headers = ('目标项目分期', f'{summary["label"]}分摊金额')
        for column, header in enumerate(headers):
            ttk.Label(self.detail_body, text=header).grid(row=0, column=column, sticky=tk.W, padx=4, pady=3)
        for index, row in enumerate(self.rows, start=1):
            ttk.Label(self.detail_body, text=self._row_label(row)).grid(row=index, column=0, sticky=tk.W, padx=4, pady=3)
            if is_origin:
                ratio_var = tk.StringVar(value=f'{float(row["allocation_ratio"] or 0):.4f}')
                amount_var = tk.StringVar(value=f'{float(row["allocated_cost_included_amount"] or 0):.2f}')
                self.detail_vars[(index - 1, 'ratio')] = ratio_var
                self.detail_vars[(index - 1, 'amount')] = amount_var
                ratio_entry = ttk.Entry(self.detail_body, textvariable=ratio_var, width=18)
                amount_entry = ttk.Entry(self.detail_body, textvariable=amount_var, width=20)
                ratio_entry.grid(row=index, column=1, sticky=tk.EW, padx=4, pady=3)
                amount_entry.grid(row=index, column=2, sticky=tk.EW, padx=4, pady=3)
                ratio_entry.bind('<FocusOut>', lambda _event, row_index=index - 1: self.sync_origin_row(row_index, 'ratio'))
                amount_entry.bind('<FocusOut>', lambda _event, row_index=index - 1: self.sync_origin_row(row_index, 'amount'))
                if self.manage_all:
                    ttk.Button(
                        self.detail_body, text='移除',
                        command=lambda row_index=index - 1: self.on_remove_draft(row_index),
                    ).grid(row=index, column=3, padx=4, pady=3)
            elif is_manual:
                variable = tk.StringVar(value=f'{float(row[summary["column"]] or 0):.2f}')
                self.detail_vars[(index - 1, 'amount')] = variable
                entry = ttk.Entry(self.detail_body, textvariable=variable, width=22)
                entry.grid(row=index, column=1, sticky=tk.EW, padx=4, pady=3)
                entry.bind('<FocusOut>', lambda _event, row_index=index - 1: self.update_manual_row(row_index))
            else:
                preview = float(row['allocation_ratio'] or 0) * summary['total'] / 100
                ttk.Label(self.detail_body, text=f'{format_money(preview)}（按 {format_ratio(row["allocation_ratio"])}）').grid(
                    row=index, column=1, sticky=tk.W, padx=4, pady=3
                )
        for column in range(len(headers) + (1 if is_origin and self.manage_all else 0)):
            self.detail_body.columnconfigure(column, weight=1 if column == 0 else 0)

    def _row_label(self, row):
        label = row.get('project_period_label')
        if label:
            return label
        label = row['project_name']
        if row.get('period_name'):
            label = f'{label} / {row["period_name"]}'
        if row.get('project_period_code'):
            label = f'{label} [{row["project_period_code"]}]'
        return label

    def sync_origin_row(self, row_index, changed, refresh_ui=True):
        try:
            row = self.rows[row_index]
            if changed == 'ratio':
                ratio = parse_non_negative_decimal(self.detail_vars[(row_index, 'ratio')].get(), '分摊比例')
                row['allocation_ratio'] = ratio
                row['allocated_cost_included_amount'] = self.master['cost_included_contract_amount'] * ratio / 100
                row['allocated_origin_amount'] = self.master['origin_contract_amount'] * ratio / 100
                row['origin_input_mode'] = 'ratio'
                self.detail_vars[(row_index, 'amount')].set(f'{row["allocated_cost_included_amount"]:.2f}')
            else:
                amount = parse_non_negative_decimal(self.detail_vars[(row_index, 'amount')].get(), '纳入成本分摊金额')
                row['allocated_cost_included_amount'] = amount
                row['allocation_ratio'] = amount / self.master['cost_included_contract_amount'] * 100 if self.master['cost_included_contract_amount'] else 0
                row['allocated_origin_amount'] = self.master['origin_contract_amount'] * row['allocation_ratio'] / 100
                row['origin_input_mode'] = 'amount'
                self.detail_vars[(row_index, 'ratio')].set(f'{row["allocation_ratio"]:.4f}')
            if refresh_ui:
                self.refresh_fields()
        except ValueError as exc:
            messagebox.showerror('校验失败', str(exc), parent=self.dialog)

    def update_manual_row(self, row_index, refresh_ui=True):
        try:
            summary = self._summary(self.current_field_key)
            parser = parse_decimal if self.current_field_key == 'change' else parse_non_negative_decimal
            self.rows[row_index][summary['column']] = parser(
                self.detail_vars[(row_index, 'amount')].get(), f'{summary["label"]}分摊金额'
            )
            if refresh_ui:
                self.refresh_fields()
        except ValueError as exc:
            messagebox.showerror('校验失败', str(exc), parent=self.dialog)

    def commit_detail_values(self):
        if not self.current_field_key:
            return True
        try:
            summary = self._summary(self.current_field_key)
            if self.current_field_key == 'origin':
                for index in range(len(self.rows)):
                    self.sync_origin_row(index, 'amount', refresh_ui=False)
            elif summary['mode'] == 'manual':
                for index in range(len(self.rows)):
                    self.update_manual_row(index, refresh_ui=False)
            self.refresh_fields()
            return True
        except ValueError:
            return False

    def on_mode_changed(self, event=None):
        if not self.manage_all or not self.current_field_key or self.current_field_key == 'origin':
            return
        self.modes[self.current_field_key] = 'manual' if self.mode_var.get() == '手工分摊' else 'ratio'
        self.refresh_fields()

    def on_add_draft(self):
        used_periods = {row['project_period_id'] for row in self.rows}
        options = [option for option in self.period_options if option['id'] not in used_periods]
        if not options:
            messagebox.showwarning('提示', '没有可新增的目标项目分期', parent=self.dialog)
            return
        origin_summary = self._summary('origin')
        dialog = AllocationDialog(
            self.dialog, '新增分摊条目', options,
            initial={
                'allocation_ratio': f'{max(0, 100 - sum(float(row["allocation_ratio"] or 0) for row in self.rows)):.4f}',
                'allocated_origin_amount': f'{max(0, origin_summary["remaining"]):.2f}',
                'allocated_cost_included_amount': f'{max(0, origin_summary["remaining"]):.2f}',
                'origin_input_mode': 'amount',
            },
            origin_amount=self.master['cost_included_contract_amount'], modes=self.modes,
        )
        if not dialog.result:
            return
        value = dialog.result
        option = next(item for item in options if item['id'] == value['project_period_id'])
        row = {
            'allocation_id': None,
            'project_period_id': option['id'],
            'project_period_label': option['label'],
            'allocation_ratio': parse_non_negative_decimal(value['allocation_ratio'], '分摊比例'),
            'allocated_origin_amount': 0,
            'allocated_cost_included_amount': parse_non_negative_decimal(value['allocated_origin_amount'], '纳入成本分摊金额'),
            'origin_input_mode': value['origin_input_mode'],
        }
        for _, column, _ in ALLOCATION_FIELD_CONFIG.values():
            row.setdefault(column, 0)
        for key, amount in value['manual_values'].items():
            row[ALLOCATION_FIELD_CONFIG[key][1]] = parse_decimal(amount, f'{MODE_FIELD_LABELS[key]}分摊金额') if key == 'change' else parse_non_negative_decimal(amount, f'{MODE_FIELD_LABELS[key]}分摊金额')
        self.rows.append(row)
        self.refresh_fields()

    def on_remove_draft(self, row_index):
        row = self.rows[row_index]
        if not messagebox.askyesno(
            '确认移除', f'移除“{self._row_label(row)}”后，该分期的全部字段分摊都会删除。继续吗？',
            parent=self.dialog,
        ):
            return
        if row.get('allocation_id'):
            self.deleted_allocation_ids.append(row['allocation_id'])
        del self.rows[row_index]
        self.refresh_fields()

    def on_save(self):
        if not self.commit_detail_values():
            return
        incomplete = [row for row in self._summaries() if not row['complete']]
        if incomplete:
            lines = '\n'.join(f'{row["label"]}：剩余 {format_money(row["remaining"])}' for row in incomplete)
            if not messagebox.askyesno('分摊未完成', f'以下字段尚未完成分摊：\n{lines}\n\n仍要保存吗？', parent=self.dialog):
                return
        try:
            if self.manage_all:
                for key, mode in self.modes.items():
                    self.database.set_cross_allocation_mode(self.cross_master_id, key, mode)
            for allocation_id in self.deleted_allocation_ids:
                delete_cross_allocation(self.database, allocation_id)
            for row in self.rows:
                manual_values = {
                    key: row[config[1]]
                    for key, config in ALLOCATION_FIELD_CONFIG.items()
                    if key != 'origin' and self.modes.get(key) == 'manual'
                }
                save_cross_allocation(
                    self.database, self.cross_master_id, row['project_period_id'],
                    row['allocation_ratio'], row['allocated_cost_included_amount'],
                    allocation_id=row.get('allocation_id'),
                    origin_input_mode=row.get('origin_input_mode', 'amount'),
                    manual_values=manual_values,
                )
            self.database.refresh_cross_allocation_rollups(self.master['contract_id'])
        except ValueError as exc:
            messagebox.showerror('校验失败', str(exc), parent=self.dialog)
            return
        self.result = True
        self.dialog.destroy()


class ContractCrossView:
    def __init__(self, parent):
        self.parent = parent
        self.current_cross_master_id = None
        self.current_allocation_id = None
        self._allocation_rows = {}
        self._master_warning_tooltips = {}
        self._setup_ui()
        self.refresh()

    def _setup_ui(self):
        main = ttk.Frame(self.parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)

        header = ttk.Frame(main)
        header.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(
            header,
            text='跨期分摊',
            font=('Microsoft YaHei', 13, 'bold'),
        ).pack(side=tk.LEFT)
        ttk.Button(header, text='同步跨期合同', command=self.on_backfill).pack(side=tk.RIGHT, padx=2)

        master_frame = ttk.LabelFrame(main, text='待分摊跨期合同', padding=5)
        master_frame.pack(fill=tk.BOTH, expand=True)

        master_columns = (
            'cross_master_id',
            'contract_no',
            'contract_name',
            'main_period',
            'allocation_scope',
            'origin_amount',
            'supplement_amount',
            'change_amount',
            'dynamic_amount',
            'settlement_amount',
            'application_amount',
            'confirmed_output_amount',
            'paid_amount',
            'allocation_count',
            'ratio_total',
            'allocation_warning',
        )
        master_headers = (
            '主档ID',
            '合同编号',
            '合同名称',
            '合同主属项目 / 虚拟分期',
            '分摊范围',
            '签约金额',
            '补充金额',
            '变更金额',
            '动态合同金额',
            '结算金额',
            '申报金额',
            '确认产值',
            '已付款金额',
            '分摊条数',
            '比例合计',
            '分摊提示',
        )
        self.master_tree = ttk.Treeview(master_frame, columns=master_columns, show='headings', height=10)
        for col, header_text in zip(master_columns, master_headers):
            self.master_tree.heading(col, text=header_text)
            self.master_tree.column(col, width=115, anchor=tk.W)
        self.master_tree.column('cross_master_id', width=70, anchor=tk.CENTER)
        self.master_tree.column('contract_name', width=220)
        self.master_tree.column('main_period', width=210)
        self.master_tree.column('allocation_scope', width=190)
        self.master_tree.column('allocation_warning', width=180)
        self.master_tree['displaycolumns'] = tuple(
            column for column in master_columns if column != 'cross_master_id'
        )
        self.master_tree.tag_configure('allocation_warning', foreground='#B77900')
        master_scrollbar = ttk.Scrollbar(master_frame, orient=tk.VERTICAL, command=self.master_tree.yview)
        master_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.master_tree.configure(yscrollcommand=master_scrollbar.set)
        add_horizontal_scrollbar(master_frame, self.master_tree)
        self.master_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.master_tree.bind('<<TreeviewSelect>>', self.on_master_select)
        self.master_tree.bind('<Double-1>', self.on_master_double_click, add='+')
        self.master_warning_tooltip = TreeviewCellTooltip(
            self.master_tree,
            'allocation_warning',
            self._master_warning_tooltips,
        )

        allocation_header = ttk.Frame(main)
        allocation_header.pack(fill=tk.X, pady=(8, 0))
        ttk.Label(
            allocation_header,
            text='分摊明细',
            font=('Microsoft YaHei', 11, 'bold'),
        ).pack(side=tk.LEFT)
        ttk.Button(allocation_header, text='未完成字段分摊', command=self.on_allocate_incomplete_fields).pack(side=tk.RIGHT, padx=2)
        ttk.Button(allocation_header, text='编辑分摊', command=self.on_edit_allocation).pack(side=tk.RIGHT, padx=2)

        allocation_frame = ttk.LabelFrame(main, text='选中合同的目标项目分期分摊', padding=5)
        allocation_frame.pack(fill=tk.BOTH, expand=True, pady=(4, 0))
        allocation_columns = (
            'allocation_id',
            'project_period',
            'allocation_ratio',
            'allocated_origin_amount',
            'allocated_supplement_amount',
            'allocated_change_amount',
            'allocated_dynamic_amount',
            'allocated_settlement_amount',
            'allocated_output_amount',
            'allocated_confirmed_output_amount',
            'allocated_paid_amount',
        )
        allocation_headers = (
            '明细ID',
            '项目分期',
            '分摊比例',
            '纳入成本分摊金额',
            '补充分摊',
            '变更签证分摊',
            '动态金额分摊',
            '结算金额分摊',
            '产值分摊',
            '确认产值分摊',
            '已付款分摊',
        )
        self.allocation_tree = ttk.Treeview(
            allocation_frame,
            columns=allocation_columns,
            show='headings',
            height=8,
        )
        for col, header_text in zip(allocation_columns, allocation_headers):
            self.allocation_tree.heading(col, text=header_text)
            self.allocation_tree.column(col, width=105, anchor=tk.W)
        self.allocation_tree.column('allocation_id', width=70, anchor=tk.CENTER)
        self.allocation_tree.column('project_period', width=180)
        self.allocation_tree['displaycolumns'] = tuple(
            column for column in allocation_columns if column != 'allocation_id'
        )
        self.allocation_tree.tag_configure(
            'allocation_summary',
            background='#EEF4F8',
            font=('Microsoft YaHei', 9, 'bold'),
        )
        allocation_scrollbar = ttk.Scrollbar(
            allocation_frame,
            orient=tk.VERTICAL,
            command=self.allocation_tree.yview,
        )
        allocation_scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.allocation_tree.configure(yscrollcommand=allocation_scrollbar.set)
        add_horizontal_scrollbar(allocation_frame, self.allocation_tree)
        self.allocation_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.status_text = tk.StringVar(value='请选择一条跨期合同进行分摊分析')
        ttk.Label(main, textvariable=self.status_text).pack(fill=tk.X, pady=(8, 0), anchor=tk.W)

    def refresh(self):
        ensure_all_cross_master_records(db)
        selected_id = self.current_cross_master_id
        for item in self.master_tree.get_children():
            self.master_tree.delete(item)
        self._master_warning_tooltips.clear()

        for row in get_cross_master_rows(db):
            project_period = row['project_name']
            if row['period_name']:
                project_period = f'{project_period} / {row["period_name"]}'
            item_id = str(row['cross_master_id'])
            allocation_scope = get_cross_project_allocation_label(db, row['cross_master_id'])
            completion = get_allocation_completion(db, row['cross_master_id'])
            incomplete = get_incomplete_allocation_labels(completion)
            warning = '⚠ ' + '、'.join(incomplete) if incomplete else ''
            warning_text = get_allocation_warning_text(incomplete)
            if warning_text:
                self._master_warning_tooltips[item_id] = warning_text
            self.master_tree.insert(
                '',
                tk.END,
                iid=item_id,
                values=(
                    row['cross_master_id'],
                    row['contract_no'],
                    row['contract_name'],
                    project_period,
                    allocation_scope,
                    format_money(row['origin_contract_amount']),
                    format_money(row['supplement_amount']),
                    format_money(row['change_amount']),
                    format_money(row['dynamic_contract_amount']),
                    format_money(row['settlement_amount']),
                    format_money(row['application_amount']),
                    format_money(row['output_amount_confirmed']),
                    format_money(row['paid_amount']),
                    row['allocation_count'],
                    format_ratio(row['allocation_ratio_total']),
                    warning,
                ),
                tags=('allocation_warning',) if warning else (),
            )

        autofit_treeview_columns(self.master_tree)

        if selected_id and self.master_tree.exists(str(selected_id)):
            self.master_tree.selection_set(str(selected_id))
            self.master_tree.focus(str(selected_id))
            self.load_allocations(selected_id)
        else:
            self.current_cross_master_id = None
            self.clear_allocations()

    def clear_allocations(self):
        for item in self.allocation_tree.get_children():
            self.allocation_tree.delete(item)
        self._allocation_rows = {}
        self.current_allocation_id = None
        self.status_text.set('请选择一条跨期合同进行分摊分析')

    def on_backfill(self):
        created = ensure_all_cross_master_records(db)
        self.refresh()
        messagebox.showinfo('完成', f'已同步 {created} 条跨期合同')

    def on_master_select(self, event):
        selection = self.master_tree.selection()
        if not selection:
            return
        values = self.master_tree.item(selection[0])['values']
        self.current_cross_master_id = values[0]
        self.load_allocations(self.current_cross_master_id)

    def on_master_double_click(self, event):
        if self.master_tree.identify_region(event.x, event.y) != 'cell':
            return 'break'
        item_id = self.master_tree.identify_row(event.y)
        if not item_id:
            return 'break'
        self.master_tree.selection_set(item_id)
        self.master_tree.focus(item_id)
        self.on_master_select(None)
        self.on_edit_allocation()
        return 'break'

    def load_allocations(self, cross_master_id):
        for item in self.allocation_tree.get_children():
            self.allocation_tree.delete(item)
        self._allocation_rows = {}
        self.current_allocation_id = None

        rows = get_cross_allocations(db, cross_master_id)
        completion = get_allocation_completion(db, cross_master_id)
        total_ratio = 0
        total_amount = 0
        allocation_totals = {
            column: 0.0 for column in (
                'allocated_supplement_amount',
                'allocated_change_amount',
                'allocated_dynamic_amount',
                'allocated_settlement_amount',
                'allocated_output_amount',
                'allocated_confirmed_output_amount',
                'allocated_paid_amount',
            )
        }
        for row in rows:
            total_ratio += float(row['allocation_ratio'] or 0)
            total_amount += float(row['allocated_cost_included_amount'] or 0)
            for column in allocation_totals:
                allocation_totals[column] += float(row[column] or 0)
            project_period = row['project_name']
            if row['period_name']:
                project_period = f'{project_period} / {row["period_name"]}'
            if row['project_period_code']:
                project_period = f'{project_period} [{row["project_period_code"]}]'
            item_id = str(row['allocation_id'])
            self._allocation_rows[row['allocation_id']] = row
            self.allocation_tree.insert(
                '',
                tk.END,
                iid=item_id,
                values=(
                    row['allocation_id'],
                    project_period,
                    format_ratio(row['allocation_ratio']),
                    format_money(row['allocated_cost_included_amount']),
                    format_money(row['allocated_supplement_amount']),
                    format_money(row['allocated_change_amount']),
                    format_money(row['allocated_dynamic_amount']),
                    format_money(row['allocated_settlement_amount']),
                    format_money(row['allocated_output_amount']),
                    format_money(row['allocated_confirmed_output_amount']),
                    format_money(row['allocated_paid_amount']),
                ),
            )

        self.allocation_tree.insert(
            '',
            tk.END,
            iid='allocation_summary',
            values=(
                '',
                '分摊合计',
                format_ratio(total_ratio),
                format_money(total_amount),
                format_money(allocation_totals['allocated_supplement_amount']),
                format_money(allocation_totals['allocated_change_amount']),
                format_money(allocation_totals['allocated_dynamic_amount']),
                format_money(allocation_totals['allocated_settlement_amount']),
                format_money(allocation_totals['allocated_output_amount']),
                format_money(allocation_totals['allocated_confirmed_output_amount']),
                format_money(allocation_totals['allocated_paid_amount']),
            ),
            tags=('allocation_summary',),
        )

        autofit_treeview_columns(self.allocation_tree)

        incomplete = get_incomplete_allocation_labels(completion)
        warning = '，比例合计超过100%，请关注' if total_ratio > 100 else ''
        if incomplete:
            warning += '  ⚠ ' + get_allocation_warning_text(incomplete)
        master = get_cross_master(db, cross_master_id)
        origin_amount = float(master['cost_included_contract_amount'] or 0) if master else 0
        self.status_text.set(
            f'当前分摊明细 {len(rows)} 条，比例合计 {total_ratio:.2f}%，'
            f'纳入成本金额 {origin_amount:,.2f}，纳入成本分摊合计 {total_amount:,.2f}，'
            f'剩余 {origin_amount - total_amount:,.2f}{warning}'
        )

    def on_allocation_select(self, event):
        selection = self.allocation_tree.selection()
        if selection:
            self.current_allocation_id = int(self.allocation_tree.item(selection[0])['values'][0])

    def on_add_allocation(self):
        if not self.current_cross_master_id:
            messagebox.showwarning('提示', '请先选择一条跨期合同')
            return
        master = get_cross_master(db, self.current_cross_master_id)
        dialog = AllocationDialog(
            self.parent,
            '新增分摊明细',
            db.get_project_period_options(include_inactive=True),
            initial=get_remaining_allocation_defaults(db, self.current_cross_master_id),
            origin_amount=master['cost_included_contract_amount'],
            modes=db.get_cross_allocation_modes(self.current_cross_master_id),
        )
        if not dialog.result:
            return
        self._save_allocation(dialog.result)

    def on_allocate_incomplete_fields(self):
        if not self.current_cross_master_id:
            messagebox.showwarning('提示', '请先选择一条跨期合同')
            return
        dialog = IncompleteFieldsAllocationDialog(self.parent, db, self.current_cross_master_id)
        if not dialog.result:
            return
        self.load_allocations(self.current_cross_master_id)
        self.refresh()

    def on_edit_allocation(self):
        if not self.current_cross_master_id:
            messagebox.showwarning('提示', '请先选择一条跨期合同')
            return
        dialog = IncompleteFieldsAllocationDialog(
            self.parent, db, self.current_cross_master_id, manage_all=True,
        )
        if not dialog.result:
            return
        self.load_allocations(self.current_cross_master_id)
        self.refresh()

    def _save_allocation(self, values, allocation_id=None):
        try:
            saved_id, ratio_total = save_cross_allocation(
                db,
                self.current_cross_master_id,
                values['project_period_id'],
                values['allocation_ratio'],
                values['allocated_origin_amount'],
                allocation_id=allocation_id,
                origin_input_mode=values.get('origin_input_mode', 'ratio'),
                manual_values=values.get('manual_values'),
            )
        except ValueError as exc:
            messagebox.showerror('校验失败', str(exc))
            return

        self.current_allocation_id = saved_id
        self.load_allocations(self.current_cross_master_id)
        self.refresh()
        if ratio_total > 100:
            messagebox.showwarning('提醒', f'当前分摊比例合计为 {ratio_total:.2f}%，已超过 100%')

    def on_edit_allocation_modes(self):
        if not self.current_cross_master_id:
            messagebox.showwarning('提示', '请先选择一条跨期合同')
            return
        dialog = AllocationModeDialog(
            self.parent,
            db.get_cross_allocation_modes(self.current_cross_master_id),
        )
        if not dialog.result:
            return
        for field_key, allocation_mode in dialog.result.items():
            db.set_cross_allocation_mode(self.current_cross_master_id, field_key, allocation_mode)
        master = get_cross_master(db, self.current_cross_master_id)
        db.refresh_cross_allocation_rollups(master['contract_id'])
        self.load_allocations(self.current_cross_master_id)

    def on_delete_allocation(self):
        if not self.current_allocation_id:
            messagebox.showwarning('提示', '请先选择分摊明细')
            return
        if not messagebox.askyesno('确认删除', '确认删除选中的分摊明细？'):
            return
        delete_cross_allocation(db, self.current_allocation_id)
        self.current_allocation_id = None
        self.load_allocations(self.current_cross_master_id)
        self.refresh()
