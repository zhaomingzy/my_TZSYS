"""Recognition and optional AI review for settlement documents."""

import json
import os
import re
import time

from src.models.ai_contract_reviewer import (
    PROVIDER_PRESETS,
    is_usable_review_value,
    load_ai_review_settings,
    parse_review_response,
    request_chat_completion,
    should_ai_review,
)
from src.models.contract_recognizer import extract_text_from_file, normalize_amount, normalize_date


SETTLEMENT_REVIEW_FIELDS = (
    'settlement_no', 'settlement_name', 'settlement_amount',
    'settlement_date', 'settlement_basis', 'remark',
)
SETTLEMENT_AI_TIMEOUT_SECONDS = 20
AMOUNT_PATTERN = re.compile(
    r'(?:结算金额|结算价款|结算总价|最终结算金额)\s*(?:[:：]|为|是)?\s*'
    r'(?:人民币|RMB|￥|¥)?\s*(?P<amount>[0-9０-９][0-9０-９,，.．\s]*)\s*(?P<unit>万元|元)?',
    re.IGNORECASE,
)


def clean_value(value):
    return str(value or '').strip().strip('：:')[:1000]


def extract_labeled_value(text, labels):
    pattern = '|'.join(re.escape(label) for label in labels)
    match = re.search(rf'(?:{pattern})\s*(?:[:：]|为|是)?\s*([^\n\r]+)', str(text or ''), re.IGNORECASE)
    return clean_value(match.group(1)) if match else ''


def extract_section(text, labels):
    pattern = '|'.join(re.escape(label) for label in labels)
    match = re.search(
        rf'(?:{pattern})\s*(?:[:：])?\s*(.+?)(?=\n\s*(?:结算编号|结算名称|结算日期|结算金额|备注|附件)|$)',
        str(text or ''), re.IGNORECASE | re.DOTALL,
    )
    return clean_value(re.sub(r'\s+', ' ', match.group(1))) if match else ''


def extract_settlement_amount(text):
    match = AMOUNT_PATTERN.search(str(text or ''))
    if not match:
        return ''
    try:
        value = float(normalize_amount(match.group('amount'), match.group('unit') or '元'))
    except (TypeError, ValueError):
        return ''
    if value < 0:
        return ''
    return str(int(value)) if value.is_integer() else f'{value:.2f}'.rstrip('0').rstrip('.')


def recognize_settlement_text(text):
    text = str(text or '')
    if not text.strip():
        return {}
    result = {}
    result['settlement_no'] = extract_labeled_value(text, ('结算编号', '结算单号', '编号'))
    result['settlement_name'] = extract_labeled_value(text, ('结算名称', '结算项目', '名称'))
    result['settlement_date'] = extract_labeled_value(text, ('结算日期', '结算时间', '日期'))
    if result['settlement_date']:
        result['settlement_date'] = normalize_date(result['settlement_date']) or ''
    result['settlement_amount'] = extract_settlement_amount(text)
    result['settlement_basis'] = extract_section(text, ('结算依据', '结算说明', '结算内容'))
    result['remark'] = extract_section(text, ('备注', '说明'))
    return {key: value for key, value in result.items() if value not in (None, '')}


def has_settlement_core_fields(text):
    recognized = recognize_settlement_text(text)
    return bool(recognized.get('settlement_no') and recognized.get('settlement_amount'))


def review_settlement_recognition(text, recognized, file_path='', progress_callback=None):
    reviewed = dict(recognized or {})
    settings = load_ai_review_settings()
    if not settings['enabled']:
        reviewed['_ai_review_status'] = 'AI复核未启用'
        return reviewed
    if not settings['api_key']:
        reviewed['_ai_review_status'] = 'AI复核已启用，但未配置 API Key'
        return reviewed
    if not should_ai_review(reviewed, review_fields=SETTLEMENT_REVIEW_FIELDS, required_fields=('settlement_no', 'settlement_amount')):
        reviewed['_ai_review_status'] = '本地识别已满足，无需 AI 复核'
        return reviewed
    if progress_callback:
        progress_callback('当前 AI 正在复核结算字段')
    try:
        body = request_chat_completion(
            build_settlement_review_prompt(text, reviewed, file_path),
            settings,
            timeout=SETTLEMENT_AI_TIMEOUT_SECONDS,
        )
        corrections = parse_review_response(body['choices'][0]['message']['content'])
    except (KeyError, IndexError, OSError, ValueError) as exc:
        reviewed['_ai_review_status'] = f'AI复核失败，已保留本地识别：{exc}'
        return reviewed
    for field in SETTLEMENT_REVIEW_FIELDS:
        value = corrections.get(field)
        if field == 'settlement_date' and value:
            value = normalize_date(value) or ''
        if field == 'settlement_amount' and value not in (None, ''):
            try:
                value = str(float(str(value).replace(',', '').strip()))
                if float(value) < 0:
                    value = ''
            except ValueError:
                value = ''
        if value and is_usable_review_value(value):
            reviewed[field] = str(value).strip()
    reviewed['_ai_reviewed'] = True
    reviewed['_ai_review_status'] = f"已由 {PROVIDER_PRESETS[settings['provider']]['label']} 复核"
    return reviewed


def build_settlement_review_prompt(text, recognized, file_path):
    fields = {field: recognized.get(field, '') for field in SETTLEMENT_REVIEW_FIELDS}
    return (
        '你是工程结算字段复核助手。请根据原始文本修正候选字段，只输出 JSON 对象。\n'
        '仅允许字段：settlement_no、settlement_name、settlement_amount、settlement_date、settlement_basis、remark。\n'
        '结算金额必须是非负数字，日期格式 YYYY-MM-DD，不确定时返回空字符串，不要编造。\n'
        f'文件名：{os.path.basename(file_path or "")}\n'
        f'本地候选：{json.dumps(fields, ensure_ascii=False)}\n'
        f'原始文本：\n{str(text or "")[:18000]}'
    )


def recognize_settlement_file(file_path, progress_callback=None, include_source_text=False):
    started_at = time.perf_counter()
    if progress_callback:
        progress_callback('正在读取结算文件')
    text = extract_text_from_file(
        file_path,
        progress_callback=progress_callback,
        text_is_sufficient=has_settlement_core_fields,
    )
    if progress_callback:
        progress_callback(f'正在解析结算字段（文件读取 {time.perf_counter() - started_at:.1f} 秒）')
    result = review_settlement_recognition(
        text, recognize_settlement_text(text), file_path, progress_callback,
    )
    if include_source_text:
        result['_source_text'] = text
    if progress_callback:
        progress_callback(f'正在生成识别结果（总计 {time.perf_counter() - started_at:.1f} 秒）')
    return result
