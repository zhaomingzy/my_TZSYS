import os
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.models.db_manager import DatabaseManager
from src.services.contract_similarity import find_similar_contracts, similarity_reason


class ContractSimilarityTest(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db = DatabaseManager(os.path.join(self.temp_dir.name, 'ledger.db'))
        self.period_id = self.db.execute_write(
            "INSERT INTO project_period (project_name, period_name, project_period_code) VALUES ('项目A', '一期', 'A-1')"
        )
        self.contract_id = self.db.execute_write(
            '''INSERT INTO contract_master
               (project_period_id, contract_no, contract_name, contract_party_a, contract_party_b, sign_date, contract_amount_origin)
               VALUES (?, 'HT-001', '项目A机电安装工程合同', '甲方', '乙方', '2026-01-01', 1000000)''',
            (self.period_id,),
        )

    def tearDown(self):
        self.db.close()
        self.temp_dir.cleanup()

    def test_exact_contract_number_is_strict_duplicate(self):
        matches = find_similar_contracts(self.db, {'contract_no': 'HT-001', 'contract_name': '其他合同'})
        self.assertEqual(matches[0]['contract_id'], self.contract_id)
        self.assertTrue(matches[0]['strict'])
        self.assertIn('合同编号相同', similarity_reason(matches[0]))

    def test_business_fingerprint_is_strict_duplicate(self):
        matches = find_similar_contracts(self.db, {
            'project_period_id': self.period_id,
            'contract_name': '项目A机电安装工程合同',
            'contract_party_a': '甲方', 'contract_party_b': '乙方',
            'sign_date': '2026-01-01', 'contract_amount_origin': 1000000,
        })
        self.assertTrue(matches[0]['strict'])
        self.assertIn('业务指纹完全一致', matches[0]['reasons'])

    def test_high_name_similarity_is_reported_without_becoming_strict(self):
        matches = find_similar_contracts(self.db, {
            'contract_name': '项目A机电安装工程合同补充',
            'contract_party_b': '乙方', 'contract_amount_origin': 1005000,
        })
        self.assertEqual(matches[0]['contract_id'], self.contract_id)
        self.assertFalse(matches[0]['strict'])
        self.assertGreaterEqual(matches[0]['similarity'], 85)
        self.assertIn('乙方一致', matches[0]['reasons'])
        self.assertIn('签约金额一致或接近', matches[0]['reasons'])


if __name__ == '__main__':
    unittest.main()
