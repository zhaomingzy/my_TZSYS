"""Dependency-aware, irreversible contract deletion."""

import os


DEPENDENCY_SPECS = (
    ('contract_non_cross', 'non_cross_id', '非跨期台账'),
    ('contract_cross_master', 'cross_master_id', '跨期主档'),
    ('contract_supplement', 'supplement_id', '补充合同'),
    ('contract_change', 'change_id', '变更签证'),
    ('contract_settlement', 'settlement_id', '结算台账'),
    ('contract_payment', 'payment_application_id', '产值付款'),
)


def _normalize_contract_ids(contract_ids):
    return sorted({int(contract_id) for contract_id in contract_ids if contract_id not in (None, '')})


def _placeholders(values):
    return ', '.join('?' for _ in values)


def _ids_for_contracts(conn, table_name, id_column, contract_ids):
    if not contract_ids:
        return []
    rows = conn.execute(
        f'''SELECT {id_column} FROM {table_name}
            WHERE contract_id IN ({_placeholders(contract_ids)})''',
        tuple(contract_ids),
    ).fetchall()
    return [row[id_column] for row in rows]


def _attachment_rows(conn, related_ids):
    conditions = []
    params = []
    for related_table, ids in related_ids.items():
        if not ids:
            continue
        conditions.append(
            f'(related_table = ? AND related_id IN ({_placeholders(ids)}))'
        )
        params.append(related_table)
        params.extend(ids)
    if not conditions:
        return []
    return conn.execute(
        f'''SELECT attachment_id, file_path, related_table, related_id
            FROM attachment
            WHERE {' OR '.join(conditions)}''',
        tuple(params),
    ).fetchall()


def get_contract_dependency_summary(database, contract_ids):
    """Return delete impact counts without changing business data."""
    contract_ids = _normalize_contract_ids(contract_ids)
    summary = {
        'contract_master': 0,
        'contract_non_cross': 0,
        'contract_cross_master': 0,
        'contract_cross_allocation': 0,
        'contract_cross_allocation_mode': 0,
        'contract_supplement': 0,
        'contract_change': 0,
        'contract_settlement': 0,
        'contract_payment': 0,
        'attachment': 0,
        'has_dependencies': False,
    }
    if not contract_ids:
        return summary

    conn = database.connect()
    existing = conn.execute(
        f'''SELECT contract_id FROM contract_master
            WHERE contract_id IN ({_placeholders(contract_ids)})''',
        tuple(contract_ids),
    ).fetchall()
    contract_ids = [row['contract_id'] for row in existing]
    summary['contract_master'] = len(contract_ids)
    if not contract_ids:
        return summary

    related_ids = {'contract_master': contract_ids}
    for table_name, id_column, _label in DEPENDENCY_SPECS:
        ids = _ids_for_contracts(conn, table_name, id_column, contract_ids)
        related_ids[table_name] = ids
        summary[table_name] = len(ids)

    cross_ids = related_ids['contract_cross_master']
    if cross_ids:
        summary['contract_cross_allocation'] = conn.execute(
            f'''SELECT COUNT(*) FROM contract_cross_allocation
                WHERE cross_master_id IN ({_placeholders(cross_ids)})''',
            tuple(cross_ids),
        ).fetchone()[0]
        summary['contract_cross_allocation_mode'] = conn.execute(
            f'''SELECT COUNT(*) FROM contract_cross_allocation_mode
                WHERE cross_master_id IN ({_placeholders(cross_ids)})''',
            tuple(cross_ids),
        ).fetchone()[0]

    summary['attachment'] = len(_attachment_rows(conn, related_ids))
    summary['has_dependencies'] = any(
        count for key, count in summary.items()
        if key not in {'contract_master', 'has_dependencies'}
    )
    return summary


def cascade_delete_contracts(database, contract_ids):
    """Delete contracts and their dependent records in one database transaction."""
    contract_ids = _normalize_contract_ids(contract_ids)
    summary = get_contract_dependency_summary(database, contract_ids)
    if not summary['contract_master']:
        return {**summary, 'file_cleanup_failures': [], 'deleted_file_count': 0}

    conn = database.connect()
    existing = conn.execute(
        f'''SELECT contract_id FROM contract_master
            WHERE contract_id IN ({_placeholders(contract_ids)})''',
        tuple(contract_ids),
    ).fetchall()
    contract_ids = [row['contract_id'] for row in existing]
    related_ids = {'contract_master': contract_ids}
    for table_name, id_column, _label in DEPENDENCY_SPECS:
        related_ids[table_name] = _ids_for_contracts(conn, table_name, id_column, contract_ids)
    attachments = _attachment_rows(conn, related_ids)
    attachment_ids = [row['attachment_id'] for row in attachments]
    cross_ids = related_ids['contract_cross_master']

    try:
        conn.execute('BEGIN')
        supplement_ids = related_ids.get('contract_supplement', [])
        if supplement_ids:
            conn.execute(
                f"UPDATE number_registry SET record_id=NULL, status='deleted', updated_at=CURRENT_TIMESTAMP WHERE number_type='supplement' AND record_id IN ({_placeholders(supplement_ids)})",
                tuple(supplement_ids),
            )
        conn.execute(
            f"UPDATE number_registry SET record_id=NULL, status='deleted', updated_at=CURRENT_TIMESTAMP WHERE number_type='contract' AND record_id IN ({_placeholders(contract_ids)})",
            tuple(contract_ids),
        )
        if attachment_ids:
            conn.execute(
                f'DELETE FROM attachment WHERE attachment_id IN ({_placeholders(attachment_ids)})',
                tuple(attachment_ids),
            )
        if cross_ids:
            conn.execute(
                f'''DELETE FROM contract_cross_allocation_mode
                    WHERE cross_master_id IN ({_placeholders(cross_ids)})''',
                tuple(cross_ids),
            )
            conn.execute(
                f'''DELETE FROM contract_cross_allocation
                    WHERE cross_master_id IN ({_placeholders(cross_ids)})''',
                tuple(cross_ids),
            )
        for table_name in (
            'contract_non_cross',
            'contract_cross_master',
            'contract_supplement',
            'contract_change',
            'contract_settlement',
            'contract_payment',
        ):
            conn.execute(
                f'DELETE FROM {table_name} WHERE contract_id IN ({_placeholders(contract_ids)})',
                tuple(contract_ids),
            )
        conn.execute(
            f'DELETE FROM contract_master WHERE contract_id IN ({_placeholders(contract_ids)})',
            tuple(contract_ids),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    deleted_file_count = 0
    file_cleanup_failures = []
    for path in {row['file_path'] for row in attachments if row['file_path']}:
        still_referenced = conn.execute(
            'SELECT 1 FROM attachment WHERE file_path = ? LIMIT 1', (path,)
        ).fetchone()
        if still_referenced or not os.path.isfile(path):
            continue
        try:
            os.remove(path)
            deleted_file_count += 1
        except OSError as exc:
            file_cleanup_failures.append(f'{path}: {exc}')

    return {
        **summary,
        'deleted_file_count': deleted_file_count,
        'file_cleanup_failures': file_cleanup_failures,
    }


def dependency_summary_lines(summary):
    labels = dict((key, label) for key, _id, label in DEPENDENCY_SPECS)
    labels.update({
        'contract_cross_allocation': '跨期分摊',
        'contract_cross_allocation_mode': '跨期分摊模式',
        'attachment': '附件',
    })
    return [f'{labels[key]}：{summary[key]} 条' for key in labels if summary.get(key)]
