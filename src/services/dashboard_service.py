"""UI-neutral queries for the contract dashboard."""

from src.models.db_manager import db as default_db
from src.utils.project_period_search import project_period_keyword_matches


PERFORMANCE_STATUS_LABELS = {
    0: '履行中',
    1: '履约结束',
    2: '违约结束',
    3: '已终止',
}
SETTLEMENT_STATUS_LABELS = {
    0: '未结算',
    1: '结算中',
    2: '已结算',
    3: '无需结算',
}


def get_dashboard_data(
    project_period_id=None,
    project_name=None,
    period_name=None,
    project_period_keyword=None,
    performance_status=None,
    settlement_status=None,
    cost_category=None,
    statistics_scope='project_period',
    refresh_rollups=True,
    database=default_db,
):
    """Return dashboard metrics, distributions, progress and reusable contract rows.

    Set ``refresh_rollups`` to false for an in-app navigation where downstream
    save paths have already maintained the changed contract.  The default keeps
    API callers and standalone reports conservative.
    """
    if refresh_rollups:
        database.refresh_contract_rollups()

    rows = database.get_contract_statistics_rows(
        statistics_scope=statistics_scope,
        project_period_id=project_period_id,
        project_name=project_name,
        period_name=period_name,
        performance_status=performance_status,
        settlement_status=settlement_status,
        cost_category=cost_category,
        refresh_rollups=refresh_rollups,
    )
    keyword = str(project_period_keyword or '').strip().casefold()
    if keyword:
        rows = [
            row for row in rows
            if project_period_keyword_matches(
                row.get('project_name'), row.get('period_name'), keyword
            )
        ]

    amount_keys = (
        'contract_amount_origin',
        'contract_amount_cost_included',
        'contract_amount_dynamic',
        'change_amount',
        'settlement_amount',
        'output_amount_confirmed',
        'paid_amount',
    )
    metrics = {
        'contract_count': len(rows),
        'settled_contract_count': sum(
            int(row['settlement_status']) == 2 for row in rows
        ),
    }
    metrics.update({key: sum(_number(row[key]) for row in rows) for key in amount_keys})

    performance_counts = {value: 0 for value in PERFORMANCE_STATUS_LABELS}
    settlement_counts = {value: 0 for value in SETTLEMENT_STATUS_LABELS}
    contracts = []
    for row in rows:
        performance_value = int(row['performance_status'])
        settlement_value = int(row['settlement_status'])
        if performance_value in performance_counts:
            performance_counts[performance_value] += 1
        if settlement_value in settlement_counts:
            settlement_counts[settlement_value] += 1

        period_parts = [row['project_name'], row['period_name']]
        contracts.append({
            **row,
            'project_period': ' / '.join(part for part in period_parts if part),
            'performance_status_label': PERFORMANCE_STATUS_LABELS.get(performance_value, '未知'),
            'settlement_status_label': SETTLEMENT_STATUS_LABELS.get(settlement_value, '未知'),
        })

    dynamic_amount = metrics['contract_amount_dynamic']
    progress = []
    for key, label in (
        ('settlement_amount', '结算金额'),
        ('output_amount_confirmed', '确认产值'),
        ('paid_amount', '已付款'),
    ):
        amount = metrics[key]
        progress.append({
            'key': key,
            'label': label,
            'amount': amount,
            'ratio': amount / dynamic_amount if dynamic_amount > 0 else 0,
        })

    return {
        'metrics': metrics,
        'performance_distribution': [
            {'value': value, 'label': label, 'count': performance_counts[value]}
            for value, label in PERFORMANCE_STATUS_LABELS.items()
        ],
        'settlement_distribution': [
            {'value': value, 'label': label, 'count': settlement_counts[value]}
            for value, label in SETTLEMENT_STATUS_LABELS.items()
        ],
        'progress': progress,
        'amount_comparison': [
            {'key': 'contract_amount_origin', 'label': '签约金额', 'amount': metrics['contract_amount_origin']},
            {'key': 'contract_amount_cost_included', 'label': '纳入成本金额', 'amount': metrics['contract_amount_cost_included']},
            {'key': 'contract_amount_dynamic', 'label': '动态合同额', 'amount': metrics['contract_amount_dynamic']},
            {'key': 'output_amount_confirmed', 'label': '确认产值', 'amount': metrics['output_amount_confirmed']},
            {'key': 'paid_amount', 'label': '已付款金额', 'amount': metrics['paid_amount']},
        ],
        'contracts': contracts,
    }


def _number(value):
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0
