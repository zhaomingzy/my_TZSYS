import os
import tempfile
import unittest
from unittest.mock import patch

from docx import Document
from PIL import Image, ImageDraw

from src.models.contract_recognizer import (
    compact_ocr_spaced_line,
    batch_recognize_contract_files,
    build_document_blocks,
    build_recognition_risks,
    classify_pdf_type,
    extract_text_from_file,
    extract_text_from_scanned_pdf,
    find_node_modules,
    infer_contract_name_from_filename,
    infer_inline_contract_title,
    normalize_amount,
    normalize_date,
    refine_ocr_title_with_filename,
    extract_text_from_pdf,
    crop_has_written_content,
    find_contract_number_rect,
    recognize_contract_file,
    recognize_contract_text,
    recognized_to_contract_row,
    should_prefer_filename_contract_name,
)
from src.views.contract_master_view import RECOGNIZED_FIELD_TO_LABEL


CONTRACT_TEXT = '''
合同编号：HT-2026-001
合同名称：济南项目住宅一期施工合同
甲方：济南置业有限公司
乙方：山东建设有限公司
签约日期：2026年7月8日
履约开始：2026-07-10
履约结束：2026/12/31
合同金额：人民币 1,234,567.80 元
付款方式：银行转账
'''


class ContractRecognizerTest(unittest.TestCase):
    def test_recognize_contract_text_extracts_core_fields(self):
        result = recognize_contract_text(CONTRACT_TEXT)

        self.assertEqual(result['contract_no'], 'HT-2026-001')
        self.assertEqual(result['contract_name'], '济南项目住宅一期施工合同')
        self.assertEqual(result['contract_party_a'], '济南置业有限公司')
        self.assertEqual(result['contract_party_b'], '山东建设有限公司')
        self.assertEqual(result['sign_date'], '2026-07-08')
        self.assertEqual(result['start_date'], '2026-07-10')
        self.assertEqual(result['end_date'], '2026-12-31')
        self.assertEqual(result['contract_amount_origin'], '1234567.8')
        self.assertEqual(result['payment_method_desc'], '银行转账')

    def test_recognize_docx_contract_file(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, 'contract.docx')
            document = Document()
            for line in CONTRACT_TEXT.strip().splitlines():
                document.add_paragraph(line)
            document.save(path)

            text = extract_text_from_file(path)
            result = recognize_contract_file(path)

        self.assertIn('合同编号：HT-2026-001', text)
        self.assertEqual(result['contract_no'], 'HT-2026-001')
        self.assertEqual(result['_confidence'], 1.0)

    def test_recognize_file_reports_progress_stages(self):
        stages = []
        with patch('src.models.contract_recognizer.extract_text_from_file', return_value=CONTRACT_TEXT), \
                patch(
                    'src.models.contract_recognizer.review_contract_recognition',
                    side_effect=lambda text, result, file_path, progress_callback=None, **_kwargs: result,
                ):
            recognize_contract_file('contract.docx', progress_callback=stages.append)

        self.assertIn('正在读取文件', stages)
        self.assertIn('正在进行版面分析', stages)
        self.assertIn('正在解析识别字段', stages)
        self.assertIn('正在生成识别结果', stages)

    def test_pdf_type_classification_distinguishes_electronic_scan_and_low_quality(self):
        self.assertEqual(classify_pdf_type('合同编号：A-001\n甲方：测试有限公司\n' * 20), '电子合同')
        self.assertEqual(classify_pdf_type(''), '扫描合同')
        self.assertEqual(classify_pdf_type('第1页 盖章'), '混合/低质量 PDF')

    def test_recognition_risks_describe_missing_conflicting_and_scanned_fields(self):
        document = {'pdf_type': '扫描合同'}
        risks = build_recognition_risks(
            '甲方：甲公司\n甲方：乙公司\n合同金额：100元',
            {'contract_name': '测试合同', 'contract_amount_origin': '100'},
            document,
        )
        self.assertIn('合同编号未识别', risks)
        self.assertIn('扫描合同，请核验 OCR 结果', risks)
        self.assertIn('甲方/发包人存在多个候选', risks)

    def test_system_number_mode_omits_contract_number_and_its_warning(self):
        document = {'pdf_type': '电子合同'}
        risks = build_recognition_risks(
            '合同名称：测试合同', {'contract_name': '测试合同'}, document,
            ignored_fields=('contract_no',),
        )
        self.assertNotIn('合同编号未识别', risks)

    def test_document_blocks_preserve_pdf_page_boundaries(self):
        blocks = build_document_blocks('封面施工合同\f\n合同金额：100元', 'PDF文本解析', '电子合同')
        self.assertEqual(blocks[0]['page'], 1)
        self.assertEqual(blocks[1]['page'], 2)
        self.assertEqual(blocks[1]['region'], '金额条款区')

    def test_recognition_forces_ai_review_only_when_risks_exist(self):
        with patch('src.models.contract_recognizer.extract_document_content', return_value={
            'text': CONTRACT_TEXT, 'pdf_type': 'Word 合同', 'source_type': 'Word 文本解析', 'blocks': [],
        }), patch('src.models.contract_recognizer.review_contract_recognition', side_effect=lambda _t, result, *_a, **kwargs: result) as review:
            recognize_contract_file('contract.docx')
        self.assertFalse(review.call_args.kwargs['force_review'])

        with patch('src.models.contract_recognizer.extract_document_content', return_value={
            'text': '合同名称：测试合同', 'pdf_type': '扫描合同', 'source_type': '扫描PDF OCR', 'blocks': [],
        }), patch('src.models.contract_recognizer.review_contract_recognition', side_effect=lambda _t, result, *_a, **kwargs: result) as review:
            recognize_contract_file('contract.pdf')
        self.assertTrue(review.call_args.kwargs['force_review'])

    def test_handwritten_contract_number_replaces_uncertain_local_candidate_only_when_valid(self):
        document = {
            'text': CONTRACT_TEXT.replace('HT-2026-001', ''), 'pdf_type': '扫描合同',
            'source_type': '扫描PDF OCR', 'blocks': [],
        }
        with patch('src.models.contract_recognizer.extract_document_content', return_value=document), \
                patch('src.models.contract_recognizer.review_contract_recognition', side_effect=lambda _t, result, *_a, **_k: result), \
                patch('src.models.contract_recognizer.inspect_handwritten_contract_number', return_value={
                    'value': '手写-2026-01', 'risk': '',
                }):
            result = recognize_contract_file('contract.pdf')

        self.assertEqual(result['contract_no'], '手写-2026-01')
        self.assertNotIn('合同编号未识别', result['_recognition_risks'])

    def test_unresolved_handwritten_number_keeps_local_result_and_records_risk(self):
        document = {
            'text': CONTRACT_TEXT.replace('HT-2026-001', ''), 'pdf_type': '扫描合同',
            'source_type': '扫描PDF OCR', 'blocks': [],
        }
        with patch('src.models.contract_recognizer.extract_document_content', return_value=document), \
                patch('src.models.contract_recognizer.review_contract_recognition', side_effect=lambda _t, result, *_a, **_k: result), \
                patch('src.models.contract_recognizer.inspect_handwritten_contract_number', return_value={
                    'value': '', 'risk': '合同编号疑似手写，需人工核验（AI复核未启用）',
                }):
            result = recognize_contract_file('contract.pdf')

        self.assertNotIn('contract_no', result)
        self.assertIn('合同编号疑似手写，需人工核验（AI复核未启用）', result['_recognition_risks'])

    def test_contract_number_crop_detects_blank_and_written_content(self):
        blank = Image.new('L', (300, 90), 255)
        written = blank.copy()
        ImageDraw.Draw(written).line((80, 45, 220, 45), fill=30, width=5)

        self.assertFalse(crop_has_written_content(blank))
        self.assertTrue(crop_has_written_content(written))

    def test_contract_number_rect_uses_area_to_right_of_label(self):
        rect = find_contract_number_rect([
            {'text': '合同编号：', 'x': 100, 'y': 120, 'width': 120, 'height': 24},
        ], (1200, 1600))

        self.assertIsNotNone(rect)
        self.assertGreater(rect[0], 100)
        self.assertGreater(rect[2], rect[0])

    def test_recognition_can_be_disabled_in_app_settings(self):
        with patch(
            'src.models.contract_recognizer.load_app_settings',
            return_value={'contract_recognition_enabled': False},
        ):
            with self.assertRaisesRegex(ValueError, '系统设置中关闭'):
                recognize_contract_file('contract.docx')

    def test_recognize_cover_style_construction_contract(self):
        text = '''
        华侨城·纯水岸项目施工（I标段）
        总承包合同
        发包人：济南华侨城实业有限公司
        承包人：泰兴一建建设集团有限公司
        工程名称: 华侨城
        合同编号:
        签订时间:
        金额（小写）： 元
        '''

        result = recognize_contract_text(text)

        self.assertEqual(result['contract_name'], '华侨城·纯水岸项目施工（I标段）总承包合同')
        self.assertEqual(result['contract_party_a'], '济南华侨城实业有限公司')
        self.assertEqual(result['contract_party_b'], '泰兴一建建设集团有限公司')
        self.assertNotIn('contract_no', result)
        self.assertNotIn('contract_amount_origin', result)

    def test_recognize_multiline_contract_amount(self):
        text = (
            '合同价款\n'
            '金额（大写）：陆亿壹仟玖佰伍拾叁万捌仟零贰拾柒元陆角贰分\n'
            '金额（小写）： 619538027.62 元\n'
        )

        result = recognize_contract_text(text)

        self.assertEqual(result['contract_amount_origin'], '619538027.62')

    def test_amount_prefers_contract_price_over_tax_and_provisional_estimate(self):
        text = '''
        暂估价：30000000 元
        税金：15000000 元
        合同价款
        金额（小写）： 619538027.62 元
        违约金：1000000000 元
        '''

        result = recognize_contract_text(text)

        self.assertEqual(result['contract_amount_origin'], '619538027.62')

    def test_contract_name_prefers_cover_title_over_project_name(self):
        text = '''
        某产业园项目施工总承包合同
        工程名称：某产业园一期
        合同编号：A-001
        '''

        result = recognize_contract_text(text)

        self.assertEqual(result['contract_name'], '某产业园项目施工总承包合同')

    def test_filename_title_can_replace_garbled_ocr_footer_title(self):
        filename_title = infer_contract_name_from_filename(
            'C:/contracts/合同04-斋堂镇综合开发项目概念方案设计及展示中心建筑方案设计1号地A地块补充协议.PDF'
        )
        ocr_footer_title = '法定代表人：注：此页仅限于《斋堂项目咨询补充协议》'

        self.assertEqual(
            filename_title,
            '斋堂镇综合开发项目概念方案设计及展示中心建筑方案设计1号地A地块补充协议',
        )
        self.assertTrue(should_prefer_filename_contract_name(ocr_footer_title, filename_title))

    def test_filename_title_does_not_replace_a_complete_cover_title(self):
        self.assertFalse(
            should_prefer_filename_contract_name(
                '华侨城纯水岸项目施工总承包合同',
                '纯水岸项目资料.PDF',
            )
        )

    def test_inline_title_stops_before_party_label(self):
        text = (
            '斋堂项目1号地A地块概念方案设计及展示中心建筑方案设计设计咨询合同'
            '委托单位：北京尚都新城置业有限公司'
        )

        self.assertEqual(
            infer_inline_contract_title(text),
            '斋堂项目1号地A地块概念方案设计及展示中心建筑方案设计设计咨询合同',
        )

    def test_filename_repairs_common_ocr_project_character_in_title(self):
        result = refine_ocr_title_with_filename(
            '斋堂顶目1号地A地块概念方案设计设计咨询合同',
            '斋堂镇综合开发项目概念方案设计及展示中心建筑方案设计1号地A地块',
        )

        self.assertEqual(
            result,
            '斋堂镇综合开发项目概念方案设计及展示中心建筑方案设计1号地A地块设计咨询合同',
        )

    def test_normalize_amount_converts_wan_yuan(self):
        self.assertEqual(normalize_amount('1,234.56', '万元'), '12345600')

    def test_extract_text_from_text_pdf(self):
        if not find_node_modules():
            self.skipTest('pdfjs-dist is not available')

        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, 'contract.pdf')
            self._write_minimal_text_pdf(path, 'Contract No: PDF-001')

            text = extract_text_from_file(path)

        self.assertIn('Contract No: PDF-001', text)

    def test_pdf_extraction_falls_back_to_ocr_when_text_is_empty(self):
        with patch('src.models.contract_recognizer.extract_text_from_text_pdf', return_value=''), \
                patch('src.models.contract_recognizer.extract_text_from_scanned_pdf', return_value='OCR text') as ocr:
            text = extract_text_from_pdf('scan.pdf')

        self.assertEqual(text, 'OCR text')
        ocr.assert_called_once_with('scan.pdf', progress_callback=None, text_is_sufficient=None)

    def test_pdf_text_short_fragments_still_fall_back_to_ocr(self):
        with patch('src.models.contract_recognizer.extract_text_from_text_pdf', return_value='第1页 盖章'), \
                patch('src.models.contract_recognizer.extract_text_from_scanned_pdf', return_value='OCR text') as ocr:
            text = extract_text_from_pdf('scan.pdf')

        self.assertIn('OCR text', text)
        ocr.assert_called_once_with('scan.pdf', progress_callback=None, text_is_sufficient=None)

    def test_scanned_pdf_stops_after_first_sufficient_page(self):
        completed = type('Completed', (), {'returncode': 0, 'stdout': '', 'stderr': ''})()

        def render_page(_tool, _path, prefix, page_number=None, _last_page=None):
            with open(f'{prefix}-1.png', 'wb') as image:
                image.write(b'image')
            return completed

        with patch('src.models.contract_recognizer.find_executable', side_effect=lambda name: name), \
                patch('src.models.contract_recognizer.get_pdf_page_count', return_value=3), \
                patch('src.models.contract_recognizer.render_pdf_pages', side_effect=render_page), \
                patch(
                    'src.models.contract_recognizer.recognize_image_paths_with_windows_ocr',
                    return_value='字段已齐全',
                ) as ocr:
            text = extract_text_from_scanned_pdf(
                'scan.pdf', text_is_sufficient=lambda value: value == '字段已齐全',
            )

        self.assertEqual(text, '字段已齐全')
        self.assertEqual(ocr.call_count, 1)

    def test_scanned_pdf_uses_full_page_fallback_when_page_count_is_unknown(self):
        completed = type('Completed', (), {'returncode': 0, 'stdout': '', 'stderr': ''})()

        def render_all(_tool, _path, prefix, _first_page=None, _last_page=None):
            with open(f'{prefix}-1.png', 'wb') as image:
                image.write(b'image')
            return completed

        with patch('src.models.contract_recognizer.find_executable', side_effect=lambda name: name), \
                patch('src.models.contract_recognizer.get_pdf_page_count', return_value=0), \
                patch('src.models.contract_recognizer.render_pdf_pages', side_effect=render_all), \
                patch(
                    'src.models.contract_recognizer.recognize_image_paths_with_windows_ocr',
                    return_value='完整 OCR 文本',
                ) as ocr:
            text = extract_text_from_scanned_pdf('scan.pdf', text_is_sufficient=lambda _value: False)

        self.assertEqual(text, '完整 OCR 文本')
        ocr.assert_called_once()

    def test_compact_ocr_spaced_line_joins_character_split_chinese(self):
        line = '甲 乙 测 量 合 同 方 ： 北 京 尚 都 新 城 置 业 有 限 公 司'
        self.assertEqual(compact_ocr_spaced_line(line), '甲乙测量合同方：北京尚都新城置业有限公司')

    def test_recognize_contract_text_supports_measurement_parties(self):
        text = '''
        委托单位：北京尚都新城置业有限公司
        测绘单位：北京慧智蓝图测绘有限公司
        工程造价：30000元
        '''

        result = recognize_contract_text(text)

        self.assertEqual(result['contract_party_a'], '北京尚都新城置业有限公司')
        self.assertEqual(result['contract_party_b'], '北京慧智蓝图测绘有限公司')
        self.assertEqual(result['contract_amount_origin'], '30000')

    def test_party_selection_prefers_clean_repeated_company_name_over_ocr_noise(self):
        text = '''
        建设单位：」匕京尚都新城置业有阝腱司（以下简称“甲方”）
        廉政建设补充协议甲方：北京尚都新城置业有限公司乙方：楷亚锐衡设计规划咨询（上海）有限公司
        '''

        result = recognize_contract_text(text)

        self.assertEqual(result['contract_party_a'], '北京尚都新城置业有限公司')
        self.assertEqual(result['contract_party_b'], '楷亚锐衡设计规划咨询（上海）有限公司')

    def test_batch_recognize_contract_files_keeps_per_file_errors(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            good_path = os.path.join(temp_dir, 'good.docx')
            bad_path = os.path.join(temp_dir, 'old.doc')
            document = Document()
            document.add_paragraph('合同编号：GOOD-001')
            document.add_paragraph('合同名称：可识别合同')
            document.save(good_path)
            with open(bad_path, 'wb') as file:
                file.write(b'not a real doc')

            results = batch_recognize_contract_files([good_path, bad_path])

        self.assertEqual(results[0]['recognized']['contract_no'], 'GOOD-001')
        self.assertEqual(results[0]['error'], '')
        self.assertIn('暂不支持旧版 .doc', results[1]['error'])

    def test_batch_recognize_contract_files_reports_file_progress(self):
        stages = []
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, 'good.docx')
            document = Document()
            document.add_paragraph('合同编号：GOOD-001')
            document.save(path)

            batch_recognize_contract_files(
                [path],
                progress_callback=lambda index, total, file_path, stage: stages.append(
                    (index, total, os.path.basename(file_path), stage)
                ),
            )

        self.assertTrue(stages)
        self.assertEqual(stages[0][:3], (1, 1, 'good.docx'))
        self.assertIn('正在生成识别结果', [item[3] for item in stages])

    def test_recognized_to_contract_row_uses_filename_fallbacks(self):
        row = recognized_to_contract_row({}, fallback_name='D:/contracts/合同A.docx')

        self.assertEqual(row['contract_no'], '合同A')
        self.assertEqual(row['contract_name'], '合同A')
        self.assertEqual(row['contract_amount_origin'], '0')

    def test_unsupported_file_type_reports_clear_error(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = os.path.join(temp_dir, 'contract.txt')
            with open(path, 'w', encoding='utf-8') as file:
                file.write(CONTRACT_TEXT)

            with self.assertRaisesRegex(ValueError, '仅支持 Word .docx 和文本型 PDF'):
                recognize_contract_file(path)

    def test_normalizers_are_conservative(self):
        self.assertEqual(normalize_date('2026年7月9日'), '2026-07-09')
        self.assertEqual(normalize_date('2026/7/9'), '2026-07-09')
        self.assertEqual(normalize_amount('１，０００.50'), '1000.5')
        self.assertEqual(normalize_amount('1000.00'), '1000')

    def test_contract_master_field_mapping_covers_recognized_fields(self):
        expected_labels = {
            '合同编号',
            '合同名称',
            '甲方单位',
            '乙方单位',
            '签约日期',
            '履约开始',
            '履约结束',
            '原始金额',
            '付款方式',
        }

        self.assertEqual(set(RECOGNIZED_FIELD_TO_LABEL.values()), expected_labels)

    def _write_minimal_text_pdf(self, path, text):
        stream = f'BT /F1 12 Tf 72 720 Td ({text}) Tj ET'.encode('utf-8')
        objects = [
            b'1 0 obj<< /Type /Catalog /Pages 2 0 R >>endobj\n',
            b'2 0 obj<< /Type /Pages /Kids [3 0 R] /Count 1 >>endobj\n',
            b'3 0 obj<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>endobj\n',
            b'4 0 obj<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>endobj\n',
            b'5 0 obj<< /Length ' + str(len(stream)).encode('ascii') + b' >>stream\n' + stream + b'\nendstream endobj\n',
        ]
        output = b'%PDF-1.4\n'
        offsets = [0]
        for item in objects:
            offsets.append(len(output))
            output += item
        xref_offset = len(output)
        output += b'xref\n0 6\n0000000000 65535 f \n'
        for offset in offsets[1:]:
            output += f'{offset:010d} 00000 n \n'.encode('ascii')
        output += b'trailer<< /Size 6 /Root 1 0 R >>\nstartxref\n'
        output += str(xref_offset).encode('ascii') + b'\n%%EOF\n'
        with open(path, 'wb') as file:
            file.write(output)


if __name__ == '__main__':
    unittest.main(verbosity=2)
