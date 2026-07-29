"""Local preferences and backup helpers for the desktop application."""

import json
import os
import shutil
import sqlite3
from datetime import datetime
from src.runtime_paths import data_path

DATA_DIR = data_path()
SETTINGS_PATH = data_path('app_settings.json')
DEFAULT_SETTINGS = {
    'config_version': 3,
    'contract_recognition_enabled': True,
    'warn_low_confidence': True,
    'require_manual_ocr_review': True,
    'default_export_dir': '',
    'window_close_action': 'ask',
    'compact_display': False,
    'contract_number_mode': 'manual',
    'contract_number_use_project': True,
    'contract_number_use_period': True,
    'contract_number_use_cost': True,
    'contract_number_use_custom1': False,
    'contract_number_use_custom2': False,
    'contract_number_use_sequence': True,
    'contract_number_custom1': '',
    'contract_number_custom2': '',
    'contract_number_preserve_deleted': True,
    'cost_category_codes': {
        '土地成本': 'TD', '建安成本': 'JA', '管理费用': 'GL',
        '营销费用': 'YX', '财务费用': 'CW',
    },
}


def load_app_settings(settings_path=SETTINGS_PATH):
    settings = dict(DEFAULT_SETTINGS)
    try:
        with open(settings_path, 'r', encoding='utf-8') as file:
            saved = json.load(file)
    except (OSError, json.JSONDecodeError):
        saved = {}
    if isinstance(saved, dict):
        settings.update({key: saved[key] for key in DEFAULT_SETTINGS if key in saved})
    settings['config_version'] = 3
    for key in ('contract_recognition_enabled', 'warn_low_confidence', 'require_manual_ocr_review', 'compact_display',
                'contract_number_use_project', 'contract_number_use_period', 'contract_number_use_cost',
                'contract_number_use_custom1', 'contract_number_use_custom2', 'contract_number_use_sequence',
                'contract_number_preserve_deleted'):
        settings[key] = bool(settings[key])
    settings['default_export_dir'] = str(settings['default_export_dir'] or '').strip()
    if settings['contract_number_mode'] not in ('manual', 'system'):
        settings['contract_number_mode'] = 'manual'
    for key in ('contract_number_custom1', 'contract_number_custom2'):
        settings[key] = str(settings[key] or '').strip().upper()
    if settings['window_close_action'] not in ('ask', 'minimize', 'exit'):
        settings['window_close_action'] = 'ask'
    defaults = DEFAULT_SETTINGS['cost_category_codes']
    saved_codes = settings.get('cost_category_codes')
    settings['cost_category_codes'] = {
        name: str((saved_codes or {}).get(name, code) or code).strip().upper()
        for name, code in defaults.items()
    }
    return settings


def save_app_settings(settings, settings_path=SETTINGS_PATH):
    saved = dict(DEFAULT_SETTINGS)
    saved.update({key: settings.get(key, saved[key]) for key in saved})
    os.makedirs(os.path.dirname(settings_path), exist_ok=True)
    with open(settings_path, 'w', encoding='utf-8') as file:
        json.dump(saved, file, ensure_ascii=False, indent=2)
    return load_app_settings(settings_path)


def reset_app_settings(settings_path=SETTINGS_PATH):
    return save_app_settings(DEFAULT_SETTINGS, settings_path=settings_path)


def masked_api_key(api_key):
    value = str(api_key or '').strip()
    if not value:
        return '未配置'
    return '已配置（已脱敏）'


def create_backup(target_root, db_path, attachments_dir, now=None):
    """Create a self-contained database and attachment backup directory."""
    if not target_root:
        raise ValueError('请选择备份保存目录')
    os.makedirs(target_root, exist_ok=True)
    stamp = (now or datetime.now()).strftime('%Y%m%d_%H%M%S')
    backup_dir = os.path.join(target_root, f'地产成本台账备份_{stamp}')
    os.makedirs(backup_dir, exist_ok=False)

    database_target = os.path.join(backup_dir, 'ledger.db')
    source = sqlite3.connect(db_path)
    target = sqlite3.connect(database_target)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()

    if os.path.isdir(attachments_dir):
        shutil.copytree(attachments_dir, os.path.join(backup_dir, 'files'))
    return backup_dir


def validate_backup(backup_dir):
    database_path = os.path.join(backup_dir or '', 'ledger.db')
    if not os.path.isfile(database_path):
        raise ValueError('所选目录不是有效备份，缺少 ledger.db')
    connection = sqlite3.connect(database_path)
    try:
        connection.execute('PRAGMA schema_version').fetchone()
    except sqlite3.DatabaseError as exc:
        raise ValueError('备份数据库无法读取') from exc
    finally:
        connection.close()
    return database_path


def check_database_integrity(db_path):
    """Return SQLite's integrity-check result without changing the database."""
    connection = sqlite3.connect(db_path)
    try:
        rows = connection.execute('PRAGMA integrity_check').fetchall()
    finally:
        connection.close()
    return [str(row[0]) for row in rows]
