import os
import sys
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.contract_change_recognizer import (
    extract_change_amount,
    merge_change_review_values,
    recognize_change_text,
    review_change_recognition,
)
from unittest.mock import patch
from src.views.contract_change_view import get_change_recognition_field_labels
from src.views.contract_master_view import summarize_recognition


class ContractChangeRecognizerTest(unittest.TestCase):
    def test_design_change_fields_are_recognized(self):
        result = recognize_change_text(
            '''设计变更通知单
变更编号：SJBG-2026-01
变更名称：基础梁配筋调整
变更日期：2026年07月14日
变更内容：基础梁钢筋按最新图纸调整。
核增金额：12.5万元'''
        )

        self.assertEqual(result['change_type'], '设计变更')
        self.assertEqual(result['change_no'], 'SJBG-2026-01')
        self.assertEqual(result['change_name'], '基础梁配筋调整')
        self.assertEqual(result['sign_date'], '2026-07-14')
        self.assertEqual(result['change_content'], '基础梁钢筋按最新图纸调整。')
        self.assertEqual(result['change_amount'], '125000')

    def test_engineering_visa_fields_are_recognized(self):
        result = recognize_change_text(
            '''工程签证单
签证编号：QZ-008
签证名称：雨季排水增加工程
签证日期：2026-07-12
签证内容：增加临时排水沟及抽排设备。'''
        )

        self.assertEqual(result['change_type'], '工程签证')
        self.assertEqual(result['change_no'], 'QZ-008')
        self.assertEqual(result['change_name'], '雨季排水增加工程')
        self.assertEqual(result['sign_date'], '2026-07-12')
        self.assertEqual(result['change_content'], '增加临时排水沟及抽排设备。')

    def test_conflicting_or_missing_type_is_not_selected(self):
        self.assertNotIn('change_type', recognize_change_text('编号：X-1\n名称：未分类事项'))
        result = recognize_change_text('设计变更及工程签证\n编号：X-2')
        self.assertNotIn('change_type', result)

    def test_ai_review_only_merges_allowed_nonempty_fields(self):
        result = merge_change_review_values(
            {'change_no': 'LOCAL-1', 'remark': 'keep'},
            {'change_type': '签证', 'change_no': '', 'sign_date': '2026年07月14日', 'remark': 'replace'},
        )

        self.assertEqual(result['change_type'], '工程签证')
        self.assertEqual(result['change_no'], 'LOCAL-1')
        self.assertEqual(result['sign_date'], '2026-07-14')
        self.assertEqual(result['remark'], 'keep')

    def test_design_change_result_uses_design_field_labels(self):
        recognized = {
            'change_type': '设计变更',
            'change_no': 'SJBG-01',
            'change_name': '梁配筋调整',
            'sign_date': '2026-07-14',
            'change_content': '按图纸调整。',
            'change_amount': '125000',
            '_ai_review_status': 'AI复核未启用',
            '_applied_fields': 'change_no',
        }

        recognized_labels, missing_labels = summarize_recognition(
            recognized, get_change_recognition_field_labels(recognized)
        )

        self.assertEqual(
            recognized_labels,
            [
                ('变更类型', '设计变更'), ('变更编号', 'SJBG-01'), ('变更名称', '梁配筋调整'),
                ('变更日期', '2026-07-14'), ('变更内容', '按图纸调整。'), ('增减金额', '125000'),
            ],
        )
        self.assertEqual(missing_labels, [])

    def test_engineering_visa_result_uses_visa_field_labels(self):
        recognized = {
            'change_type': '工程签证',
            'change_no': 'QZ-08',
            'change_name': '临排工程',
            'sign_date': '2026-07-12',
            'change_content': '增加排水沟。',
        }

        recognized_labels, _ = summarize_recognition(
            recognized, get_change_recognition_field_labels(recognized)
        )

        self.assertEqual(
            [label for label, _ in recognized_labels],
            ['变更类型', '签证编号', '签证名称', '签证日期', '签证内容'],
        )

    def test_missing_type_uses_neutral_labels_and_prompts_for_type(self):
        recognized = {'change_no': 'X-01', 'change_name': '未分类事项'}

        recognized_labels, missing_labels = summarize_recognition(
            recognized, get_change_recognition_field_labels(recognized)
        )

        self.assertEqual(recognized_labels, [('编号', 'X-01'), ('变更签证名称', '未分类事项')])
        self.assertEqual(missing_labels, ['变更类型', '变更日期', '变更内容', '增减金额'])

    def test_change_amount_recognizes_increase_reduction_and_signed_delta(self):
        self.assertEqual(extract_change_amount('增加金额：1,200元'), '1200')
        self.assertEqual(extract_change_amount('核减金额：3.5万元'), '-35000')
        self.assertEqual(extract_change_amount('增减金额：-680元'), '-680')

    def test_ambiguous_amount_is_not_auto_recognized(self):
        self.assertEqual(extract_change_amount('合同金额：800万元\n税额：20万元'), '')
        self.assertEqual(extract_change_amount('增减金额：600元'), '')

    def test_change_ai_review_skips_when_local_fields_are_complete(self):
        recognized = {
            'change_type': '工程签证', 'change_no': 'QZ-01', 'change_name': '临排工程',
            'sign_date': '2026-07-12', 'change_content': '增加排水沟。', 'change_amount': '1000',
        }
        with patch('src.models.contract_change_recognizer.load_ai_review_settings', return_value={
            'enabled': True, 'provider': 'bailian', 'api_key': 'sk-test',
        }), patch('src.models.contract_change_recognizer.request_chat_completion') as request:
            result = review_change_recognition('文本', recognized)

        request.assert_not_called()
        self.assertEqual(result['_ai_review_status'], '本地识别已满足，无需 AI 复核')


if __name__ == '__main__':
    unittest.main(verbosity=2)
