import sqlite3
import unittest

from src.services.app_settings import DEFAULT_SETTINGS
from src.services.contract_numbering import (
    allocate, bind, build_prefix, compose_number, mark_deleted, normalize_code,
    next_sequence, validate_number_settings,
)


class ContractNumberingTest(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(':memory:')
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript('''
            CREATE TABLE number_registry (
                registry_id INTEGER PRIMARY KEY AUTOINCREMENT,
                number_type TEXT NOT NULL, prefix TEXT NOT NULL,
                sequence_no INTEGER NOT NULL, record_id INTEGER,
                status TEXT NOT NULL DEFAULT 'active',
                created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(number_type, prefix, sequence_no)
            );
        ''')

    def tearDown(self):
        self.conn.close()

    def settings(self):
        result = dict(DEFAULT_SETTINGS)
        result['cost_category_codes'] = dict(DEFAULT_SETTINGS['cost_category_codes'])
        return result

    def test_code_normalization_and_validation(self):
        self.assertEqual(normalize_code(' ab12 ', '项目编码'), 'AB12')
        for value in ('A-B', '中文', 'ABCDE', ''):
            with self.assertRaises(ValueError):
                normalize_code(value)

    def test_cost_code_is_after_period_and_prefixes_count_independently(self):
        settings = validate_number_settings(self.settings())
        ja = build_prefix(settings, 'XM', 'FQ', '建安成本')
        td = build_prefix(settings, 'XM', 'FQ', '土地成本')
        self.assertEqual(ja, 'XM-FQ-JA')
        self.assertEqual(td, 'XM-FQ-TD')
        self.assertEqual(next_sequence(self.conn, 'contract', ja)[0], 1)
        registry_id, sequence = allocate(self.conn, 'contract', ja)
        bind(self.conn, registry_id, 10)
        self.assertEqual(compose_number(ja, sequence), 'XM-FQ-JA-001')
        self.assertEqual(next_sequence(self.conn, 'contract', td)[0], 1)

    def test_deleted_number_preserves_or_fills_gap(self):
        prefix = 'XM-FQ-JA'
        first, _ = allocate(self.conn, 'contract', prefix); bind(self.conn, first, 1)
        second, _ = allocate(self.conn, 'contract', prefix); bind(self.conn, second, 2)
        mark_deleted(self.conn, 'contract', 1)
        self.assertEqual(next_sequence(self.conn, 'contract', prefix, True)[0], 3)
        self.assertEqual(next_sequence(self.conn, 'contract', prefix, False), (1, True))
        reused, sequence = allocate(self.conn, 'contract', prefix, False)
        bind(self.conn, reused, 3)
        self.assertEqual(sequence, 1)

    def test_sequence_expands_after_999(self):
        self.conn.execute(
            "INSERT INTO number_registry(number_type,prefix,sequence_no,status) VALUES('contract','P',999,'deleted')"
        )
        self.assertEqual(next_sequence(self.conn, 'contract', 'P', True)[0], 1000)
        self.assertEqual(compose_number('P', 1000), 'P-1000')

    def test_custom_and_cost_codes_must_be_valid_and_unique(self):
        settings = self.settings()
        settings['contract_number_use_custom1'] = True
        settings['contract_number_custom1'] = 'x-1'
        with self.assertRaises(ValueError):
            validate_number_settings(settings)
        settings = self.settings()
        settings['cost_category_codes']['土地成本'] = 'JA'
        with self.assertRaises(ValueError):
            validate_number_settings(settings)


if __name__ == '__main__':
    unittest.main()
