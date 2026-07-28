"""Optional Alibaba Cloud Bailian review for uncertain contract recognition."""

import json
import os
import re
import base64
import urllib.error
import urllib.request

from src.services.credential_store import CredentialStoreError, migrate_legacy_api_key, read_api_key, write_api_key
from src.runtime_paths import data_path

SETTINGS_PATH = data_path('ai_contract_review_settings.json')
DEFAULT_SETTINGS = {
    'enabled': False,
    'provider': 'bailian',
    'api_key': '',
    'model': 'qwen-plus',
    'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
}
PROVIDER_PRESETS = {
    'bailian': {
        'label': '阿里云百炼',
        'base_url': 'https://dashscope.aliyuncs.com/compatible-mode/v1',
        'models': ('qwen-plus', 'qwen-flash'),
        'default_model': 'qwen-plus',
    },
    'agnes': {
        'label': 'Agnes AI',
        'base_url': 'https://apihub.agnes-ai.com/v1',
        'models': ('agnes-2.0-flash',),
        'default_model': 'agnes-2.0-flash',
    },
    'custom': {
        'label': 'OpenAI 兼容自定义',
        'base_url': '',
        'models': (),
        'default_model': '',
    },
}
REVIEW_FIELDS = (
    'contract_name', 'contract_no', 'contract_party_a', 'contract_party_b',
    'sign_date', 'start_date', 'end_date', 'contract_amount_origin',
)
BATCH_REPAIR_FIELDS = {
    'contract_no': 80,
    'contract_name': 120,
    'contract_party_a': 100,
    'contract_party_b': 100,
    'sign_date': 20,
    'start_date': 20,
    'end_date': 20,
    'contract_amount_origin': 30,
    'payment_method_desc': 700,
}


def load_ai_review_settings():
    settings = dict(DEFAULT_SETTINGS)
    try:
        with open(SETTINGS_PATH, 'r', encoding='utf-8') as file:
            saved = json.load(file)
    except (OSError, json.JSONDecodeError):
        saved = {}
    if isinstance(saved, dict):
        settings.update({key: saved[key] for key in DEFAULT_SETTINGS if key in saved})
    try:
        migrate_legacy_api_key(settings['provider'])
    except (CredentialStoreError, OSError):
        # Existing credentials remain available under the old target if migration cannot finish.
        pass
    legacy_keys = saved.get('api_keys') if isinstance(saved.get('api_keys'), dict) else {}
    legacy_key = str(saved.get('api_key') or legacy_keys.get(settings['provider']) or '').strip()
    migration_failed = False
    if legacy_key:
        try:
            write_api_key(settings['provider'], legacy_key)
        except (CredentialStoreError, OSError):
            migration_failed = True
            settings['enabled'] = False
        _write_non_sensitive_settings(settings)
    environment_key = ''
    if settings['provider'] == 'bailian':
        environment_key = os.getenv('DASHSCOPE_API_KEY', '')
    elif settings['provider'] == 'agnes':
        environment_key = os.getenv('AGNES_API_KEY', '')
    try:
        stored_key = read_api_key(settings['provider'])
    except (CredentialStoreError, OSError):
        stored_key = ''
        settings['enabled'] = False
    settings['api_key'] = environment_key or stored_key
    settings['credential_migration_failed'] = migration_failed
    return settings


def save_ai_review_settings(settings):
    saved = dict(DEFAULT_SETTINGS)
    saved.update({key: settings.get(key, saved[key]) for key in saved})
    saved['enabled'] = bool(saved['enabled'])
    saved['provider'] = str(saved['provider']).strip() or DEFAULT_SETTINGS['provider']
    if saved['provider'] not in PROVIDER_PRESETS:
        saved['provider'] = DEFAULT_SETTINGS['provider']
    api_key = str(settings.get('api_key') or '').strip()
    if api_key:
        write_api_key(saved['provider'], api_key)
    saved['model'] = str(saved['model']).strip() or DEFAULT_SETTINGS['model']
    saved['base_url'] = str(saved['base_url']).rstrip('/') or DEFAULT_SETTINGS['base_url']
    _write_non_sensitive_settings(saved)
    saved['api_key'] = api_key or read_api_key(saved['provider'])
    return saved


def _write_non_sensitive_settings(settings):
    saved = {
        key: settings.get(key, DEFAULT_SETTINGS[key])
        for key in ('enabled', 'provider', 'model', 'base_url')
    }
    os.makedirs(os.path.dirname(SETTINGS_PATH), exist_ok=True)
    with open(SETTINGS_PATH, 'w', encoding='utf-8') as file:
        json.dump(saved, file, ensure_ascii=False, indent=2)


def should_ai_review(recognized, review_fields=None, required_fields=None):
    review_fields = tuple(review_fields or REVIEW_FIELDS)
    required_fields = tuple(required_fields or (
        'contract_name', 'contract_party_a', 'contract_party_b', 'sign_date',
    ))
    if any(not recognized.get(field) for field in required_fields):
        return True
    recognized_count = sum(bool(recognized.get(field)) for field in review_fields)
    if review_fields and recognized_count / len(review_fields) < 0.75:
        return True
    values = ' '.join(str(recognized.get(field) or '') for field in review_fields)
    return bool(re.search(r'[」讠阝�]|.{121,}', values))


def review_contract_recognition(
    text, recognized, file_path='', progress_callback=None,
    force_review=False, review_fields=None, required_fields=None, layout_context='',
):
    """Return local fields amended by AI only when optional review is configured."""
    settings = load_ai_review_settings()
    settings.setdefault('provider', DEFAULT_SETTINGS['provider'])
    if not settings['enabled']:
        return recognized
    if not settings['api_key']:
        reviewed = dict(recognized)
        reviewed['_ai_review_status'] = 'AI复核已启用，但未配置 API Key'
        return reviewed
    if not force_review and not should_ai_review(
        recognized, review_fields=review_fields, required_fields=required_fields,
    ):
        reviewed = dict(recognized)
        reviewed['_ai_review_status'] = '本地识别已满足，无需 AI 复核'
        return reviewed

    if progress_callback:
        progress_callback('当前 AI 正在复核')
    prompt = build_review_prompt(
        text, recognized, file_path, review_fields=review_fields, layout_context=layout_context,
    )
    try:
        response = call_chat_completion(prompt, settings)
        corrections = parse_review_response(response)
    except (OSError, ValueError, urllib.error.URLError) as exc:
        reviewed = dict(recognized)
        reviewed['_ai_review_status'] = f'AI复核失败，已保留本地识别：{exc}'
        return reviewed

    reviewed = dict(recognized)
    allowed_fields = set(review_fields or REVIEW_FIELDS)
    for field, value in corrections.items():
        if field in allowed_fields and is_usable_review_value(value):
            reviewed[field] = value
    reviewed['_ai_reviewed'] = True
    reviewed['_ai_review_status'] = f"已由 {PROVIDER_PRESETS[settings['provider']]['label']} 复核"
    reviewed['_confidence'] = max(float(reviewed.get('_confidence') or 0), 0.8)
    return reviewed


def build_review_prompt(text, recognized, file_path, review_fields=None, layout_context=''):
    source_text = (text or '')[:18000]
    fields = tuple(review_fields or REVIEW_FIELDS)
    candidates = {field: recognized.get(field, '') for field in fields}
    requested_fields = ', '.join(fields)
    return (
        '你是合同字段复核助手。请根据 OCR 文本修正候选字段，只输出 JSON 对象。\n'
        f'本次仅需要复核字段：{requested_fields}。\n'
        '规则：无法确认的字段保留候选值；合同金额必须是原始合同总价，不能取税金、付款比例、违约金或暂估价；'
        '单位名称只保留组织全称；日期格式 YYYY-MM-DD；不要编造。\n'
        f'文件名：{os.path.basename(file_path or "")}\n'
        f'本地候选：{json.dumps(candidates, ensure_ascii=False)}\n'
        f'版面关键区块（含页码）：\n{layout_context[:9000] or "无"}\n'
        f'OCR 文本：\n{source_text}'
    )


def call_chat_completion(prompt, settings, messages=None):
    body = request_chat_completion(prompt, settings, messages=messages)
    try:
        return body['choices'][0]['message']['content']
    except (KeyError, IndexError, TypeError) as exc:
        raise ValueError('AI 接口未返回可用复核结果') from exc


def test_ai_review_connection(settings):
    """Make a minimal request to verify the configured compatible API."""
    body = request_chat_completion('请仅回复：连接成功', settings)
    return str(body.get('model') or settings['model'])


def review_handwritten_contract_number(image_path, local_candidate='', progress_callback=None):
    """Read a small suspected handwritten contract-number crop using the active vision API."""
    settings = load_ai_review_settings()
    if not settings['enabled']:
        return '', 'AI复核未启用'
    if not settings['api_key']:
        return '', 'AI复核已启用，但未配置 API Key'
    if progress_callback:
        progress_callback('正在放大识别疑似手写合同编号')
    try:
        with open(image_path, 'rb') as image_file:
            encoded = base64.b64encode(image_file.read()).decode('ascii')
        prompt = (
            '请识别图片中手写或印刷的合同编号。只输出 JSON 对象，例如 '
            '{"contract_no":"HT-2026-001"}。看不清或为空时返回 {"contract_no":""}。'
            f'本地 OCR 候选：{local_candidate or "无"}。不要猜测，不要输出其他字段。'
        )
        messages = [
            {'role': 'system', 'content': '严格返回 JSON，不要使用 Markdown。'},
            {'role': 'user', 'content': [
                {'type': 'text', 'text': prompt},
                {'type': 'image_url', 'image_url': {'url': f'data:image/png;base64,{encoded}'}},
            ]},
        ]
        response = call_chat_completion(prompt, settings, messages=messages)
        value = str(parse_review_response(response).get('contract_no') or '').strip()
        if not value:
            return '', 'AI 未识别出合同编号'
        return value, ''
    except (OSError, ValueError, urllib.error.URLError) as exc:
        return '', f'AI 图片识别失败：{exc}'


def suspicious_batch_repair_fields(recognized):
    """Return only field values that have clear OCR overflow or formatting symptoms."""
    suspicious = {}
    clause_markers = ('签订', '签约', '合同价款', '付款方式', '以下简称')
    for field, maximum in BATCH_REPAIR_FIELDS.items():
        value = str((recognized or {}).get(field) or '').strip()
        if not value:
            continue
        if len(value) > maximum or '\n' in value or re.search(r'[」讠阝�]', value):
            suspicious[field] = value
            continue
        if field in {'contract_party_a', 'contract_party_b'} and (
            re.search(r'^(?:甲方|乙方|发包人|承包人)\s*[:：]', value)
            or any(marker in value for marker in clause_markers)
        ):
            suspicious[field] = value
        elif field == 'contract_no' and not re.fullmatch(r'[\u4e00-\u9fffA-Za-z0-9_\-./()（）]+', value):
            suspicious[field] = value
        elif field in {'sign_date', 'start_date', 'end_date'} and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            suspicious[field] = value
        elif field == 'contract_amount_origin' and not re.fullmatch(r'\d+(?:\.\d+)?', value):
            suspicious[field] = value
    return suspicious


def repair_batch_recognition_fields(recognized, file_path='', progress_callback=None):
    """Conservatively repair only obvious OCR field overflow before batch preview."""
    repaired = dict(recognized or {})
    candidates = suspicious_batch_repair_fields(repaired)
    if not candidates:
        repaired['_batch_ai_repair_status'] = '未发现明显字段异常，无需 AI 修复'
        return repaired
    settings = load_ai_review_settings()
    if not settings['enabled'] or not settings['api_key']:
        repaired['_batch_ai_repair_status'] = '存在明显字段异常，未启用或未配置 AI 修复'
        return repaired
    if progress_callback:
        progress_callback('当前 AI 正在修复明显字段异常')
    prompt = (
        '你是合同 OCR 字段清洗助手。只修复下列候选字段的明显错误，只输出 JSON 对象。\n'
        '规则：删除字段标签、条款尾部、括号说明和明显 OCR 乱码；单位名称只保留组织全称；'
        '日期必须是 YYYY-MM-DD，金额必须是纯数字。无法从证据确认或字段明显错误时，'
        '必须把该字段返回空字符串，不得猜测或补写。不要返回候选之外的字段。\n'
        f'文件名：{os.path.basename(file_path or "")}\n'
        f'待修复候选：{json.dumps(candidates, ensure_ascii=False)}\n'
        f'版面关键区块：\n{str(repaired.get("_layout_context") or "无")[:9000]}'
    )
    try:
        corrections = parse_review_response(call_chat_completion(prompt, settings))
    except (OSError, ValueError, urllib.error.URLError) as exc:
        repaired['_batch_ai_repair_status'] = f'AI 修复失败，已保留识别结果：{exc}'
        return repaired
    cleared = []
    changed = []
    for field, old_value in candidates.items():
        if field not in corrections:
            continue
        value = str(corrections[field] or '').strip()
        if not value:
            repaired[field] = ''
            cleared.append(field)
        elif len(value) <= BATCH_REPAIR_FIELDS[field] and value != old_value:
            repaired[field] = value
            changed.append(field)
    summary = []
    if changed:
        summary.append('已修正：' + '、'.join(changed))
    if cleared:
        summary.append('已清空待人工填写：' + '、'.join(cleared))
    repaired['_batch_ai_repair_status'] = '；'.join(summary) or 'AI 未返回可确认的修复结果'
    return repaired


def request_chat_completion(prompt, settings, timeout=45, messages=None):
    payload = json.dumps({
        'model': settings['model'],
        'temperature': 0,
        'messages': messages or [
            {'role': 'system', 'content': '严格返回 JSON，不要使用 Markdown。'},
            {'role': 'user', 'content': prompt},
        ],
    }).encode('utf-8')
    request = urllib.request.Request(
        f"{settings['base_url']}/chat/completions",
        data=payload,
        headers={
            'Authorization': f"Bearer {settings['api_key']}",
            'Content-Type': 'application/json',
        },
        method='POST',
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode('utf-8'))
    except urllib.error.HTTPError as exc:
        details = exc.read().decode('utf-8', errors='replace')[:300]
        raise ValueError(f'AI 接口返回 {exc.code}: {details}') from exc


def parse_review_response(content):
    text = str(content or '').strip()
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text, flags=re.IGNORECASE)
    try:
        result = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError('AI复核结果不是有效 JSON') from exc
    if not isinstance(result, dict):
        raise ValueError('AI复核结果格式无效')
    return result


def is_usable_review_value(value):
    value = str(value or '').strip()
    return bool(value) and len(value) <= 1000
