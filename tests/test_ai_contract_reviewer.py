import unittest
import os
import tempfile
import json
from unittest.mock import patch
from PIL import Image

from src.models.ai_contract_reviewer import (
    PROVIDER_PRESETS,
    load_ai_review_settings,
    parse_review_response,
    review_contract_recognition,
    review_handwritten_contract_number,
    repair_batch_recognition_fields,
    suspicious_batch_repair_fields,
    should_ai_review,
    save_ai_review_settings,
    test_ai_review_connection,
)


class AiContractReviewerTest(unittest.TestCase):
    def test_should_review_low_confidence_or_ocr_noise(self):
        self.assertTrue(should_ai_review({'_confidence': 0.5}))
        self.assertTrue(should_ai_review({
            '_confidence': 1.0,
            'contract_name': '测试合同',
            'contract_party_a': '甲方公司',
            'contract_party_b': '」匕京公司',
            'sign_date': '2026-07-11',
        }))

    def test_supplement_fields_do_not_require_contract_parties_for_ai_review(self):
        recognized = {
            'contract_no': 'BC-001', 'contract_name': '补充协议',
            'contract_amount_origin': '1000', 'sign_date': '2026-07-14', 'start_date': '2026-07-15',
        }
        self.assertFalse(should_ai_review(
            recognized,
            review_fields=('contract_no', 'contract_name', 'contract_amount_origin', 'sign_date', 'start_date'),
            required_fields=('contract_no', 'contract_name', 'contract_amount_origin', 'sign_date'),
        ))

    def test_parse_review_response_accepts_json_fence(self):
        result = parse_review_response('```json\n{"contract_name": "测试合同"}\n```')
        self.assertEqual(result['contract_name'], '测试合同')

    def test_review_keeps_local_result_when_disabled(self):
        original = {'contract_name': '本地合同', '_confidence': 0.5}
        with patch('src.models.ai_contract_reviewer.load_ai_review_settings', return_value={
            'enabled': False, 'api_key': '', 'model': 'qwen-plus', 'base_url': 'https://example.test',
        }):
            result = review_contract_recognition('文本', original)
        self.assertEqual(result, original)

    def test_review_merges_usable_ai_fields(self):
        original = {
            'contract_name': '错误名称', 'contract_party_a': '甲方公司',
            'contract_party_b': '乙方公司', 'sign_date': '2026-07-11', '_confidence': 0.5,
        }
        with patch('src.models.ai_contract_reviewer.load_ai_review_settings', return_value={
            'enabled': True, 'api_key': 'sk-test', 'model': 'qwen-plus', 'base_url': 'https://example.test',
        }), patch('src.models.ai_contract_reviewer.call_chat_completion', return_value='{"contract_name": "修正合同"}'):
            result = review_contract_recognition('文本', original, '测试.pdf')
        self.assertEqual(result['contract_name'], '修正合同')
        self.assertTrue(result['_ai_reviewed'])

    def test_review_reports_ai_stage_only_when_called(self):
        original = {
            'contract_name': '错误名称', 'contract_party_a': '甲方公司',
            'contract_party_b': '乙方公司', 'sign_date': '2026-07-11', '_confidence': 0.5,
        }
        stages = []
        with patch('src.models.ai_contract_reviewer.load_ai_review_settings', return_value={
            'enabled': True, 'provider': 'bailian', 'api_key': 'sk-test',
            'model': 'qwen-plus', 'base_url': 'https://example.test',
        }), patch('src.models.ai_contract_reviewer.call_chat_completion', return_value='{}'):
            review_contract_recognition('文本', original, progress_callback=stages.append)
        self.assertEqual(stages, ['当前 AI 正在复核'])

    def test_payment_method_is_not_a_general_ai_review_field(self):
        from src.models.ai_contract_reviewer import build_review_prompt

        prompt = build_review_prompt(
            '第五条 合同价款支付',
            {'payment_method_desc': ''},
            '测试合同.pdf',
        )
        self.assertNotIn('payment_method_desc', prompt)
        self.assertNotIn('付款方式字段必须独立从合同中提取', prompt)

    def test_agnes_preset_uses_compatible_chat_endpoint(self):
        preset = PROVIDER_PRESETS['agnes']
        self.assertEqual(preset['base_url'], 'https://apihub.agnes-ai.com/v1')
        self.assertEqual(preset['default_model'], 'agnes-2.0-flash')

    def test_connection_test_returns_api_model_name(self):
        settings = {
            'provider': 'agnes', 'api_key': 'sk-test', 'model': 'agnes-2.0-flash',
            'base_url': 'https://apihub.agnes-ai.com/v1',
        }
        with patch('src.models.ai_contract_reviewer.request_chat_completion', return_value={'model': 'agnes-2.0-flash'}):
            self.assertEqual(test_ai_review_connection(settings), 'agnes-2.0-flash')

    def test_handwritten_number_review_sends_only_image_message_and_parses_json(self):
        with tempfile.TemporaryDirectory() as directory:
            image_path = os.path.join(directory, 'number.png')
            Image.new('RGB', (32, 16), 'white').save(image_path)
            with patch('src.models.ai_contract_reviewer.load_ai_review_settings', return_value={
                'enabled': True, 'api_key': 'sk-test', 'model': 'vision-test',
                'base_url': 'https://example.test',
            }), patch(
                'src.models.ai_contract_reviewer.call_chat_completion', return_value='{"contract_no":"HT-2026-001"}'
            ) as completion:
                value, error = review_handwritten_contract_number(image_path, 'HT-2026-00?')

        self.assertEqual(value, 'HT-2026-001')
        self.assertEqual(error, '')
        messages = completion.call_args.kwargs['messages']
        self.assertEqual(messages[1]['content'][1]['type'], 'image_url')
        self.assertNotIn('完整合同', messages[1]['content'][0]['text'])

    def test_handwritten_number_review_never_calls_ai_when_disabled(self):
        with patch('src.models.ai_contract_reviewer.load_ai_review_settings', return_value={
            'enabled': False, 'api_key': '', 'model': 'qwen-plus', 'base_url': 'https://example.test',
        }), patch('src.models.ai_contract_reviewer.call_chat_completion') as completion:
            value, error = review_handwritten_contract_number('not-used.png')

        self.assertEqual(value, '')
        self.assertIn('未启用', error)
        completion.assert_not_called()

    def test_batch_repair_targets_only_obvious_overflow_or_invalid_fields(self):
        candidates = suspicious_batch_repair_fields({
            'contract_name': '测试合同',
            'contract_party_a': '北京测试有限公司（以下简称甲方）负责全部项目实施及其他条款内容',
            'sign_date': '2026/7/1',
        })

        self.assertNotIn('contract_name', candidates)
        self.assertIn('contract_party_a', candidates)
        self.assertIn('sign_date', candidates)

    def test_batch_repair_can_clear_obviously_wrong_field_without_guessing(self):
        recognized = {
            'contract_party_a': '甲方：北京测试有限公司（以下简称甲方）负责全部项目实施及其他条款内容',
            '_layout_context': '第1页/主体信息区：甲方：北京测试有限公司',
        }
        with patch('src.models.ai_contract_reviewer.load_ai_review_settings', return_value={
            'enabled': True, 'api_key': 'sk-test', 'model': 'qwen-plus', 'base_url': 'https://example.test',
        }), patch('src.models.ai_contract_reviewer.call_chat_completion', return_value='{"contract_party_a":""}'):
            repaired = repair_batch_recognition_fields(recognized, '测试合同.pdf')

        self.assertEqual(repaired['contract_party_a'], '')
        self.assertIn('已清空待人工填写', repaired['_batch_ai_repair_status'])

    def test_batch_repair_skips_network_when_no_obvious_problem(self):
        recognized = {'contract_name': '测试合同', 'contract_party_a': '测试甲方有限公司'}
        with patch('src.models.ai_contract_reviewer.call_chat_completion') as completion:
            repaired = repair_batch_recognition_fields(recognized, '测试合同.pdf')

        completion.assert_not_called()
        self.assertIn('无需 AI 修复', repaired['_batch_ai_repair_status'])

    def test_provider_api_keys_are_stored_in_credential_store_not_json(self):
        with tempfile.TemporaryDirectory() as directory:
            settings_path = os.path.join(directory, 'settings.json')
            secrets = {}
            def write_secret(provider, value): secrets[provider] = value
            def read_secret(provider): return secrets.get(provider, '')
            with patch('src.models.ai_contract_reviewer.SETTINGS_PATH', settings_path), \
                 patch('src.models.ai_contract_reviewer.write_api_key', side_effect=write_secret), \
                 patch('src.models.ai_contract_reviewer.read_api_key', side_effect=read_secret):
                save_ai_review_settings({
                    'provider': 'bailian', 'api_key': 'bailian-key',
                })
                bailian = load_ai_review_settings()
                save_ai_review_settings({
                    **bailian, 'provider': 'agnes', 'api_key': 'agnes-key',
                })
                agnes = load_ai_review_settings()
            self.assertEqual(agnes['api_key'], 'agnes-key')
            self.assertEqual(secrets['bailian'], 'bailian-key')
            with open(settings_path, encoding='utf-8') as file:
                serialized = json.load(file)
            self.assertNotIn('api_key', serialized)
            self.assertNotIn('api_keys', serialized)

    def test_legacy_key_migrates_and_is_removed_from_json(self):
        with tempfile.TemporaryDirectory() as directory:
            settings_path = os.path.join(directory, 'settings.json')
            with open(settings_path, 'w', encoding='utf-8') as file:
                json.dump({'enabled': True, 'provider': 'bailian', 'api_key': 'legacy-key'}, file)
            secrets = {}
            with patch('src.models.ai_contract_reviewer.SETTINGS_PATH', settings_path), \
                 patch('src.models.ai_contract_reviewer.write_api_key', side_effect=lambda p, v: secrets.update({p: v})), \
                 patch('src.models.ai_contract_reviewer.read_api_key', side_effect=lambda p: secrets.get(p, '')):
                loaded = load_ai_review_settings()
            self.assertEqual(loaded['api_key'], 'legacy-key')
            with open(settings_path, encoding='utf-8') as file:
                self.assertNotIn('api_key', json.load(file))


if __name__ == '__main__':
    unittest.main(verbosity=2)
