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
from PIL import Image, ImageEnhance, ImageOps

from src.models.ai_contract_reviewer import review_contract_recognition, review_handwritten_contract_number
from src.services.app_settings import load_app_settings


from src.runtime_paths import bundled_tool, resource_path

PDF_EXTRACT_SCRIPT = resource_path('scripts', 'extract_pdf_text.mjs')
WINDOWS_OCR_SCRIPT = resource_path('scripts', 'ocr_images_windows.ps1')
SUPPORTED_EXTENSIONS = {'.docx', '.pdf'}
SCAN_OCR_DPI = 170
HANDWRITING_OCR_DPI = 300
CONTRACT_NUMBER_LABEL_PATTERN = re.compile(r'(?:合同编号|合同号|协议编号|编号)')

RISK_FIELD_LABELS = {
    'contract_no': '合同编号', 'contract_name': '合同名称',
    'contract_party_a': '甲方/发包人', 'contract_party_b': '乙方/承包人',
    'sign_date': '签约日期', 'contract_amount_origin': '原始合同金额',
}


def hidden_subprocess_options():
    if os.name == 'nt':
        return {'creationflags': subprocess.CREATE_NO_WINDOW}
    return {}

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


def extract_text_from_file(file_path, progress_callback=None, text_is_sufficient=None):
    """Return text for supported local contract files."""
    if not file_path:
        raise ValueError('file_path is required')
    if not os.path.isfile(file_path):
        raise FileNotFoundError(file_path)

    ext = os.path.splitext(file_path)[1].lower()
    if ext == '.docx':
        if progress_callback:
            progress_callback('正在读取 Word 合同')
        return extract_text_from_docx(file_path)
    if ext == '.pdf':
        return extract_text_from_pdf(
            file_path, progress_callback=progress_callback, text_is_sufficient=text_is_sufficient,
        )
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


def extract_text_from_pdf(file_path, progress_callback=None, text_is_sufficient=None):
    if progress_callback:
        progress_callback('正在提取 PDF 文本')
    text = extract_text_from_text_pdf(file_path)
    if text and text_is_sufficient:
        try:
            if text_is_sufficient(text):
                return text
        except (TypeError, ValueError):
            pass
    if should_fallback_to_pdf_ocr(text):
        if progress_callback:
            progress_callback('正在 OCR 提取文本')
        ocr_text = extract_text_from_scanned_pdf(
            file_path, progress_callback=progress_callback, text_is_sufficient=text_is_sufficient,
        )
        if text and ocr_text:
            return merge_pdf_text_sources(text, ocr_text)
        return ocr_text or text
    return text


def classify_pdf_type(text):
    """Classify PDF extraction quality before deciding whether OCR is needed."""
    text = (text or '').strip()
    if not text:
        return '扫描合同'
    return '电子合同' if not should_fallback_to_pdf_ocr(text) else '混合/低质量 PDF'


def build_document_blocks(text, source_type, pdf_type=''):
    """Create a compact, layout-like representation without retaining the original file."""
    blocks = []
    for page_number, page_text in enumerate((text or '').split('\f'), start=1):
        for index, raw_line in enumerate(page_text.splitlines(), start=1):
            line = clean_value(raw_line)
            if not line:
                continue
            region = '正文'
            if page_number == 1 and index <= 24 and looks_like_contract_title_line(line):
                region = '封面标题区'
            elif any(label in line for label in ('合同编号', '甲方', '乙方', '发包人', '承包人', '委托单位')):
                region = '主体信息区'
            elif any(label in line for label in ('合同金额', '合同价款', '合同总价', '金额（小写）')):
                region = '金额条款区'
            elif any(label in line for label in ('签约日期', '签订日期', '履约开始', '履约结束', '开工日期', '竣工日期')):
                region = '日期条款区'
            elif any(label in line for label in ('付款方式', '支付方式', '结算方式')):
                region = '付款条款区'
            blocks.append({'page': page_number, 'line': index, 'region': region, 'text': line})
    return blocks


def build_layout_context(blocks):
    relevant = [block for block in blocks if block['region'] != '正文']
    if not relevant:
        relevant = blocks[:40]
    return '\n'.join(
        f"第{block['page']}页/{block['region']}：{block['text']}" for block in relevant[:80]
    )


def extract_document_content(file_path, progress_callback=None, text_is_sufficient=None):
    """Return unified text and lightweight layout metadata for DOCX/PDF contracts."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == '.pdf':
        if progress_callback:
            progress_callback('正在判断 PDF 类型')
        direct_text = extract_text_from_text_pdf(file_path)
        pdf_type = classify_pdf_type(direct_text)
        text = direct_text
        source_type = 'PDF文本解析'
        if pdf_type != '电子合同':
            if progress_callback:
                progress_callback('正在 OCR 提取文本')
            ocr_text = extract_text_from_scanned_pdf(
                file_path, progress_callback=progress_callback, text_is_sufficient=text_is_sufficient,
            )
            text = merge_pdf_text_sources(direct_text, ocr_text) if direct_text else ocr_text
            source_type = 'PDF文本解析+OCR' if direct_text else '扫描PDF OCR'
        return {
            'text': text or '', 'pdf_type': pdf_type, 'source_type': source_type,
            'blocks': build_document_blocks(text, source_type, pdf_type),
        }

    text = extract_text_from_file(file_path, progress_callback=progress_callback, text_is_sufficient=text_is_sufficient)
    return {
        'text': text or '', 'pdf_type': 'Word 合同', 'source_type': 'Word 文本解析',
        'blocks': build_document_blocks(text, 'Word 文本解析'),
    }


def _field_candidate_values(text, field, patterns):
    values = []
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            value = sanitize_field_value(field, match.group(1))
            if is_meaningful_value(value):
                values.append(value)
    return list(dict.fromkeys(values))


def build_recognition_risks(text, recognized, document, ignored_fields=()):
    """Return human-readable reasons that warrant AI review or manual checking."""
    risks = []
    for field, label in RISK_FIELD_LABELS.items():
        if field in ignored_fields:
            continue
        if not recognized.get(field):
            risks.append(f'{label}未识别')
    if document.get('pdf_type') in ('扫描合同', '混合/低质量 PDF'):
        risks.append(f"{document['pdf_type']}，请核验 OCR 结果")
    normalized = re.sub(r'\s+', '', text or '')
    if normalized and len(normalized) < 120:
        risks.append('可用文本较少，字段依据不足')
    for field in ('contract_party_a', 'contract_party_b'):
        candidates = _field_candidate_values(text, field, FIELD_PATTERNS[field])
        if len(candidates) > 1:
            risks.append(f"{RISK_FIELD_LABELS[field]}存在多个候选")
    amount_candidates = extract_contract_amount_candidates(text)
    if len(amount_candidates) > 1 and abs(amount_candidates[0][0] - amount_candidates[1][0]) < 25:
        risks.append('原始合同金额存在接近候选')
    return list(dict.fromkeys(risks))


def extract_text_from_text_pdf(file_path):
    if not os.path.isfile(PDF_EXTRACT_SCRIPT):
        raise ValueError('PDF 文本提取脚本不存在，无法识别 PDF')

    env = os.environ.copy()
    node_modules = find_node_modules()
    if node_modules:
        env['NODE_PATH'] = node_modules

    try:
        node = bundled_tool('node.exe') or bundled_tool('node') or shutil.which('node') or 'node'
        completed = subprocess.run(
            [node, PDF_EXTRACT_SCRIPT, file_path],
            check=False,
            capture_output=True,
            text=True,
            encoding='utf-8',
            env=env,
            timeout=60,
            **hidden_subprocess_options(),
        )
    except FileNotFoundError as exc:
        raise ValueError('当前环境未找到 Node.js，无法提取 PDF 文本') from exc
    except subprocess.TimeoutExpired as exc:
        raise ValueError('PDF 文本提取超时') from exc

    if completed.returncode != 0:
        message = completed.stderr.strip() or completed.stdout.strip() or 'PDF 文本提取失败'
        raise ValueError(message)
    return completed.stdout.strip()


def get_pdf_page_count(file_path):
    pdfinfo = find_executable('pdfinfo')
    if not pdfinfo:
        return 0
    try:
        completed = subprocess.run(
            [pdfinfo, file_path], check=False, capture_output=True, text=True,
            encoding='utf-8', errors='replace', timeout=30, **hidden_subprocess_options(),
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return 0
    match = re.search(r'^Pages:\s*(\d+)', completed.stdout, re.MULTILINE)
    return int(match.group(1)) if match else 0


def render_pdf_pages(pdftoppm, file_path, image_prefix, first_page=None, last_page=None, dpi=SCAN_OCR_DPI):
    command = [pdftoppm, '-png', '-r', str(dpi)]
    if first_page is not None:
        command.extend(['-f', str(first_page), '-l', str(last_page or first_page)])
    command.extend([file_path, image_prefix])
    return subprocess.run(
        command, check=False, capture_output=True, text=True, encoding='utf-8',
        errors='replace', timeout=120, **hidden_subprocess_options(),
    )


def recognize_image_paths_with_windows_ocr(powershell, image_paths):
    ocr = subprocess.run(
        [
            powershell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', WINDOWS_OCR_SCRIPT,
            '-Language', 'zh-Hans-CN', '-ImagePathList', '|'.join(image_paths),
        ],
        check=False, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180,
        **hidden_subprocess_options(),
    )
    if ocr.returncode != 0:
        message = ocr.stderr.strip() or ocr.stdout.strip() or 'Windows OCR 识别失败'
        raise ValueError(message)
    return normalize_ocr_text(ocr.stdout.strip())


def recognize_image_paths_with_windows_ocr_layout(powershell, image_paths):
    """Return Windows OCR line rectangles for local first-page field targeting."""
    ocr = subprocess.run(
        [
            powershell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', WINDOWS_OCR_SCRIPT,
            '-Language', 'zh-Hans-CN', '-IncludeLayout', '-ImagePathList', '|'.join(image_paths),
        ],
        check=False, capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=180,
        **hidden_subprocess_options(),
    )
    if ocr.returncode != 0:
        message = ocr.stderr.strip() or ocr.stdout.strip() or 'Windows OCR 版面识别失败'
        raise ValueError(message)
    try:
        result = json.loads(ocr.stdout.strip() or '{}')
    except json.JSONDecodeError as exc:
        raise ValueError('Windows OCR 未返回可用版面信息') from exc
    return result.get('pages') if isinstance(result, dict) else []


def is_trustworthy_contract_number(value):
    value = clean_value(value)
    if not value or len(value) < 3 or len(value) > 80:
        return False
    if not re.fullmatch(r'[\u4e00-\u9fffA-Za-z0-9_\-./()（）]+', value):
        return False
    return bool(re.search(r'[A-Za-z0-9]', value))


def find_contract_number_rect(lines, image_size):
    """Locate the writable area immediately to the right of a contract-number label."""
    width, height = image_size
    for line in lines or []:
        text = clean_value(str(line.get('text') or ''))
        if not CONTRACT_NUMBER_LABEL_PATTERN.search(text):
            continue
        x = float(line.get('x') or 0)
        y = float(line.get('y') or 0)
        line_width = float(line.get('width') or 0)
        line_height = max(float(line.get('height') or 0), 18)
        # Ignore labels detected in long body paragraphs and favour first-page header fields.
        if y > height * 0.72 or len(text) > 40:
            continue
        left = max(0, int(x + min(line_width, width * 0.45)))
        top = max(0, int(y - line_height * 0.55))
        right = min(width, int(left + max(width * 0.38, line_height * 12)))
        bottom = min(height, int(y + line_height * 2.2))
        if right - left >= 60 and bottom - top >= 25:
            return (left, top, right, bottom)
    return None


def crop_has_written_content(image):
    """Treat a near-white empty template field as blank before any vision request."""
    interior_x = max(2, image.width // 18)
    interior_y = max(2, image.height // 5)
    if image.width <= interior_x * 2 or image.height <= interior_y * 2:
        return False
    sample = image.crop((interior_x, interior_y, image.width - interior_x, image.height - interior_y)).convert('L')
    pixel_count = sample.width * sample.height
    if not pixel_count:
        return False
    dark_pixels = sum(sample.histogram()[:185])
    return dark_pixels / pixel_count >= 0.002


def enhance_contract_number_crop(image, output_path):
    gray = ImageOps.grayscale(image)
    contrast = ImageEnhance.Contrast(gray).enhance(2.2)
    enlarged = contrast.resize((contrast.width * 3, contrast.height * 3), Image.Resampling.LANCZOS)
    ImageOps.autocontrast(enlarged).save(output_path, format='PNG')


def inspect_handwritten_contract_number(file_path, local_candidate, progress_callback=None):
    """Find a non-empty first-page number box and ask vision only when local OCR is uncertain."""
    if os.path.splitext(file_path)[1].lower() != '.pdf' or is_trustworthy_contract_number(local_candidate):
        return {'value': '', 'risk': ''}
    if progress_callback:
        progress_callback('正在检查首页合同编号区域')
    if os.name != 'nt':
        return {'value': '', 'risk': ''}
    pdftoppm = find_executable('pdftoppm')
    powershell = find_executable('powershell') or find_executable('pwsh')
    if not pdftoppm or not powershell or not os.path.isfile(WINDOWS_OCR_SCRIPT):
        return {'value': '', 'risk': ''}
    try:
        with tempfile.TemporaryDirectory(prefix='contract_number_crop_') as temp_dir:
            prefix = os.path.join(temp_dir, 'first_page')
            render = render_pdf_pages(pdftoppm, file_path, prefix, 1, 1, dpi=HANDWRITING_OCR_DPI)
            if render.returncode != 0:
                return {'value': '', 'risk': ''}
            images = sorted(
                os.path.join(temp_dir, name) for name in os.listdir(temp_dir)
                if name.lower().endswith('.png')
            )
            if not images:
                return {'value': '', 'risk': ''}
            pages = recognize_image_paths_with_windows_ocr_layout(powershell, images[:1])
            lines = pages[0].get('lines', []) if pages else []
            with Image.open(images[0]) as first_page:
                rect = find_contract_number_rect(lines, first_page.size)
                if not rect:
                    return {'value': '', 'risk': ''}
                crop = first_page.crop(rect)
                if not crop_has_written_content(crop):
                    return {'value': '', 'risk': ''}
                crop_path = os.path.join(temp_dir, 'contract_number.png')
                enhance_contract_number_crop(crop, crop_path)
                value, error = review_handwritten_contract_number(
                    crop_path, local_candidate=local_candidate, progress_callback=progress_callback,
                )
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        return {'value': '', 'risk': f'合同编号疑似手写，需人工核验（本地处理失败：{exc}）'}
    if is_trustworthy_contract_number(value):
        return {'value': clean_value(value), 'risk': ''}
    detail = error or '未识别出有效编号'
    return {'value': '', 'risk': f'合同编号疑似手写，需人工核验（{detail}）'}


def extract_text_from_scanned_pdf(file_path, progress_callback=None, text_is_sufficient=None):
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
        page_count = get_pdf_page_count(file_path)
        if not text_is_sufficient or not page_count:
            image_prefix = os.path.join(temp_dir, 'page')
            render = render_pdf_pages(pdftoppm, file_path, image_prefix)
            if render.returncode != 0:
                message = render.stderr.strip() or render.stdout.strip() or '扫描 PDF 图片渲染失败'
                raise ValueError(message)
            image_paths = sorted(
                os.path.join(temp_dir, name) for name in os.listdir(temp_dir) if name.lower().endswith('.png')
            )
            if not image_paths:
                raise ValueError('扫描 PDF 未渲染出可 OCR 的图片页面')
            text = recognize_image_paths_with_windows_ocr(powershell, image_paths)
        else:
            page_texts = []
            for page_number in range(1, page_count + 1):
                if progress_callback:
                    progress_callback(f'正在 OCR 识别第 {page_number}/{page_count} 页')
                image_prefix = os.path.join(temp_dir, f'page_{page_number}')
                render = render_pdf_pages(pdftoppm, file_path, image_prefix, page_number)
                if render.returncode != 0:
                    message = render.stderr.strip() or render.stdout.strip() or '扫描 PDF 图片渲染失败'
                    raise ValueError(message)
                image_paths = sorted(
                    os.path.join(temp_dir, name) for name in os.listdir(temp_dir)
                    if name.startswith(f'page_{page_number}-') and name.lower().endswith('.png')
                )
                if not image_paths:
                    raise ValueError(f'扫描 PDF 第 {page_number} 页未渲染出图片')
                page_text = recognize_image_paths_with_windows_ocr(powershell, image_paths)
                if page_text:
                    page_texts.append(page_text)
                text = '\f\n'.join(page_texts)
                try:
                    sufficient = bool(text_is_sufficient(text))
                except (TypeError, ValueError):
                    sufficient = False
                if sufficient:
                    break
            text = '\f\n'.join(page_texts)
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
    packaged = bundled_tool(f'{name}.exe') or bundled_tool(f'{name}.cmd') or bundled_tool(name)
    candidates = [
        packaged,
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
        resource_path('tools', 'node_modules'),
        resource_path('node_modules'),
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
        if field in ('contract_party_a', 'contract_party_b'):
            value = extract_best_party_match(text, field, patterns)
            if value:
                recognized[field] = value
            continue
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


def extract_best_party_match(text, field, patterns):
    """Choose the most reliable party name when OCR provides multiple candidates."""
    candidates = []
    for pattern in patterns:
        for match in re.finditer(pattern, text, flags=re.IGNORECASE):
            value = sanitize_field_value(field, match.group(1))
            if is_meaningful_value(value):
                candidates.append((value, match.start()))
    if not candidates:
        return ''

    occurrences = {}
    for value, _position in candidates:
        occurrences[value] = occurrences.get(value, 0) + 1

    return max(
        candidates,
        key=lambda item: score_party_candidate(item[0], item[1], occurrences[item[0]]),
    )[0]


def score_party_candidate(value, position, occurrence_count):
    """Favor complete organization names and demote common OCR character errors."""
    value = clean_value(value)
    score = min(occurrence_count, 3) * 12 - position / 1000000

    if re.search(r'(?:\u6709\u9650\u516c\u53f8|\u6709\u9650\u8d23\u4efb\u516c\u53f8|\u96c6\u56e2\u6709\u9650\u516c\u53f8)$', value):
        score += 80
    elif value.endswith('\u516c\u53f8'):
        score += 35
    elif value.endswith('\u5355\u4f4d'):
        score += 10
    else:
        score -= 20

    if 4 <= len(value) <= 50:
        score += 8
    else:
        score -= 30

    ocr_noise = ('\u300d', '\u961d', '\u8ba0', '\ufffd', '\u3017', '\u3011')
    score -= sum(value.count(character) * 45 for character in ocr_noise)
    return score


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


def infer_contract_name_from_filename(file_path):
    """Return a usable contract title from a user-selected contract filename."""
    base_name = os.path.splitext(os.path.basename(file_path or ''))[0]
    # Common import filenames use prefixes such as "合同04-" or "合同 4_".
    base_name = re.sub(r'^(?:\u5408\u540c\s*)?\d{1,3}\s*[-_.\u3001 ]*', '', base_name)
    return sanitize_field_value('contract_name', base_name)


def is_low_quality_contract_name(value):
    """Identify title candidates that are likely OCR footer text or garbled text."""
    value = clean_value(value)
    if not value or len(value) > 100:
        return True

    footer_markers = (
        '\u6b64\u9875\u4ec5\u9650\u4e8e', '\u6ce8\uff1a', '\u6cd5\u5b9a\u4ee3\u8868\u4eba',
        '\u59d4\u6258\u4ee3\u7406\u4eba', '\u5ec9\u653f\u5efa\u8bbe', '\u4ee5\u4e0b\u65e0\u6b63\u6587',
    )
    if any(marker in value for marker in footer_markers):
        return True

    # OCR occasionally converts "设计" into the uncommon sequence "讠殳讠十".
    return '\u8ba0\u6bb3\u8ba0\u5341' in value


def has_contract_title_suffix(value):
    value = clean_value(value)
    return bool(re.search(r'(?:\u5408\u540c|\u534f\u8bae)$', value))


def should_prefer_filename_contract_name(current_name, filename_name):
    """Use the filename only when it is clearly a better contract-title source."""
    if not filename_name or not has_contract_title_suffix(filename_name):
        return False
    if is_low_quality_contract_name(current_name):
        return True
    return bool(current_name and not has_contract_title_suffix(current_name))


def refine_ocr_title_with_filename(current_name, filename_name):
    """Repair a degraded cover title using a descriptive, user-provided filename."""
    current_name = clean_value(current_name)
    filename_name = clean_value(filename_name)
    if not current_name or not filename_name or '\u9879\u76ee' not in filename_name:
        return current_name

    # "顶目" is a frequent OCR substitution for "项目" in scanned covers.
    if '\u9876\u76ee' not in current_name and not re.match(r'^\d+\s+', current_name):
        return current_name

    contract_type = re.search(
        r'(\u8bbe\u8ba1\u54a8\u8be2\u5408\u540c|\u65bd\u5de5\u5408\u540c|\u603b\u627f\u5305\u5408\u540c|\u5408\u540c|\u8865\u5145\u534f\u8bae|\u534f\u8bae)$',
        current_name,
    )
    if contract_type and not filename_name.endswith(contract_type.group(1)):
        return filename_name + contract_type.group(1)
    return filename_name


def extract_contract_amount(text):
    candidates = extract_contract_amount_candidates(text)
    if not candidates:
        return ''
    best_score, best_amount = candidates[0]
    return best_amount if best_score > -50 else ''


def extract_contract_amount_candidates(text):
    """Return ranked amount candidates so uncertain totals can be flagged for review."""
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
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates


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

    inline_title = infer_inline_contract_title('\n'.join(lines[:4]))
    if inline_title:
        return inline_title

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


def infer_inline_contract_title(text):
    """Find a cover title that is immediately followed by a party label."""
    title_characters = r'[\u4e00-\u9fffA-Za-z0-9\u00b7()\uff08\uff09\-\s]'
    party_label = (
        r'(?=(?:\u59d4\u6258\u5355\u4f4d|\u8bbe\u8ba1\u5355\u4f4d|\u5efa\u8bbe\u5355\u4f4d|'
        r'\u7532\u65b9|\u4e59\u65b9|\u53d1\u5305\u4eba|\u627f\u5305\u4eba)\s*[:\uff1a])'
    )
    pattern = re.compile(rf'({title_characters}{{6,90}}?(?:\u5408\u540c|\u534f\u8bae)){party_label}')
    rejected_markers = ('\u4efb\u52a1\u4e66', '\u76ee\u5f55', '\u5ec9\u653f\u5efa\u8bbe', '\u6ce8\uff1a')
    candidates = []
    for match in pattern.finditer(text):
        candidate = re.sub(r'^\d+\s+', '', clean_value(match.group(1)))
        if candidate and not any(marker in candidate for marker in rejected_markers):
            candidates.append(candidate)
    return min(candidates, key=len) if candidates else ''


def looks_like_contract_title_line(line):
    if len(line) > 80:
        return False
    title_keywords = ('合同', '协议', '施工', '总承包', '标段', '项目')
    return any(keyword in line for keyword in title_keywords)


def has_required_recognition_fields(text, required_fields):
    recognized = recognize_contract_text(text)
    return all(recognized.get(field) for field in required_fields)


def recognize_contract_file(
    file_path, progress_callback=None, include_source_text=False, review_fields=None, required_fields=None,
    recognize_contract_number=True,
):
    if not load_app_settings()['contract_recognition_enabled']:
        raise ValueError('合同自动识别已在系统设置中关闭')
    if progress_callback:
        progress_callback('正在读取文件')
    required_fields = tuple(required_fields or (
        'contract_no', 'contract_name', 'contract_party_a', 'contract_party_b',
        'sign_date', 'contract_amount_origin',
    ))
    if not recognize_contract_number:
        required_fields = tuple(field for field in required_fields if field != 'contract_no')
        if review_fields is None:
            review_fields = tuple(field for field in RISK_FIELD_LABELS if field != 'contract_no')
        else:
            review_fields = tuple(field for field in review_fields if field != 'contract_no')
    document = extract_document_content(
        file_path,
        progress_callback=progress_callback,
        text_is_sufficient=lambda candidate: has_required_recognition_fields(candidate, required_fields),
    )
    text = document['text']
    if progress_callback:
        progress_callback('正在进行版面分析')
    layout_context = build_layout_context(document['blocks'])
    if progress_callback:
        progress_callback('正在解析识别字段')
    recognized = recognize_contract_text(text)
    if not recognize_contract_number:
        recognized.pop('contract_no', None)
    filename_contract_name = infer_contract_name_from_filename(file_path)
    if should_prefer_filename_contract_name(
        recognized.get('contract_name', ''), filename_contract_name
    ):
        recognized['contract_name'] = filename_contract_name
    else:
        refined_title = refine_ocr_title_with_filename(
            recognized.get('contract_name', ''), filename_contract_name
        )
        if refined_title:
            recognized['contract_name'] = refined_title
    handwritten_number = (
        inspect_handwritten_contract_number(
            file_path, recognized.get('contract_no', ''), progress_callback=progress_callback,
        ) if recognize_contract_number else {'value': '', 'risk': ''}
    )
    recognized['_confidence'] = estimate_confidence(recognized)
    risks = build_recognition_risks(
        text, recognized, document,
        ignored_fields=() if recognize_contract_number else ('contract_no',),
    )
    recognized = review_contract_recognition(
        text, recognized, file_path, progress_callback=progress_callback,
        review_fields=review_fields, required_fields=required_fields,
        force_review=bool(risks), layout_context=layout_context,
    )
    if not recognize_contract_number:
        recognized.pop('contract_no', None)
    if handwritten_number['value']:
        recognized['contract_no'] = handwritten_number['value']
        risks = [risk for risk in risks if risk != '合同编号未识别']
        recognized['_handwritten_contract_no'] = True
    elif handwritten_number['risk']:
        risks.append(handwritten_number['risk'])
    if str(recognized.get('_ai_review_status') or '').startswith('AI复核失败'):
        risks.append('AI 复核失败，已保留本地识别结果')
    recognized['_pdf_type'] = document['pdf_type']
    recognized['_source_type'] = document['source_type']
    recognized['_recognition_risks'] = list(dict.fromkeys(risks))
    recognized['_layout_context'] = layout_context
    recognized['_source_text_length'] = len(text)
    if include_source_text:
        recognized['_source_text'] = text
    recognized['_confidence'] = estimate_confidence(recognized)
    if progress_callback:
        progress_callback('正在生成识别结果')
    return recognized


def batch_recognize_contract_files(file_paths, progress_callback=None, recognize_contract_number=True):
    results = []
    total = len(file_paths)
    for index, file_path in enumerate(file_paths, start=1):
        if progress_callback:
            progress_callback(index, total, file_path, '正在读取文件')
        try:
            recognized = recognize_contract_file(
                file_path,
                progress_callback=(
                    lambda stage, current=index, path=file_path:
                    progress_callback(current, total, path, stage)
                ) if progress_callback else None,
                recognize_contract_number=recognize_contract_number,
            )
            results.append({
                'file_path': file_path,
                'recognized': recognized,
                'error': '',
            })
        except Exception as exc:
            if progress_callback:
                progress_callback(index, total, file_path, '识别失败，正在处理下一份文件')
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
    stop_indexes = [
        index
        for token in stop_tokens.get(field, ())
        for index in [value.find(token)]
        if index > 0
    ]
    if stop_indexes:
        value = value[:min(stop_indexes)]
    if field in ('contract_party_a', 'contract_party_b'):
        value = truncate_organization_name(value)
    return clean_value(value)


def truncate_organization_name(value):
    """Stop an OCR party candidate at the first complete organization suffix."""
    match = re.search(
        r'(?:\u6709\u9650\u8d23\u4efb\u516c\u53f8|\u80a1\u4efd\u6709\u9650\u516c\u53f8|'
        r'\u96c6\u56e2\u6709\u9650\u516c\u53f8|\u6709\u9650\u516c\u53f8|\u96c6\u56e2\u516c\u53f8|'
        r'\u8bbe\u8ba1\u9662|\u7814\u7a76\u9662|\u4e8b\u52a1\u6240|\u516c\u53f8)',
        value,
    )
    return value[:match.end()] if match else value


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
