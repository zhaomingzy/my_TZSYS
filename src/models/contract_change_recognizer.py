"""Recognition and optional AI review for contract change documents."""

import json
import os
import re
import urllib.error

from src.models.ai_contract_reviewer import (
    PROVIDER_PRESETS,
    is_usable_review_value,
    load_ai_review_settings,
    parse_review_response,
    request_chat_completion,
    should_ai_review,
)
from src.models.contract_recognizer import extract_text_from_file, normalize_amount, normalize_date


CHANGE_REVIEW_FIELDS = ('change_type', 'change_no', 'change_name', 'sign_date', 'change_content', 'change_amount')
DESIGN_CHANGE_KEYWORDS = ('设计变更', '变更通知', '设计修改')
ENGINEERING_VISA_KEYWORDS = ('工程签证', '现场签证', '签证单')
CHANGE_AMOUNT_PATTERN = re.compile(
    r'(?P<label>签证增加金额|增加金额|核增金额|签证减少金额|减少金额|核减金额|扣减金额|增减金额)'
    r'\s*(?:[:：]|为|是)?\s*(?P<sign>[+-])?\s*(?:人民币|RMB|￥|¥)?\s*'
    r'(?P<amount>[0-9０-９][0-9０-９,，.．\s]*)\s*(?P<unit>万元|元)',
    re.IGNORECASE,
)


def recognize_change_file(file_path, progress_callback=None, include_source_text=False):
    if progress_callback:
        progress_callback('正在读取变更签证文件')
    text = extract_text_from_file(
        file_path,
        progress_callback=progress_callback,
        text_is_sufficient=has_required_change_fields,
    )
    if progress_callback:
        progress_callback('正在解析变更签证字段')
    recognized = recognize_change_text(text)
    recognized = review_change_recognition(
        text, recognized, file_path, progress_callback=progress_callback,
    )
    if include_source_text:
        recognized['_source_text'] = text
    if progress_callback:
        progress_callback('正在生成识别结果')
    return recognized


def recognize_change_text(text):
    text = str(text or '')
    if not text.strip():
        return {}
    recognized = {}
    change_type = infer_change_type(text)
    if change_type:
        recognized['change_type'] = change_type
    change_no = extract_labeled_value(
        text,
        ('变更编号', '设计变更编号', '签证编号', '工程签证编号', '现场签证编号', '编号'),
    )
    if change_no:
        recognized['change_no'] = change_no
    change_name = extract_labeled_value(text, ('变更名称', '设计变更名称', '签证名称', '工程签证名称', '名称'))
    if not change_name:
        change_name = infer_change_name(text, change_type)
    if change_name:
        recognized['change_name'] = change_name
    sign_date = extract_labeled_value(text, ('变更日期', '签证日期', '签发日期', '日期'))
    if sign_date:
        normalized_date = normalize_date(sign_date)
        if normalized_date:
            recognized['sign_date'] = normalized_date
    change_content = extract_section(text, ('变更内容', '设计变更内容', '签证内容', '工程签证内容', '变更事项', '签证事项'))
    if change_content:
        recognized['change_content'] = change_content
    change_amount = extract_change_amount(text)
    if change_amount:
        recognized['change_amount'] = change_amount
    return recognized


def has_required_change_fields(text):
    recognized = recognize_change_text(text)
    return all(recognized.get(field) not in (None, '') for field in CHANGE_REVIEW_FIELDS)


def extract_change_amount(text):
    for match in CHANGE_AMOUNT_PATTERN.finditer(str(text or '')):
        label = match.group('label')
        sign = match.group('sign')
        if label == '增减金额' and sign not in ('+', '-'):
            continue
        amount = normalize_amount(match.group('amount'), match.group('unit'))
        try:
            amount_number = abs(float(amount))
        except (TypeError, ValueError):
            continue
        if label in ('签证减少金额', '减少金额', '核减金额', '扣减金额') or sign == '-':
            amount_number = -amount_number
        if amount_number.is_integer():
            return str(int(amount_number))
        return f'{amount_number:.2f}'.rstrip('0').rstrip('.')
    return ''


def infer_change_type(text):
    has_design = any(keyword in text for keyword in DESIGN_CHANGE_KEYWORDS)
    has_visa = any(keyword in text for keyword in ENGINEERING_VISA_KEYWORDS)
    if has_design == has_visa:
        return ''
    return '设计变更' if has_design else '工程签证'


def extract_labeled_value(text, labels):
    label_pattern = '|'.join(re.escape(label) for label in labels)
    match = re.search(rf'(?:{label_pattern})\s*(?:[:：]|为|是)?\s*([^\n\r]+)', text, re.IGNORECASE)
    if not match:
        return ''
    value = re.sub(r'^[：:\s]+', '', match.group(1)).strip()
    return clean_value(value)


def infer_change_name(text, change_type):
    keywords = ('设计变更',) if change_type == '设计变更' else ENGINEERING_VISA_KEYWORDS
    for line in text.splitlines()[:25]:
        candidate = clean_value(line)
        if candidate and any(keyword in candidate for keyword in keywords) and len(candidate) <= 100:
            return candidate
    return ''


def extract_section(text, labels):
    label_pattern = '|'.join(re.escape(label) for label in labels)
    match = re.search(
        rf'(?:{label_pattern})\s*(?:[:：])?\s*(.+?)(?=\n\s*(?:变更编号|签证编号|变更名称|签证名称|变更日期|签证日期|'
        r'签证增加金额|增加金额|核增金额|签证减少金额|减少金额|核减金额|扣减金额|增减金额|附件|备注)|$)',
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return ''
    value = re.sub(r'\s+', ' ', match.group(1)).strip()
    return clean_value(value[:1000])


def clean_value(value):
    value = str(value or '').strip().strip('：:')
    return value[:1000]


def review_change_recognition(text, recognized, file_path='', progress_callback=None):
    reviewed = dict(recognized or {})
    settings = load_ai_review_settings()
    if not settings['enabled']:
        reviewed['_ai_review_status'] = 'AI复核未启用'
        return reviewed
    if not settings['api_key']:
        reviewed['_ai_review_status'] = 'AI复核已启用，但未配置 API Key'
        return reviewed
    if not should_ai_review(
        recognized, review_fields=CHANGE_REVIEW_FIELDS, required_fields=CHANGE_REVIEW_FIELDS,
    ):
        reviewed['_ai_review_status'] = '本地识别已满足，无需 AI 复核'
        return reviewed
    if progress_callback:
        progress_callback('当前 AI 正在复核变更签证字段')
    try:
        response = request_chat_completion(build_change_review_prompt(text, recognized, file_path), settings)
        content = response['choices'][0]['message']['content']
        corrections = parse_review_response(content)
    except (KeyError, IndexError, OSError, ValueError) as exc:
        reviewed['_ai_review_status'] = f'AI复核失败，已保留本地识别：{exc}'
        return reviewed
    reviewed = merge_change_review_values(reviewed, corrections)
    reviewed['_ai_reviewed'] = True
    reviewed['_ai_review_status'] = f"已由 {PROVIDER_PRESETS[settings['provider']]['label']} 复核"
    return reviewed


def build_change_review_prompt(text, recognized, file_path):
    candidates = {field: recognized.get(field, '') for field in CHANGE_REVIEW_FIELDS}
    return (
        '你是工程变更签证字段复核助手。请根据原始文本修正候选字段，只输出 JSON 对象。\n'
        '仅允许字段：change_type、change_no、change_name、sign_date、change_content、change_amount。\n'
        'change_type 只能是“设计变更”或“工程签证”；无法确认时返回空字符串。\n'
        'sign_date 必须为 YYYY-MM-DD；change_amount 必须是数字，增加为正数、减少为负数；'
        '不要编造编号、名称、日期、内容或金额。\n'
        f'文件名：{os.path.basename(file_path or "")}\n'
        f'本地候选：{json.dumps(candidates, ensure_ascii=False)}\n'
        f'OCR 文本：\n{str(text or "")[:18000]}'
    )


def merge_change_review_values(recognized, corrections):
    result = dict(recognized or {})
    for field in CHANGE_REVIEW_FIELDS:
        value = corrections.get(field)
        if field == 'change_type':
            value = normalize_change_type(value)
        elif field == 'sign_date' and value:
            value = normalize_date(value)
        elif field == 'change_amount' and value not in (None, ''):
            try:
                value = str(float(str(value).replace(',', '').strip()))
            except ValueError:
                value = ''
        if value and is_usable_review_value(value):
            result[field] = str(value).strip()
    return result


def normalize_change_type(value):
    value = str(value or '').strip()
    if value in ('设计变更', '设计修改', '变更通知'):
        return '设计变更'
    if value in ('工程签证', '现场签证', '签证', '签证单'):
        return '工程签证'
    return ''
