"""UI-neutral operations for the contract master ledger."""

from src.models.attachment_manager import create_attachment_record
from src.models.contract_recognizer import recognized_to_contract_row
from src.models.db_manager import db
from src.services.contract_deletion_service import cascade_delete_contracts


PERFORMANCE_STATUS = {'履行中': 0, '履约结束': 1, '违约结束': 2, '已终止': 3}
SETTLEMENT_STATUS = {'未结算': 0, '结算中': 1, '已结算': 2, '无需结算': 3}
PERFORMANCE_STATUS_LABELS = {value: key for key, value in PERFORMANCE_STATUS.items()}
SETTLEMENT_STATUS_LABELS = {value: key for key, value in SETTLEMENT_STATUS.items()}


def parse_amount(value):
    try:
        amount = float(str(value or '').strip() or 0)
    except ValueError as exc:
        raise ValueError('签约金额必须是数字') from exc
    if amount < 0:
        raise ValueError('签约金额不能为负数')
    return amount


def project_period_options():
    return db.get_project_period_options(include_inactive=True)


def list_contracts():
    db.refresh_contract_rollups()
    return db.execute_query(
        '''SELECT c.contract_id, c.contract_no, c.contract_name,
                  COALESCE(p.project_name, '') || CASE WHEN COALESCE(p.period_name, '') = '' THEN '' ELSE ' / ' || p.period_name END AS project_period,
                  c.sign_date, c.contract_amount_origin,
                  (COALESCE(c.contract_amount_origin, 0) - COALESCE(c.contract_amount_non_cost, 0)) AS contract_amount_cost_included,
                  c.contract_amount_dynamic,
                  c.paid_amount, c.project_period_id, c.performance_status, c.settlement_status,
                  c.created_at, c.updated_at
           FROM contract_master c
           LEFT JOIN project_period p ON p.project_period_id = c.project_period_id
           ORDER BY c.contract_id DESC'''
    )


def get_contract(contract_id):
    return db.get_contract_detail(contract_id)


def dashboard_metrics():
    db.refresh_contract_rollups()
    row = db.execute_query(
        '''SELECT COUNT(*) AS contract_count,
                  COALESCE(SUM(contract_amount_origin), 0) AS origin_amount,
                  COALESCE(SUM(contract_amount_dynamic), 0) AS dynamic_amount,
                  COALESCE(SUM(paid_amount), 0) AS paid_amount
           FROM contract_master'''
    )[0]
    return row, list_contracts()[:8]


def save_contract(values, contract_id=None, file_path=None):
    contract_no = (values.get('contract_no') or '').strip()
    contract_name = (values.get('contract_name') or '').strip()
    period_id = values.get('project_period_id')
    if not contract_no or not contract_name:
        raise ValueError('合同编号和合同名称不能为空')
    if not period_id:
        raise ValueError('请选择项目分期')
    settlement_required = values.get('settlement_required')
    settlement_status = (
        SETTLEMENT_STATUS['无需结算']
        if settlement_required in (0, False, '否')
        else SETTLEMENT_STATUS.get(values.get('settlement_status'), 0)
    )
    signing_amount = parse_amount(values.get('contract_amount_origin'))
    non_cost_amount = parse_amount(values.get('contract_amount_non_cost'))
    if non_cost_amount > signing_amount:
        raise ValueError('不纳入成本金额不得大于签约金额')
    params = (
        contract_no, contract_name,
        (values.get('contract_party_a') or '').strip(),
        (values.get('contract_party_b') or '').strip(),
        (values.get('sign_date') or '').strip(),
        (values.get('start_date') or '').strip(),
        (values.get('end_date') or '').strip(),
        signing_amount,
        non_cost_amount,
        1 if values.get('is_cross_period') else 0,
        PERFORMANCE_STATUS.get(values.get('performance_status'), 0),
        settlement_required,
        settlement_status,
        (values.get('payment_method_desc') or '').strip(),
        int(period_id),
    )
    if contract_id:
        db.execute_write(
            '''UPDATE contract_master SET contract_no=?, contract_name=?, contract_party_a=?, contract_party_b=?,
               sign_date=?, start_date=?, end_date=?, contract_amount_origin=?, contract_amount_non_cost=?, is_cross_period=?,
               performance_status=?, settlement_required=?, settlement_status=?, payment_method_desc=?, project_period_id=?, updated_at=CURRENT_TIMESTAMP
               WHERE contract_id=?''', params + (contract_id,)
        )
    else:
        contract_id = db.execute_write(
            '''INSERT INTO contract_master (contract_no, contract_name, contract_party_a, contract_party_b,
               sign_date, start_date, end_date, contract_amount_origin, contract_amount_non_cost, is_cross_period, performance_status,
               settlement_required, settlement_status, payment_method_desc, project_period_id)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)''', params
        )
    if file_path:
        attachment = create_attachment_record(file_path, 'contract_master', contract_id, '合同主档附件')
        db.execute_write('UPDATE contract_master SET file_id=? WHERE contract_id=?', (str(attachment['attachment_id']), contract_id))
    db.refresh_contract_rollups(contract_id)
    return contract_id


def delete_contract(contract_id):
    return cascade_delete_contracts(db, [contract_id])


def save_recognized_contract(file_path, recognized, project_period_id):
    row = recognized_to_contract_row(recognized, fallback_name=file_path)
    contract_id = save_contract({
        **row,
        'project_period_id': project_period_id,
        'performance_status': '履行中',
        'settlement_status': '未结算',
        'is_cross_period': False,
    })
    attachment = create_attachment_record(file_path, 'contract_master', contract_id, '批量识别导入合同附件')
    db.execute_write(
        '''UPDATE contract_master SET file_id=?, recognition_status=2, recognition_confidence=?, data_source=2,
           updated_at=CURRENT_TIMESTAMP WHERE contract_id=?''',
        (str(attachment['attachment_id']), row.get('recognition_confidence'), contract_id),
    )
    return contract_id
