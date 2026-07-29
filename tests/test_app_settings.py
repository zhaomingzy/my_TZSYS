import os
import sqlite3
import tempfile
import unittest

from src.services.app_settings import (
    DEFAULT_SETTINGS, create_backup, load_app_settings, masked_api_key, reset_app_settings,
    save_app_settings, validate_backup,
)


class AppSettingsTest(unittest.TestCase):
    def test_settings_round_trip_and_reset(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'settings.json')
            saved = save_app_settings({'contract_recognition_enabled': False, 'default_export_dir': 'D:/exports'}, path)
            self.assertFalse(saved['contract_recognition_enabled'])
            self.assertEqual(load_app_settings(path)['default_export_dir'], 'D:/exports')
            self.assertEqual(reset_app_settings(path), DEFAULT_SETTINGS)

    def test_backup_contains_database_and_attachments(self):
        with tempfile.TemporaryDirectory() as directory:
            db_path = os.path.join(directory, 'ledger.db')
            conn = sqlite3.connect(db_path)
            conn.execute('CREATE TABLE test_data (value TEXT)')
            conn.execute("INSERT INTO test_data VALUES ('ok')")
            conn.commit()
            conn.close()
            files = os.path.join(directory, 'files')
            os.makedirs(files)
            with open(os.path.join(files, 'attachment.txt'), 'w', encoding='utf-8') as file:
                file.write('attachment')
            backup = create_backup(os.path.join(directory, 'backups'), db_path, files)
            self.assertEqual(validate_backup(backup), os.path.join(backup, 'ledger.db'))
            self.assertTrue(os.path.isfile(os.path.join(backup, 'files', 'attachment.txt')))

    def test_masks_api_key(self):
        self.assertEqual(masked_api_key(''), '未配置')
        self.assertEqual(masked_api_key('abcdefghijk'), '已配置（已脱敏）')

    def test_corrupt_settings_fall_back_to_typed_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'settings.json')
            with open(path, 'w', encoding='utf-8') as file:
                file.write('{broken')
            self.assertEqual(load_app_settings(path), DEFAULT_SETTINGS)

    def test_invalid_window_close_action_falls_back_to_ask(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, 'settings.json')
            save_app_settings({'window_close_action': 'invalid'}, path)
            self.assertEqual(load_app_settings(path)['window_close_action'], 'ask')
