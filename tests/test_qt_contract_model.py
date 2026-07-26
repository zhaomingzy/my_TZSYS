import os
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from src.qt_app.window import ContractFilterProxy, ContractTableModel
from src.services.contract_service import parse_amount


class QtContractModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.model = ContractTableModel()
        self.model.set_rows([
            {
                'contract_id': 1, 'contract_no': 'HT-001', 'contract_name': '示范合同',
                'project_period': '项目 A / 一期', 'project_period_id': 11, 'performance_status': 0,
                'contract_amount_origin': 100, 'contract_amount_cost_included': 90, 'contract_amount_dynamic': 120, 'paid_amount': 30,
            },
            {
                'contract_id': 2, 'contract_no': 'HT-002', 'contract_name': '第二合同',
                'project_period': '项目 B / 二期', 'project_period_id': 22, 'performance_status': 1,
                'contract_amount_origin': 200, 'contract_amount_cost_included': 200, 'contract_amount_dynamic': 200, 'paid_amount': 80,
            },
        ])

    def test_model_formats_money_and_status(self):
        self.assertEqual(self.model.data(self.model.index(0, 5), Qt.DisplayRole), '100.00')
        self.assertEqual(self.model.data(self.model.index(0, 6), Qt.DisplayRole), '90.00')
        self.assertEqual(self.model.data(self.model.index(0, 9), Qt.DisplayRole), '履行中')

    def test_proxy_filters_keyword_period_and_status(self):
        proxy = ContractFilterProxy()
        proxy.setSourceModel(self.model)
        proxy.set_filters(keyword='示范', period_id=11, performance_status=0)
        self.assertEqual(proxy.rowCount(), 1)
        self.assertEqual(proxy.data(proxy.index(0, 1)), 'HT-001')

    def test_amount_validation(self):
        self.assertEqual(parse_amount('12.5'), 12.5)
        with self.assertRaises(ValueError):
            parse_amount('-1')
