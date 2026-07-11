import html
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from xml.etree import ElementTree

from docx import Document


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..'))
PDF_EXTRACT_SCRIPT = os.path.join(PROJECT_ROOT, 'scripts', 'extract_pdf_text.mjs')
WINDOWS_OCR_SCRIPT = os.path.join(PROJECT_ROOT, 'scripts', 'ocr_images_windows.ps1')
SUPPORTED_EXTENSIONS = {'.docx', '.pdf'}

FULLWIDTH_TRANSLATION = str.maketrans({
    '０': '0', '１': '1', '２': '2', '３': '3', '４': '4',
    '５': '5', '６': '6', '７': '7', '８': '8', '９': '9',
    '，': ',', '．': '.', '：': ':', '（': '(', '）': ')',
})

FIELD_PATTERNS = {
    'contract_no': [
        r'(?:合同编号|合同号|协议编号|编号)\s*[:：]?\s*([A-Za-z0-9_\-./()（）]+)',
    ],
    'contract_party_a': [
        r'(?:委托单位)\s*[:：]?\s*([^\n\r]+)',
        r'(?:甲方|发包人|发包方|委托方|建设单位)\s*[:：]\s*([^\n\r]+)',
    ],
    'contract_party_b': [
        r'(?:测绘单位|测量单位|受托单位)\s*[:：]?\s*([^\n\r]+)',
        r'(?:乙方|承包人|承包方|受托方|供应商|施工单位)\s*[:：]\s*([^\n\r]+)',
    ],
    'sign_date': [
        r'(?:签约日期|签订日期|签署日期|签订时间|合同签订日期)\s*[:：]?\s*([0-9０-９]{4}\s*[年/\-.]\s*[0-9０-９]{1,2}\s*[月/\-.]\s*[0-9０-９]{1,2}\s*日?)',
    ],
    'start_date': [
        r'(?:履约开始|开始日期|合同开始日期|开工日期|计划开工日期)\s*[:：]?\s*([0-9０-９]{4}\s*[年/\-.]\s*[0-9０-９]{1,2}\s*[月/\-.]\s*[0-9０-９]{1,2}\s*日?)',
    ],
    'end_date': [
        r'(?:履约结束|结束日期|合同结束日期|竣工日期|计划竣工日期)\s*[:：]?\s*([0-9０-９]{4}\s*[年/\-.]\s*[0-9０-９]{1,2}\s*[月/\-.]\s*[0-9０-９]{1,2}\s*日?)',
    ],
    'payment_method_desc': [
        r'(?:付款方式|支付方式|结算方式)(?:及要求)?\s*[:：]\s*([^\n\r]+)',
    ],
}

CONTRACT_NAME_PATTERNS = [
    r'(?:合同名称|合同名|协议名称)\s*[:：]\s*([^\n\r]+)',
]

PROJECT_NAME_PATTERNS = [
    r'(?:工程名称|项目名称)\s*[:：]\s*([^\n\r]+)',
]

AMOUNT_CONTEXT_PATTERN = re.compile(
    r'(合同金额|原始金额|合同价款|合同总价|合同协议价款|协议价款|签约合同价|'
    r'暂定合同总价|暂定总价|暂定价|中标价格|中标价|工程造价|'
    r'金额[（(]\s*小写\s*[）)])',
    re.IGNORECASE,
)

AMOUNT_VALUE_PATTERN = re.compile(
    r'(?:人民币|RMB|￥|¥)?\s*'
    r'([0-9０-９][0-9０-９,，.．\s]*[0-9０-９])\s*'
    r'(万元|元)'
)

EMPTY_VALUE_PATTERNS = [
    r'^[年月日:/\-.()\s]+$',
    r'^(无|暂无|空|待定|未定|/|-)$',
]


def extract_text_from_file(file_path):
    """Return text for supported local contract files."""
    if not file_path:
        raise ValueError('file_path is required')
    if not os.path.isfile(file_path):
        raise FileNotFoundError(file_path)

    ext = os.path.splitext(file_path)[1].lower()
    if ext == '.docx':
        return extract_text_from_docx(file_path)
    if ext == '.pdf':
        return extract_text_from_pdf(file_path)
    if ext == '.doc':
        raise ValueError('暂不支持旧版 .doc 文件，请另存为 .docx 或 PDF 后再识别')
    raise ValueError(f'暂不支持自动读取 {ext or "无扩展名"} 文件，仅支持 Word .docx 和文本型 PDF')


def extract_text_from_docx(file_path):
    document = Document(file_path)
    parts = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            parts.append(text)
    for table in document.tables:
        for row in table.rows:
            cells = [cell.text.strip() for cell in row.cells if cell.text.strip()]
            if cells:
                parts.append(' '.join(cells))
    xml_text = extract_docx_xml_text(file_path)
    if xml_text:
        parts.append(xml_text)
    return '\n'.join(parts)


def extract_docx_xml_text(file_path):
    """Read Word XML text that python-docx can miss, such as revised runs."""
    namespace = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    text_tags = {f'{namespace}t', f'{namespace}delText'}
    break_tags = {f'{namespace}p', f'{namespace}br', f'{namespace}tab'}
    parts = []

    try:
        with zipfile.ZipFile(file_path) as archive:
            xml = archive.read('word/document.xml')
    except (KeyError, zipfile.BadZipFile):
        return ''

    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        plain = re.sub(r'<[^>]+>', '', xml.decode('utf-8', errors='ignore'))
        return html.unescape(plain)

    def walk(node):
        if node.tag in text_tags and node.text:
            parts.append(node.text)
        elif node.tag in break_tags:
            parts.append('\n')
        for child in node:
            walk(child)

    walk(root)
    text = html.unescape(''.join(parts))
    lines = [' '.join(line.split()) for line in text.splitlines()]
    return '\n'.join(line for line in lines if line)


def extract_text_from_pdf(file_path):
    text = extract_text_from_text_pdf(file_path)
    if should_fallback_to_pdf_ocr(text):
        ocr_text = extract_text_from_scanned_pdf(file_path)
        if text and ocr_text:
            return merge_pdf_text_sources(text, ocr_text)
        return ocr_text or text
    return text


def extract_text_from_text_pdf(file_path):
    if not os.path.isfile(PDF_EXTRACT_SCRIPT):
        raise ValueError('PDF 文本提取脚本不存在，无法识别 PDF')

    env = os.environ.copy()
    node_modules = find_node_modules()
    if node_modules:
        env['NODE_PATH'] = node_modules

    try:
        completed = subprocess.run(
            ['node', PDF_EXTRACT_SCRIPT, file_path],
            check=False,
            capture_output=True,
            text=True,
            encoding='utf-8',
            env=env,
            timeout=60,
        )
    except FileNotFoundError as exc:
        raise ValueError('当前环境未找到 Node.js，无法提取 PDF 文本') from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError('PDF 文本提取超时') from exc

    if completed.returncode != 0:
        message = completed.stderr.strip() or completed.stdout.strip() or 'PDF 文本提取失败'
        raise ValueError(message)
    return completed.stdout.strip()


def extract_text_from_scanned_pdf(file_path):
    if os.name != 'nt':
        raise ValueError('未从 PDF 中提取到文本；当前 OCR 兜底仅支持 Windows 扫描 PDF')
    if not os.path.isfile(WINDOWS_OCR_SCRIPT):
        raise ValueError('未从 PDF 中提取到文本，且 Windows OCR 脚本不存在')

    pdftoppm = find_executable('pdftoppm')
    if not pdftoppm:
        raise ValueError('未从 PDF 中提取到文本，且未找到 pdftoppm，无法将扫描 PDF 转为图片 OCR')

    powershell = find_executable('powershell') or find_executable('pwsh')
    if not powershell:
        raise ValueError('未从 PDF 中提取到文本，且未找到 PowerShell，无法调用 Windows OCR')

    with tempfile.TemporaryDirectory(prefix='contract_pdf_ocr_') as temp_dir:
        image_prefix = os.path.join(temp_dir, 'page')
        render = subprocess.run(
            [pdftoppm, '-png', '-r', '200', file_path, image_prefix],
            check=False,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=120,
        )
        if render.returncode != 0:
            message = render.stderr.strip() or render.stdout.strip() or '扫描 PDF 图片渲染失败'
            raise ValueError(message)

        image_paths = sorted(
            os.path.join(temp_dir, name)
            for name in os.listdir(temp_dir)
            if name.lower().endswith('.png')
        )
        if not image_paths:
            raise ValueError('扫描 PDF 未渲染出可 OCR 的图片页面')

        ocr = subprocess.run(
            [
                powershell,
                '-NoProfile',
                '-ExecutionPolicy',
                'Bypass',
                '-File',
                WINDOWS_OCR_SCRIPT,
                '-Language',
                'zh-Hans-CN',
                '-ImagePathList',
                '|'.join(image_paths),
            ],
            check=False,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=180,
        )
        if ocr.returncode != 0:
            message = ocr.stderr.strip() or ocr.stdout.strip() or 'Windows OCR 识别失败'
            raise ValueError(message)
        text = normalize_ocr_text(ocr.stdout.strip())
        if not text:
            raise ValueError('扫描 PDF OCR 未识别到文本，请确认文件清晰度或语言包')
        return text


def should_fallback_to_pdf_ocr(text):
    text = (text or '').strip()
    if not text:
        return True

    normalized = re.sub(r'\s+', '', text)
    if len(normalized) < 80:
        return True

    cjk_count = len(re.findall(r'[\u4e00-\u9fff]', text))
    keyword_hits = sum(
        1
        for keyword in ('合同', '协议', '甲方', '乙方', '发包人', '承包人', '金额', '价款', '签订')
        if keyword in text
    )
    if cjk_count < 12 and keyword_hits == 0:
        return True
    if keyword_hits == 0 and len(normalized) < 200:
        return True
    return False


def merge_pdf_text_sources(text, ocr_text):
    parts = []
    seen = set()
    for chunk in (text, ocr_text):
        for line in chunk.splitlines():
            normalized = clean_value(line)
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            parts.append(normalized)
    return '\n'.join(parts)


def normalize_ocr_text(text):
    normalized_lines = []
    for line in text.splitlines():
        compact = compact_ocr_spaced_line(line)
        normalized_lines.append(compact)
    return '\n'.join(line for line in normalized_lines if line.strip())


def compact_ocr_spaced_line(line):
    tokens = [token for token in re.split(r'\s+', line.strip()) if token]
    if len(tokens) < 4:
        return line.strip()

    short_tokens = sum(1 for token in tokens if len(token) <= 2)
    cjk_tokens = sum(1 for token in tokens if re.search(r'[\u4e00-\u9fff]', token))
    if short_tokens / len(tokens) >= 0.7 and cjk_tokens >= 2:
        return ''.join(tokens)
    return ' '.join(tokens)


def find_executable(name):
    candidates = [
        os.path.join(
            os.path.expanduser('~'),
            '.cache', 'codex-runtimes', 'codex-primary-runtime',
            'dependencies', 'native', 'poppler', 'Library', 'bin', f'{name}.exe',
        ),
        os.path.join(
            os.path.expanduser('~'),
            '.cache', 'codex-runtimes', 'codex-primary-runtime',
            'dependencies', 'bin', f'{name}.cmd',
        ),
        os.path.join(
            os.path.expanduser('~'),
            '.cache', 'codex-runtimes', 'codex-primary-runtime',
            'dependencies', 'bin', f'{name}.exe',
        ),
    ]
    found = shutil.which(name)
    if found:
        candidates.append(found)
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def find_node_modules():
    candidates = []
    env_node_path = os.environ.get('NODE_PATH')
    if env_node_path:
        candidates.extend(env_node_path.split(os.pathsep))
    candidates.extend([
        os.path.join(PROJECT_ROOT, 'node_modules'),
        os.path.join(
            os.path.expanduser('~'),
            '.cache', 'codex-runtimes', 'codex-primary-runtime',
            'dependencies', 'node', 'node_modules',
        ),
    ])
    for candidate in candidates:
        if candidate and os.path.isdir(os.path.join(candidate, 'pdfjs-dist')):
            return candidate
    return None


def recognize_contract_text(text):
    """Extract contract fields from plain text using conservative rules."""
    if not text:
        return {}

    recognized = {}
    title = infer_contract_title(text)
    explicit_name = extract_first_match(text, CONTRACT_NAME_PATTERNS)
    project_name = extract_first_match(text, PROJECT_NAME_PATTERNS)
    contract_name = choose_contract_name(title, explicit_name, project_name)
    if contract_name:
        recognized['contract_name'] = contract_name

    for field, patterns in FIELD_PATTERNS.items():
        for pattern in patterns:
            match = re.search(pattern, text, flags=re.IGNORECASE)
            if not match:
                continue
            value = sanitize_field_value(field, match.group(1))
            if field.endswith('_date'):
                value = normalize_date(value)
            if is_meaningful_value(value):
                recognized[field] = value
                break

    amount = extract_contract_amount(text)
    if amount:
        recognized['contract_amount_origin'] = amount

    return {key: value for key, value in recognized.items() if value not in (None, '')}


def extract_first_match(text, patterns):
    for pattern in patterns:
        match = re.search(pattern, text, flags=re.IGNORECASE)
        if match:
            value = sanitize_field_value('contract_name', match.group(1))
            if is_meaningful_value(value):
                return value
    return ''


def choose_contract_name(title, explicit_name, project_name):
    title = sanitize_field_value('contract_name', title)
    explicit_name = sanitize_field_value('contract_name', explicit_name)
    project_name = sanitize_field_value('contract_name', project_name)
    if explicit_name and '合同' in explicit_name:
        return explicit_name
    if title and '合同' in title:
        return title
    if explicit_name:
        return explicit_name
    if title:
        return title
    return project_name


def extract_contract_amount(text):
    candidates = []
    for context_match in AMOUNT_CONTEXT_PATTERN.finditer(text):
        start = max(0, context_match.start() - 80)
        window = text[context_match.end():context_match.end() + 260]
        amount_match = AMOUNT_VALUE_PATTERN.search(window)
        if not amount_match:
            continue
        amount = normalize_amount(amount_match.group(1), amount_match.group(2) or '')
        if amount:
            local_context = text[start:context_match.end()] + window[:120]
            candidates.append((
                score_amount_candidate(context_match.group(1), local_context, amount, context_match.start()),
                amount,
            ))
    if not candidates:
        return ''
    candidates.sort(key=lambda item: item[0], reverse=True)
    best_score, best_amount = candidates[0]
    return best_amount if best_score > -50 else ''


def score_amount_candidate(context, window, amount, position):
    score = -position / 1000000
    bad_keywords = (
        '违约金', '罚款', '赔偿', '延期', '逾期', '处罚', '保修金',
        '质保金', '暂估价', '暂列金额',
        '付款比例', '支付比例', '比例',
    )
    if any(keyword in window for keyword in bad_keywords):
        score -= 80
    if '暂估价' in context or '税金' in context or '税额' in context:
        score -= 100
    if context in ('合同金额', '原始金额', '合同价款', '合同总价', '签约合同价', '合同协议价款', '协议价款'):
        score += 80
    if context in ('金额（小写）', '金额(小写)'):
        score += 70
    if context in ('暂定合同总价', '暂定总价', '暂定价'):
        score += 35
    if context in ('中标价格', '中标价', '工程造价'):
        score += 20
    if '大写' in window and '小写' in window:
        score += 20
    try:
        numeric_amount = float(amount)
    except ValueError:
        numeric_amount = 0
    if numeric_amount >= 100000:
        score += 20
    elif numeric_amount < 10000:
        score -= 20
    score += min(numeric_amount / 1000000000, 1)
    return score


def infer_contract_title(text):
    lines = [clean_value(line) for line in text.splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return ''

    cover_lines = []
    for line in lines[:24]:
        if re.match(r'^(发包人|承包人|甲方|乙方|工程名称|工程地点|合同编号|签订时间)\s*[:：]', line):
            break
        if looks_like_contract_title_line(line):
            cover_lines.append(line)
        if len(cover_lines) >= 3:
            break

    if cover_lines:
        return ''.join(cover_lines)
    return ''


def looks_like_contract_title_line(line):
    if len(line) > 80:
        return False
    title_keywords = ('合同', '协议', '施工', '总承包', '标段', '项目')
    return any(keyword in line for keyword in title_keywords)


def recognize_contract_file(file_path):
    text = extract_text_from_file(file_path)
    recognized = recognize_contract_text(text)
    recognized['_source_text_length'] = len(text)
    recognized['_confidence'] = estimate_confidence(recognized)
    return recognized


def batch_recognize_contract_files(file_paths):
    results = []
    for file_path in file_paths:
        try:
            recognized = recognize_contract_file(file_path)
            results.append({
                'file_path': file_path,
                'recognized': recognized,
                'error': '',
            })
        except Exception as exc:
            results.append({
                'file_path': file_path,
                'recognized': {},
                'error': str(exc),
            })
    return results


def estimate_confidence(recognized):
    business_fields = [field for field in recognized if not field.startswith('_')]
    return round(min(1.0, len(business_fields) / 8), 2)


def recognized_to_contract_row(recognized, fallback_name=''):
    base = os.path.splitext(os.path.basename(fallback_name))[0] if fallback_name else ''
    contract_no = recognized.get('contract_no') or base
    contract_name = recognized.get('contract_name') or base or contract_no
    return {
        'contract_no': contract_no,
        'contract_name': contract_name,
        'contract_party_a': recognized.get('contract_party_a', ''),
        'contract_party_b': recognized.get('contract_party_b', ''),
        'sign_date': recognized.get('sign_date', ''),
        'start_date': recognized.get('start_date', ''),
        'end_date': recognized.get('end_date', ''),
        'contract_amount_origin': recognized.get('contract_amount_origin', '0') or '0',
        'payment_method_desc': recognized.get('payment_method_desc', ''),
        'recognition_confidence': recognized.get('_confidence'),
    }


def clean_value(value):
    value = (value or '').strip()
    value = re.sub(r'\s+', ' ', value)
    return value.strip(' ：:，,。；;、')


def sanitize_field_value(field, value):
    value = clean_value(value)
    if not value:
        return value

    stop_tokens = {
        'contract_name': ('项目地点', '工程地点', '合同编号', '签订时间', '甲方', '乙方', '委托单位', '测绘单位'),
        'contract_party_a': ('（以下简称', '(以下简称', '测绘单位', '乙方', '承包人', '受托方', '甲乙双方'),
        'contract_party_b': ('（以下简称', '(以下简称', '甲乙双方', '第一章', '第二章'),
        'payment_method_desc': ('结算方式', '收费标准', '第四章', '第五章'),
    }
    for token in stop_tokens.get(field, ()):
        index = value.find(token)
        if index > 0:
            value = value[:index]
            break
    return clean_value(value)


def is_meaningful_value(value):
    value = clean_value(value)
    if not value:
        return False
    for pattern in EMPTY_VALUE_PATTERNS:
        if re.match(pattern, value):
            return False
    return True


def normalize_date(value):
    value = clean_value(value).translate(FULLWIDTH_TRANSLATION)
    value = re.sub(r'\s+', '', value)
    match = re.search(r'([0-9]{4})[年/\-.]([0-9]{1,2})[月/\-.]([0-9]{1,2})日?', value)
    if not match:
        return value
    year, month, day = match.groups()
    return f'{int(year):04d}-{int(month):02d}-{int(day):02d}'


def normalize_amount(value, unit=''):
    value = clean_value(value).translate(FULLWIDTH_TRANSLATION)
    value = re.sub(r'\s+', '', value).replace(',', '')
    if not value:
        return ''
    try:
        amount = float(value)
    except ValueError:
        return value
    if unit == '万元':
        amount *= 10000
    if amount.is_integer():
        return str(int(amount))
    return f'{amount:.2f}'.rstrip('0').rstrip('.')


def dump_recognized_summary(result):
    return json.dumps(result, ensure_ascii=False, indent=2)
