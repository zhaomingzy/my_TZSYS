"""Safe migration support for deleting an incorrectly assigned project period."""


MIGRATABLE_TABLES = (
    ('contract_non_cross', 'non_cross_id', None, '非跨期合同主档'),
    ('contract_supplement', 'supplement_id', 'supplement_no', '补充合同'),
    ('contract_change', 'change_id', 'change_no', '变更签证'),
    ('contract_settlement', 'settlement_id', 'settlement_no', '结算台账'),
    ('contract_payment', 'payment_application_id', 'payment_batch_no', '产值付款'),
)

BLOCKING_TABLES = (
    ('contract_master', 'contract_id', '主合同'),
    ('contract_cross_master', 'cross_master_id', '跨期合同主档'),
    ('contract_cross_allocation', 'allocation_id', '跨期合同分摊'),
)


def _period_label(row):
    return ' / '.join(part for part in (row['project_name'], row['period_name']) if part) or f"分期 ID {row['project_period_id']}"


def _renumber(value, source_code, target_code):
    text = str(value or '').strip()
    prefix = f'{source_code}-'
    if text.startswith(prefix):
        return f'{target_code}-{text[len(prefix):]}'
    return text


def analyze_project_period_deletion(database, source_period_id):
    """Classify period references into safely migratable rows and hard blockers."""
    conn = database.connect()
    source = conn.execute(
        '''SELECT project_period_id, project_name, period_name, project_period_code,
                  COALESCE(is_virtual_cross_period, 0) AS is_virtual_cross_period
           FROM project_period WHERE project_period_id = ?''',
        (source_period_id,),
    ).fetchone()
    if not source:
        raise ValueError('项目分期不存在或已被删除')

    analysis = {
        'source': dict(source),
        'migrations': [],
        'blockers': [],
    }
    for table, id_column, label in BLOCKING_TABLES:
        rows = conn.execute(
            f'SELECT {id_column} AS record_id FROM {table} WHERE project_period_id = ?',
            (source_period_id,),
        ).fetchall()
        if rows:
            analysis['blockers'].append({
                'label': label,
                'count': len(rows),
                'reason': f'存在 {label} 直接引用，不能自动迁移',
            })

    source_code = str(source['project_period_code'] or '').strip()
    seen_numbers = set()
    for table, id_column, number_column, label in MIGRATABLE_TABLES:
        number_select = f'r.{number_column} AS business_no' if number_column else 'NULL AS business_no'
        rows = conn.execute(
            f'''SELECT r.{id_column} AS record_id, r.contract_id, {number_select},
                       c.project_period_id AS target_period_id,
                       p.project_name, p.period_name, p.project_period_code,
                       COALESCE(p.is_virtual_cross_period, 0) AS is_virtual_cross_period
                FROM {table} r
                JOIN contract_master c ON c.contract_id = r.contract_id
                LEFT JOIN project_period p ON p.project_period_id = c.project_period_id
                WHERE r.project_period_id = ?''',
            (source_period_id,),
        ).fetchall()
        for row in rows:
            target_id = row['target_period_id']
            if target_id == source_period_id:
                analysis['blockers'].append({
                    'label': label,
                    'count': 1,
                    'reason': f'{label}关联的合同主档仍归属待删除分期',
                })
                continue
            if not target_id or row['is_virtual_cross_period']:
                analysis['blockers'].append({
                    'label': label,
                    'count': 1,
                    'reason': f'{label}无法确定唯一的真实目标项目分期',
                })
                continue
            target_code = str(row['project_period_code'] or '').strip()
            old_no = str(row['business_no'] or '').strip()
            new_no = _renumber(old_no, source_code, target_code)
            if old_no and not new_no:
                analysis['blockers'].append({
                    'label': label,
                    'count': 1,
                    'reason': f'{label}编号无法按目标分期重编',
                })
                continue
            if number_column and new_no and new_no != old_no:
                conflict = conn.execute(
                    f'SELECT 1 FROM {table} WHERE {number_column} = ? AND {id_column} != ? LIMIT 1',
                    (new_no, row['record_id']),
                ).fetchone()
                key = (table, new_no)
                if conflict or key in seen_numbers:
                    analysis['blockers'].append({
                        'label': label,
                        'count': 1,
                        'reason': f'{label}目标编号 {new_no} 已存在，不能迁移',
                    })
                    continue
                seen_numbers.add(key)
            analysis['migrations'].append({
                'table': table,
                'id_column': id_column,
                'number_column': number_column,
                'label': label,
                'record_id': row['record_id'],
                'contract_id': row['contract_id'],
                'target_period_id': target_id,
                'target_label': _period_label(row),
                'old_no': old_no,
                'new_no': new_no,
            })
    return analysis


def migration_summary_lines(analysis):
    lines = []
    grouped = {}
    for item in analysis['migrations']:
        key = (item['label'], item['target_label'])
        grouped.setdefault(key, []).append(item)
    for (label, target), rows in grouped.items():
        numbers = [f"{row['old_no']} -> {row['new_no']}" for row in rows if row['old_no'] != row['new_no']]
        text = f'{label} {len(rows)} 条：迁移至 {target}'
        if numbers:
            text += f'；编号 {"；".join(numbers)}'
        lines.append(text)
    for blocker in analysis['blockers']:
        lines.append(f"阻断：{blocker['reason']}（{blocker['count']} 条）")
    return lines


def migrate_and_delete_project_period(database, source_period_id):
    """Migrate eligible downstream rows and delete the source period atomically."""
    analysis = analyze_project_period_deletion(database, source_period_id)
    if analysis['blockers']:
        raise ValueError('；'.join(item['reason'] for item in analysis['blockers']))

    conn = database.connect()
    try:
        conn.execute('BEGIN')
        for item in analysis['migrations']:
            assignments = ['project_period_id = ?', 'updated_at = CURRENT_TIMESTAMP']
            params = [item['target_period_id']]
            if item['number_column'] and item['new_no'] != item['old_no']:
                assignments.insert(1, f"{item['number_column']} = ?")
                params.append(item['new_no'])
            params.append(item['record_id'])
            conn.execute(
                f'''UPDATE {item['table']} SET {', '.join(assignments)}
                    WHERE {item['id_column']} = ?''',
                tuple(params),
            )
        conn.execute('DELETE FROM project_period WHERE project_period_id = ?', (source_period_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return analysis
