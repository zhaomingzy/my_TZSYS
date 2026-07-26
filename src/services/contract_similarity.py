"""Shared duplicate and high-similarity checks for contract intake paths."""

import re
from difflib import SequenceMatcher


SIMILARITY_THRESHOLD = 0.85
_PUNCTUATION = re.compile(r"[\s\-_/\\,，。；;:：()（）\[\]【】{}]+")


def normalize_contract_text(value):
    return _PUNCTUATION.sub('', str(value or '').strip()).lower()


def contract_similarity_signature(values):
    return tuple(
        normalize_contract_text(values.get(key)) if key != 'contract_amount_origin'
        else str(values.get(key) or '').strip()
        for key in ('contract_no', 'project_period_id', 'contract_name', 'contract_party_a',
                    'contract_party_b', 'sign_date', 'contract_amount_origin')
    )


def _amount_matches(left, right):
    try:
        left, right = float(left), float(right)
    except (TypeError, ValueError):
        return False
    if left == right:
        return True
    return abs(left - right) <= max(abs(left), abs(right), 1.0) * 0.01


def find_similar_contracts(database, values, exclude_contract_id=None):
    """Return strict duplicates and high-name-similarity matches, best first."""
    proposed = {
        'contract_no': str(values.get('contract_no') or '').strip(),
        'project_period_id': values.get('project_period_id'),
        'contract_name': str(values.get('contract_name') or '').strip(),
        'contract_party_a': str(values.get('contract_party_a') or '').strip(),
        'contract_party_b': str(values.get('contract_party_b') or '').strip(),
        'sign_date': str(values.get('sign_date') or '').strip(),
        'contract_amount_origin': values.get('contract_amount_origin'),
    }
    name = normalize_contract_text(proposed['contract_name'])
    if not name and not proposed['contract_no']:
        return []
    rows = database.execute_query(
        '''SELECT c.contract_id, c.contract_no, c.contract_name, c.contract_party_a, c.contract_party_b,
                  c.sign_date, c.contract_amount_origin, c.project_period_id,
                  COALESCE(p.project_name, '') AS project_name, COALESCE(p.period_name, '') AS period_name
           FROM contract_master c
           LEFT JOIN project_period p ON p.project_period_id = c.project_period_id
           WHERE (? IS NULL OR c.contract_id != ?)''',
        (exclude_contract_id, exclude_contract_id),
    )
    matches = []
    for row in rows:
        row_name = normalize_contract_text(row['contract_name'])
        name_ratio = SequenceMatcher(None, name, row_name).ratio() if name and row_name else 0.0
        same_number = bool(proposed['contract_no']) and proposed['contract_no'] == str(row['contract_no'] or '').strip()
        same_fingerprint = bool(
            proposed['project_period_id']
            and proposed['project_period_id'] == row['project_period_id']
            and name and name == row_name
            and proposed['contract_party_a'] and normalize_contract_text(proposed['contract_party_a']) == normalize_contract_text(row['contract_party_a'])
            and proposed['contract_party_b'] and normalize_contract_text(proposed['contract_party_b']) == normalize_contract_text(row['contract_party_b'])
            and proposed['sign_date'] and proposed['sign_date'] == str(row['sign_date'] or '')
            and proposed['contract_amount_origin'] not in (None, '')
            and _amount_matches(proposed['contract_amount_origin'], row['contract_amount_origin'])
        )
        if not same_number and not same_fingerprint and name_ratio < SIMILARITY_THRESHOLD:
            continue
        reasons = []
        if same_number:
            reasons.append('合同编号相同')
        if same_fingerprint:
            reasons.append('业务指纹完全一致')
        if normalize_contract_text(proposed['contract_party_a']) and normalize_contract_text(proposed['contract_party_a']) == normalize_contract_text(row['contract_party_a']):
            reasons.append('甲方一致')
        if normalize_contract_text(proposed['contract_party_b']) and normalize_contract_text(proposed['contract_party_b']) == normalize_contract_text(row['contract_party_b']):
            reasons.append('乙方一致')
        if proposed['sign_date'] and proposed['sign_date'] == str(row['sign_date'] or ''):
            reasons.append('签约日期一致')
        if proposed['contract_amount_origin'] not in (None, '') and _amount_matches(proposed['contract_amount_origin'], row['contract_amount_origin']):
            reasons.append('签约金额一致或接近')
        strict = same_number or same_fingerprint
        matches.append({
            **row,
            'strict': strict,
            'similarity': round(name_ratio * 100, 1),
            'reasons': reasons or [f'合同名称相似度 {name_ratio * 100:.1f}%'],
        })
    return sorted(matches, key=lambda item: (item['strict'], item['similarity'], len(item['reasons'])), reverse=True)


def similarity_reason(match):
    prefix = '严格重复' if match['strict'] else f"名称相似度 {match['similarity']:.1f}%"
    return f"{prefix}：{'、'.join(match['reasons'])}"
