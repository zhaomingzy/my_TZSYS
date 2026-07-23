"""Contract-number composition and permanent sequence allocation."""

import re

from src.services.app_settings import DEFAULT_SETTINGS, load_app_settings

COST_CATEGORIES = tuple(DEFAULT_SETTINGS['cost_category_codes'])


def normalize_code(value, label='编码', allow_cross=False):
    value = re.sub(r'\s+', '', str(value or '')).upper()
    if allow_cross and value == 'KQ':
        return value
    if not re.fullmatch(r'[A-Z0-9]{1,4}', value):
        raise ValueError(f'{label}只能使用1～4位大写字母或数字')
    return value


def validate_number_settings(settings):
    result = dict(settings)
    codes = result.get('cost_category_codes') or {}
    normalized = {name: normalize_code(codes.get(name), f'{name}编码') for name in COST_CATEGORIES}
    if len(set(normalized.values())) != len(normalized):
        raise ValueError('五个成本科目编码不得重复')
    result['cost_category_codes'] = normalized
    for suffix in ('1', '2'):
        enabled = bool(result.get(f'contract_number_use_custom{suffix}'))
        value = str(result.get(f'contract_number_custom{suffix}') or '').strip()
        result[f'contract_number_custom{suffix}'] = normalize_code(value, f'自定义编码段{suffix}') if enabled else value.upper()
    if not any(result.get(key) for key in (
        'contract_number_use_project', 'contract_number_use_period', 'contract_number_use_cost',
        'contract_number_use_custom1', 'contract_number_use_custom2', 'contract_number_use_sequence',
    )):
        raise ValueError('合同编号至少需要启用一个编码段')
    return result


def build_prefix(settings, project_code='', period_code='', cost_category='建安成本'):
    settings = validate_number_settings(settings)
    parts = []
    if settings.get('contract_number_use_project'):
        parts.append(normalize_code(project_code, '项目编码'))
    if settings.get('contract_number_use_period'):
        parts.append(normalize_code(period_code, '分期编码', allow_cross=True))
    if settings.get('contract_number_use_cost'):
        if cost_category not in COST_CATEGORIES:
            raise ValueError('请选择有效的成本科目归属')
        parts.append(settings['cost_category_codes'][cost_category])
    for suffix in ('1', '2'):
        if settings.get(f'contract_number_use_custom{suffix}'):
            parts.append(settings[f'contract_number_custom{suffix}'])
    return '-'.join(part for part in parts if part)


def format_sequence(sequence_no):
    return str(int(sequence_no)).zfill(3)


def compose_number(prefix, sequence_no=None, use_sequence=True):
    parts = [prefix] if prefix else []
    if use_sequence:
        parts.append(format_sequence(sequence_no or 1))
    return '-'.join(parts)


def next_sequence(conn, number_type, prefix, preserve_deleted=True):
    if not preserve_deleted and number_type == 'contract':
        row = conn.execute(
            '''SELECT sequence_no FROM number_registry
               WHERE number_type=? AND prefix=? AND status='deleted'
               ORDER BY sequence_no LIMIT 1''', (number_type, prefix),
        ).fetchone()
        if row:
            return int(row[0]), True
    row = conn.execute(
        'SELECT COALESCE(MAX(sequence_no), 0) + 1 FROM number_registry WHERE number_type=? AND prefix=?',
        (number_type, prefix),
    ).fetchone()
    return int(row[0]), False


def preview_contract_number(conn, project_period, cost_category, settings=None):
    settings = settings or load_app_settings()
    prefix = build_prefix(settings, project_period.get('project_code'), project_period.get('period_code'), cost_category)
    if not settings.get('contract_number_use_sequence'):
        return prefix
    seq, _ = next_sequence(conn, 'contract', prefix, settings.get('contract_number_preserve_deleted', True))
    return compose_number(prefix, seq)


def allocate(conn, number_type, prefix, preserve_deleted=True):
    sequence_no, reuse = next_sequence(conn, number_type, prefix, preserve_deleted)
    if reuse:
        cursor = conn.execute(
            '''UPDATE number_registry SET status='active', record_id=NULL, updated_at=CURRENT_TIMESTAMP
               WHERE number_type=? AND prefix=? AND sequence_no=? AND status='deleted' ''',
            (number_type, prefix, sequence_no),
        )
        registry_id = conn.execute(
            'SELECT registry_id FROM number_registry WHERE number_type=? AND prefix=? AND sequence_no=?',
            (number_type, prefix, sequence_no),
        ).fetchone()[0]
    else:
        cursor = conn.execute(
            'INSERT INTO number_registry(number_type,prefix,sequence_no) VALUES(?,?,?)',
            (number_type, prefix, sequence_no),
        )
        registry_id = cursor.lastrowid
    return registry_id, sequence_no


def bind(conn, registry_id, record_id):
    conn.execute(
        "UPDATE number_registry SET record_id=?, status='active', updated_at=CURRENT_TIMESTAMP WHERE registry_id=?",
        (record_id, registry_id),
    )


def mark_deleted(conn, number_type, record_id):
    conn.execute(
        "UPDATE number_registry SET record_id=NULL, status='deleted', updated_at=CURRENT_TIMESTAMP WHERE number_type=? AND record_id=?",
        (number_type, record_id),
    )


def registration(conn, number_type, record_id):
    row = conn.execute(
        "SELECT * FROM number_registry WHERE number_type=? AND record_id=? AND status='active'",
        (number_type, record_id),
    ).fetchone()
    return dict(row) if row else None


def system_contract_count(conn, contract_ids=None):
    sql = "SELECT COUNT(*) FROM number_registry WHERE number_type='contract' AND status='active'"
    params = ()
    if contract_ids is not None:
        ids = [int(value) for value in contract_ids]
        if not ids:
            return 0
        sql += f" AND record_id IN ({','.join('?' for _ in ids)})"
        params = tuple(ids)
    return int(conn.execute(sql, params).fetchone()[0])


def renumber_system_contracts(conn, settings, contract_ids=None):
    """Recompose registered contract numbers while retaining every original sequence."""
    settings = validate_number_settings(settings)
    sql = '''SELECT r.registry_id, r.record_id, r.sequence_no, c.contract_no,
                    c.cost_category, p.project_code, p.period_code
             FROM number_registry r
             JOIN contract_master c ON c.contract_id=r.record_id
             JOIN project_period p ON p.project_period_id=c.project_period_id
             WHERE r.number_type='contract' AND r.status='active' '''
    params = []
    if contract_ids is not None:
        ids = [int(value) for value in contract_ids]
        if not ids:
            return []
        sql += f" AND r.record_id IN ({','.join('?' for _ in ids)})"
        params.extend(ids)
    rows = conn.execute(sql, tuple(params)).fetchall()
    changes = []
    new_numbers = set()
    record_ids = {int(row['record_id']) for row in rows}
    for row in rows:
        prefix = build_prefix(settings, row['project_code'], row['period_code'], row['cost_category'])
        number = compose_number(prefix, row['sequence_no'], settings.get('contract_number_use_sequence', True))
        if number in new_numbers:
            raise ValueError(f'新规则会生成重复合同编号：{number}')
        new_numbers.add(number)
        changes.append((dict(row), prefix, number))
    if new_numbers:
        placeholders = ','.join('?' for _ in new_numbers)
        conflicts = conn.execute(
            f'''SELECT contract_no FROM contract_master
                WHERE contract_no IN ({placeholders})
                  AND contract_id NOT IN ({','.join('?' for _ in record_ids)}) LIMIT 1''',
            tuple(new_numbers) + tuple(record_ids),
        ).fetchone()
        if conflicts:
            raise ValueError(f'新规则与现有手动合同编号冲突：{conflicts[0]}')
    token = str(id(changes))
    for old, _prefix, _number in changes:
        conn.execute('UPDATE number_registry SET prefix=? WHERE registry_id=?', (f'__renumber__{token}_{old["registry_id"]}', old['registry_id']))
    for old, prefix, number in changes:
        if old['contract_no'] != number:
            conn.execute(
                "UPDATE contract_supplement SET supplement_no=? || SUBSTR(supplement_no, LENGTH(?) + 1), updated_at=CURRENT_TIMESTAMP WHERE contract_id=? AND supplement_no LIKE ?",
                (number, old['contract_no'], old['record_id'], old['contract_no'] + '-B%'),
            )
            conn.execute('UPDATE contract_master SET contract_no=?, updated_at=CURRENT_TIMESTAMP WHERE contract_id=?', (number, old['record_id']))
        conn.execute('UPDATE number_registry SET prefix=?, updated_at=CURRENT_TIMESTAMP WHERE registry_id=?', (prefix, old['registry_id']))
    return changes
