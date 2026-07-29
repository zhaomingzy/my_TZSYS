"""System settings page for local desktop behaviour and contract recognition."""

import os
import shutil
import threading
import platform
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from src.models.ai_contract_reviewer import (
    PROVIDER_PRESETS, load_ai_review_settings, save_ai_review_settings, test_ai_review_connection,
)
from src.models.attachment_manager import DEFAULT_UPLOAD_DIR
from src.models.db_manager import DB_PATH, db
from src.services.app_settings import (
    DATA_DIR, SETTINGS_PATH, check_database_integrity, create_backup, load_app_settings, masked_api_key, reset_app_settings,
    save_app_settings, validate_backup,
)
from src.services.credential_store import CredentialStoreError, delete_api_key, read_api_key
from src.services.contract_numbering import COST_CATEGORIES, compose_number, renumber_system_contracts, system_contract_count, validate_number_settings
from src.views.ui_theme import TickCheckbutton

APP_VERSION = 'V1.3.5'

CLOSE_ACTION_LABELS = {
    'ask': '每次询问',
    'minimize': '总是最小化到托盘',
    'exit': '总是退出程序',
}
CLOSE_ACTION_VALUES = {label: value for value, label in CLOSE_ACTION_LABELS.items()}


SETTINGS_SEARCH_ENTRIES = (
    {'kind': 'settings', 'category': '系统设置', 'target_id': 'recognition',
     'label': '系统设置 · 合同识别与复核', 'keywords': '合同识别 批量识别 Word PDF 低置信度 人工复核', 'detail': '识别与复核'},
    {'kind': 'settings', 'category': '系统设置', 'target_id': 'recognition.enabled',
     'label': '系统设置 · 启用合同识别', 'keywords': '启用 关闭 Word PDF 合同识别 批量识别', 'detail': '合同识别与复核'},
    {'kind': 'settings', 'category': '系统设置', 'target_id': 'recognition.review',
     'label': '系统设置 · 识别后人工复核', 'keywords': '低置信度 提醒 待人工复核 OCR', 'detail': '合同识别与复核'},
    {'kind': 'settings', 'category': '系统设置', 'target_id': 'ai',
     'label': '系统设置 · AI 服务', 'keywords': 'AI 复核 服务商 API Key 模型 地址 凭据', 'detail': 'AI 服务'},
    {'kind': 'settings', 'category': '系统设置', 'target_id': 'ai.credentials',
     'label': '系统设置 · AI 凭据', 'keywords': 'API Key 凭据 替换 清除 Windows 凭据库', 'detail': 'AI 服务'},
    {'kind': 'settings', 'category': '系统设置', 'target_id': 'numbering',
     'label': '系统设置 · 合同自动编号', 'keywords': '合同编码 项目编码 分期编码 成本科目 自定义段 顺序号 占位 补位', 'detail': '合同编码'},
    {'kind': 'settings', 'category': '系统设置', 'target_id': 'data',
     'label': '系统设置 · 数据与导出', 'keywords': '数据目录 附件 默认导出目录 备份 恢复', 'detail': '数据与导出'},
    {'kind': 'settings', 'category': '系统设置', 'target_id': 'data.backup',
     'label': '系统设置 · 备份与恢复', 'keywords': '备份 恢复 数据库 附件 覆盖', 'detail': '数据与导出'},
    {'kind': 'settings', 'category': '系统设置', 'target_id': 'data.close_behavior',
     'label': '系统设置 · 关闭窗口行为', 'keywords': '关闭 最小化 托盘 退出 记住 默认', 'detail': '数据与导出'},
    {'kind': 'settings', 'category': '系统设置', 'target_id': 'system',
     'label': '系统设置 · 系统信息与诊断', 'keywords': '系统信息 数据库完整性 诊断 配置 日志', 'detail': '系统信息'},
)


def get_settings_search_entries():
    """Future submenus only need to append an entry with a stable target_id."""
    return [dict(entry) for entry in SETTINGS_SEARCH_ENTRIES]


class SettingsView:
    def __init__(self, parent):
        self.parent = parent
        self.app_settings = load_app_settings()
        self.ai_settings = load_ai_review_settings()
        self.build(parent)
        if self.ai_settings.get('credential_migration_failed'):
            self.parent.after_idle(lambda: messagebox.showwarning(
                'AI 凭据迁移未完成',
                '旧配置中的明文 API Key 已从配置文件移除，但未能写入 Windows 凭据库。AI 复核已关闭，请重新填写凭据。',
                parent=self.parent,
            ))

    def build(self, parent):
        main = ttk.Frame(parent, padding=10)
        main.pack(fill=tk.BOTH, expand=True)
        main.columnconfigure(0, weight=1)

        self.recognition_enabled_var = tk.BooleanVar(value=self.app_settings['contract_recognition_enabled'])
        self.warn_low_confidence_var = tk.BooleanVar(value=self.app_settings['warn_low_confidence'])
        self.manual_review_var = tk.BooleanVar(value=self.app_settings['require_manual_ocr_review'])
        recognition = ttk.LabelFrame(main, text='合同识别与复核', padding=12)
        self.search_anchors = {'recognition': recognition, 'recognition.enabled': recognition, 'recognition.review': recognition}
        recognition.grid(row=0, column=0, sticky='ew', pady=(0, 10))
        TickCheckbutton(recognition, text='启用 Word/PDF 合同识别与批量识别导入', variable=self.recognition_enabled_var).pack(anchor=tk.W, pady=2)
        TickCheckbutton(recognition, text='低置信度识别结果显示提醒', variable=self.warn_low_confidence_var).pack(anchor=tk.W, pady=2)
        TickCheckbutton(recognition, text='识别导入的合同默认标记为待人工复核', variable=self.manual_review_var).pack(anchor=tk.W, pady=2)

        numbering = ttk.LabelFrame(main, text='合同编码', padding=12)
        self.search_anchors['numbering'] = numbering
        numbering.grid(row=1, column=0, sticky='ew', pady=(0, 10))
        self.number_mode_var = tk.StringVar(value=self.app_settings['contract_number_mode'])
        ttk.Radiobutton(numbering, text='自动识别／手动填写', variable=self.number_mode_var, value='manual', command=self.update_number_example).grid(row=0, column=0, sticky='w')
        ttk.Radiobutton(numbering, text='根据系统规则自动生成', variable=self.number_mode_var, value='system', command=self.update_number_example).grid(row=0, column=1, sticky='w', padx=(20, 0))
        self.number_flags = {}
        flag_defs = (
            ('project', '项目编码'), ('period', '分期编码'), ('cost', '成本科目编码'),
            ('custom1', '自定义编码段 1'), ('custom2', '自定义编码段 2'), ('sequence', '系统顺序号'),
        )
        for index, (key, label) in enumerate(flag_defs):
            var = tk.BooleanVar(value=self.app_settings[f'contract_number_use_{key}'])
            self.number_flags[key] = var
            TickCheckbutton(numbering, text=label, variable=var).grid(row=1 + index // 3, column=index % 3, sticky='w', pady=3)
            var.trace_add('write', lambda *_args: self.update_number_example())
        self.custom_vars = {
            'custom1': tk.StringVar(value=self.app_settings['contract_number_custom1']),
            'custom2': tk.StringVar(value=self.app_settings['contract_number_custom2']),
        }
        ttk.Label(numbering, text='自定义段 1:').grid(row=3, column=0, sticky='e', pady=3)
        ttk.Entry(numbering, textvariable=self.custom_vars['custom1'], width=10).grid(row=3, column=1, sticky='w')
        ttk.Label(numbering, text='自定义段 2:').grid(row=4, column=0, sticky='e', pady=3)
        ttk.Entry(numbering, textvariable=self.custom_vars['custom2'], width=10).grid(row=4, column=1, sticky='w')
        for var in self.custom_vars.values():
            var.trace_add('write', lambda *_args: self.update_number_example())
        ttk.Label(numbering, text='成本科目编码（1～4位字母或数字）:').grid(row=5, column=0, sticky='ne', pady=(8, 3))
        code_frame = ttk.Frame(numbering); code_frame.grid(row=5, column=1, columnspan=2, sticky='w')
        self.cost_code_vars = {}
        for index, name in enumerate(COST_CATEGORIES):
            ttk.Label(code_frame, text=name).grid(row=index // 3 * 2, column=index % 3, padx=(0, 12), sticky='w')
            var = tk.StringVar(value=self.app_settings['cost_category_codes'][name]); self.cost_code_vars[name] = var
            ttk.Entry(code_frame, textvariable=var, width=8).grid(row=index // 3 * 2 + 1, column=index % 3, padx=(0, 12), sticky='w')
            var.trace_add('write', lambda *_args: self.update_number_example())
        self.preserve_deleted_var = tk.BooleanVar(value=self.app_settings['contract_number_preserve_deleted'])
        TickCheckbutton(numbering, text='删除合同后保留原序号占位', variable=self.preserve_deleted_var).grid(row=6, column=0, columnspan=3, sticky='w', pady=(8, 2))
        ttk.Label(numbering, text='关闭后仅在相同完整前缀内优先补最小空号；切换不会改动已有编号。', foreground='#6C6C70').grid(row=7, column=0, columnspan=3, sticky='w')
        self.number_example_var = tk.StringVar()
        ttk.Label(numbering, text='格式示例:').grid(row=8, column=0, sticky='e', pady=(8, 0))
        ttk.Label(numbering, textvariable=self.number_example_var, font=('Microsoft YaHei', 11, 'bold'), foreground='#005FB8').grid(row=8, column=1, columnspan=2, sticky='w', pady=(8, 0))
        self.update_number_example()

        ai = ttk.LabelFrame(main, text='AI 服务', padding=12)
        self.search_anchors.update({'ai': ai, 'ai.credentials': ai})
        ai.grid(row=2, column=0, sticky='ew', pady=(0, 10))
        ai.columnconfigure(1, weight=1)
        self.ai_enabled_var = tk.BooleanVar(value=self.ai_settings['enabled'])
        TickCheckbutton(ai, text='启用 AI 复核（仅在本地识别不充分时调用）', variable=self.ai_enabled_var).grid(row=0, column=0, columnspan=2, sticky=tk.W, pady=(0, 8))
        ttk.Label(ai, text='服务商:').grid(row=1, column=0, sticky=tk.E, padx=(0, 8), pady=3)
        self.provider_var = tk.StringVar(value=self.ai_settings['provider'])
        self.provider_combo = ttk.Combobox(ai, textvariable=self.provider_var, state='readonly', width=32)
        self.provider_combo['values'] = tuple(f'{key} | {value["label"]}' for key, value in PROVIDER_PRESETS.items())
        self.provider_combo.set(self.provider_display(self.ai_settings['provider']))
        self.provider_combo.grid(row=1, column=1, sticky='w', pady=3)
        self.provider_combo.bind('<<ComboboxSelected>>', self.on_provider_changed)
        ttk.Label(ai, text='API Key:').grid(row=2, column=0, sticky=tk.E, padx=(0, 8), pady=3)
        self.api_key_var = tk.StringVar(value='')
        self.api_key_entry = ttk.Entry(ai, textvariable=self.api_key_var, show='*', width=48)
        self.api_key_entry.grid(row=2, column=1, sticky='ew', pady=3)
        self.api_key_hint = ttk.Label(ai, text=f'Windows 凭据库：{masked_api_key(self.ai_settings["api_key"])}；留空不会覆盖')
        self.api_key_hint.grid(row=3, column=1, sticky='w')
        ttk.Label(ai, text='模型:').grid(row=4, column=0, sticky=tk.E, padx=(0, 8), pady=3)
        self.model_var = tk.StringVar(value=self.ai_settings['model'])
        self.model_combo = ttk.Combobox(ai, textvariable=self.model_var, width=35)
        self.model_combo.grid(row=4, column=1, sticky='w', pady=3)
        ttk.Label(ai, text='API 地址:').grid(row=5, column=0, sticky=tk.E, padx=(0, 8), pady=3)
        self.base_url_var = tk.StringVar(value=self.ai_settings['base_url'])
        self.base_url_entry = ttk.Entry(ai, textvariable=self.base_url_var, width=48)
        self.base_url_entry.grid(row=5, column=1, sticky='ew', pady=3)
        ai_actions = ttk.Frame(ai)
        ai_actions.grid(row=6, column=1, sticky='w', pady=(8, 0))
        ttk.Button(ai_actions, text='测试连接', command=self.on_test_connection).pack(side=tk.LEFT)
        ttk.Button(ai_actions, text='替换凭据', command=self.on_replace_key).pack(side=tk.LEFT, padx=(6, 0))
        ttk.Button(ai_actions, text='清除凭据', command=self.on_clear_key, style='Danger.TButton').pack(side=tk.LEFT, padx=(6, 0))
        ttk.Label(ai, text='仅在本地识别不充分时调用；识别文本可能发送至所选外部服务。', foreground='#9A5B00').grid(row=7, column=0, columnspan=2, sticky='w', pady=(8, 0))
        self.apply_provider_preset(self.ai_settings['provider'], preserve_values=True)

        runtime = ttk.LabelFrame(main, text='数据与导出', padding=12)
        self.search_anchors.update({'data': runtime, 'data.backup': runtime})
        runtime.grid(row=3, column=0, sticky='ew', pady=(0, 10))
        runtime.columnconfigure(1, weight=1)
        self.default_export_dir_var = tk.StringVar(value=self.app_settings['default_export_dir'])
        for row, (label, value) in enumerate((
            ('数据目录:', DATA_DIR), ('附件目录:', DEFAULT_UPLOAD_DIR), ('错误日志:', os.path.join(DATA_DIR, 'logs', 'startup-error.log')),
        )):
            ttk.Label(runtime, text=label).grid(row=row, column=0, sticky=tk.NE, padx=(0, 8), pady=3)
            ttk.Label(runtime, text=value, wraplength=650).grid(row=row, column=1, sticky='w', pady=3)
        ttk.Label(runtime, text='默认导出目录:').grid(row=3, column=0, sticky=tk.E, padx=(0, 8), pady=3)
        ttk.Entry(runtime, textvariable=self.default_export_dir_var, width=56).grid(row=3, column=1, sticky='ew', pady=3)
        ttk.Button(runtime, text='选择目录', command=self.choose_export_dir).grid(row=3, column=2, padx=(8, 0))
        self.window_close_action_var = tk.StringVar(
            value=CLOSE_ACTION_LABELS[self.app_settings['window_close_action']]
        )
        ttk.Label(runtime, text='关闭窗口时:').grid(row=4, column=0, sticky=tk.E, padx=(0, 8), pady=3)
        ttk.Combobox(
            runtime,
            textvariable=self.window_close_action_var,
            values=tuple(CLOSE_ACTION_VALUES),
            state='readonly',
            width=22,
        ).grid(row=4, column=1, sticky='w', pady=3)
        actions = ttk.Frame(runtime)
        actions.grid(row=5, column=1, sticky='w', pady=(8, 0))
        ttk.Button(actions, text='备份数据与附件', command=self.on_backup).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(actions, text='恢复备份', command=self.on_restore).pack(side=tk.LEFT)

        system = ttk.LabelFrame(main, text='系统信息', padding=12)
        self.search_anchors['system'] = system
        system.grid(row=4, column=0, sticky='ew', pady=(0, 10)); system.columnconfigure(1, weight=1)
        for row, (label, value) in enumerate((
            ('系统版本:', APP_VERSION), ('数据库:', DB_PATH), ('本机配置:', SETTINGS_PATH),
            ('运行环境:', f'Python {platform.python_version()} / {platform.system()} {platform.release()}'),
        )):
            ttk.Label(system, text=label).grid(row=row, column=0, sticky='ne', padx=(0, 8), pady=3)
            ttk.Label(system, text=value, wraplength=680).grid(row=row, column=1, sticky='w', pady=3)
        system_actions = ttk.Frame(system); system_actions.grid(row=4, column=1, sticky='w', pady=(8, 0))
        ttk.Button(system_actions, text='检查数据库完整性', command=self.on_integrity_check).pack(side=tk.LEFT)
        ttk.Button(system_actions, text='复制脱敏诊断摘要', command=self.on_copy_diagnostics).pack(side=tk.LEFT, padx=(6, 0))
        ttk.Label(system, text='备份包含数据库和受管附件，不包含 AI 凭据；恢复不会覆盖 Windows 凭据库。', foreground='#6C6C70').grid(row=5, column=0, columnspan=2, sticky='w', pady=(8, 0))

    def locate_search_entry(self, entry, _query=''):
        """Return the registered frame so the parent viewport can scroll to it."""
        target = self.search_anchors.get(str(entry.get('target_id') or ''))
        if target is not None:
            target.configure(style='SearchTarget.TLabelframe')
            self.parent.after(1500, lambda widget=target: self._clear_search_target(widget))
        return target

    @staticmethod
    def _clear_search_target(widget):
        if widget.winfo_exists():
            widget.configure(style='TLabelframe')

    @staticmethod
    def provider_display(provider):
        return f'{provider} | {PROVIDER_PRESETS[provider]["label"]}'

    def selected_provider(self):
        return self.provider_combo.get().split(' | ', 1)[0]

    def apply_provider_preset(self, provider, preserve_values=False):
        preset = PROVIDER_PRESETS[provider]
        if not preserve_values:
            self.model_var.set(preset['default_model'])
            self.base_url_var.set(preset['base_url'])
        self.model_combo.configure(values=preset['models'])
        self.base_url_entry.configure(state='normal' if provider == 'custom' else 'readonly')

    def on_provider_changed(self, _event=None):
        provider = self.selected_provider()
        self.ai_settings['provider'] = provider
        self.api_key_var.set('')
        try:
            stored = read_api_key(provider)
        except CredentialStoreError:
            stored = ''
        self.api_key_hint.configure(text=f'Windows 凭据库：{masked_api_key(stored)}；留空不会覆盖')
        self.apply_provider_preset(provider)

    def choose_export_dir(self):
        chosen = filedialog.askdirectory(parent=self.parent, title='选择默认导出目录')
        if chosen:
            self.default_export_dir_var.set(chosen)

    def build_number_settings(self):
        settings = dict(self.app_settings)
        settings['contract_number_mode'] = self.number_mode_var.get()
        for key, var in self.number_flags.items():
            settings[f'contract_number_use_{key}'] = var.get()
        settings['contract_number_custom1'] = self.custom_vars['custom1'].get()
        settings['contract_number_custom2'] = self.custom_vars['custom2'].get()
        settings['contract_number_preserve_deleted'] = self.preserve_deleted_var.get()
        settings['cost_category_codes'] = {name: var.get() for name, var in self.cost_code_vars.items()}
        return validate_number_settings(settings)

    def update_number_example(self):
        if not hasattr(self, 'number_example_var'):
            return
        try:
            settings = self.build_number_settings()
            parts = []
            if settings['contract_number_use_project']: parts.append('XM')
            if settings['contract_number_use_period']: parts.append('FQ')
            if settings['contract_number_use_cost']: parts.append(settings['cost_category_codes']['建安成本'])
            if settings['contract_number_use_custom1']: parts.append(settings['contract_number_custom1'])
            if settings['contract_number_use_custom2']: parts.append(settings['contract_number_custom2'])
            self.number_example_var.set(compose_number('-'.join(parts), 1, settings['contract_number_use_sequence']))
        except ValueError as exc:
            self.number_example_var.set(str(exc))

    def build_ai_settings(self):
        provider = self.selected_provider()
        api_key = self.api_key_var.get().strip()
        if not api_key:
            try:
                api_key = read_api_key(provider)
            except CredentialStoreError:
                api_key = ''
        return {
            'enabled': self.ai_enabled_var.get(), 'provider': provider, 'api_key': api_key,
            'model': self.model_var.get().strip(),
            'base_url': self.base_url_var.get().strip(),
        }

    def on_save(self):
        ai_settings = self.build_ai_settings()
        if ai_settings['enabled'] and not ai_settings['api_key']:
            messagebox.showwarning('提示', '启用 AI 复核前请填写 API Key', parent=self.parent)
            return
        if ai_settings['enabled'] and (not ai_settings['model'] or not ai_settings['base_url'].startswith(('http://', 'https://'))):
            messagebox.showwarning('提示', '请填写有效的模型名称和 API 地址', parent=self.parent)
            return
        try:
            number_settings = self.build_number_settings()
        except ValueError as exc:
            messagebox.showwarning('合同编码设置', str(exc), parent=self.parent)
            return
        rule_keys = (
            'contract_number_use_project', 'contract_number_use_period', 'contract_number_use_cost',
            'contract_number_use_custom1', 'contract_number_use_custom2', 'contract_number_use_sequence',
            'contract_number_custom1', 'contract_number_custom2', 'cost_category_codes',
        )
        rule_changed = any(number_settings.get(key) != self.app_settings.get(key) for key in rule_keys)
        affected = system_contract_count(db.connect()) if rule_changed else 0
        if affected and not messagebox.askyesno(
            '确认更新合同编号规则',
            f'新规则将更新 {affected} 份系统生成合同及其相关补充合同编号。\n'
            '手动或识别填写的合同编号不会变化。此操作会影响搜索、导出和外部引用，建议先备份。\n\n是否继续？',
            parent=self.parent, icon='warning',
        ):
            return
        if affected:
            conn = db.connect()
            try:
                conn.execute('BEGIN')
                renumber_system_contracts(conn, number_settings)
                conn.commit()
            except Exception as exc:
                conn.rollback()
                messagebox.showerror('规则更新失败', str(exc), parent=self.parent)
                return
        save_app_settings({
            'contract_recognition_enabled': self.recognition_enabled_var.get(),
            'warn_low_confidence': self.warn_low_confidence_var.get(),
            'require_manual_ocr_review': self.manual_review_var.get(),
            'default_export_dir': self.default_export_dir_var.get(),
            'window_close_action': CLOSE_ACTION_VALUES[self.window_close_action_var.get()],
            'compact_display': False,
            **number_settings,
        })
        save_ai_review_settings(ai_settings)
        self.app_settings = load_app_settings()
        self.api_key_var.set('')
        self.api_key_hint.configure(text=f'Windows 凭据库：{masked_api_key(ai_settings["api_key"])}；留空不会覆盖')
        messagebox.showinfo('设置已保存', '设置已保存，将应用于后续识别和导出操作。', parent=self.parent)

    def on_reset(self):
        if not messagebox.askyesno('恢复默认设置', '是否恢复本页的非敏感设置？AI API Key 不会被清除。', parent=self.parent):
            return
        defaults = reset_app_settings()
        self.recognition_enabled_var.set(defaults['contract_recognition_enabled'])
        self.warn_low_confidence_var.set(defaults['warn_low_confidence'])
        self.manual_review_var.set(defaults['require_manual_ocr_review'])
        self.default_export_dir_var.set(defaults['default_export_dir'])
        self.window_close_action_var.set(CLOSE_ACTION_LABELS[defaults['window_close_action']])
        self.app_settings = defaults
        self.number_mode_var.set(defaults['contract_number_mode'])
        for key, var in self.number_flags.items(): var.set(defaults[f'contract_number_use_{key}'])
        for key, var in self.custom_vars.items(): var.set(defaults[f'contract_number_{key}'])
        for name, var in self.cost_code_vars.items(): var.set(defaults['cost_category_codes'][name])
        self.preserve_deleted_var.set(defaults['contract_number_preserve_deleted'])

    def on_test_connection(self):
        settings = self.build_ai_settings()
        if not settings['api_key'] or not settings['model'] or not settings['base_url'].startswith(('http://', 'https://')):
            messagebox.showwarning('提示', '测试连接前请填写 API Key、模型名称和有效 API 地址', parent=self.parent)
            return
        try:
            model = test_ai_review_connection(settings)
        except Exception as exc:
            messagebox.showerror('测试失败', str(exc), parent=self.parent)
            return
        messagebox.showinfo('测试成功', f'已连接模型：{model}', parent=self.parent)

    def on_replace_key(self):
        if not self.api_key_var.get().strip():
            messagebox.showwarning('提示', '请先在 API Key 输入框填写新凭据。', parent=self.parent); return
        self.on_save()

    def on_clear_key(self):
        provider = self.selected_provider()
        if not messagebox.askyesno('清除凭据', f'确定清除 {PROVIDER_PRESETS[provider]["label"]} 的 API Key？', parent=self.parent): return
        try:
            delete_api_key(provider)
        except CredentialStoreError as exc:
            messagebox.showerror('清除失败', str(exc), parent=self.parent); return
        self.api_key_var.set(''); self.ai_enabled_var.set(False)
        settings = self.build_ai_settings(); settings['enabled'] = False; settings['api_key'] = ''
        save_ai_review_settings(settings)
        self.api_key_hint.configure(text='Windows 凭据库：未配置；留空不会覆盖')
        messagebox.showinfo('凭据已清除', 'AI 复核已关闭。', parent=self.parent)

    def on_integrity_check(self):
        try: results = check_database_integrity(DB_PATH)
        except Exception as exc: messagebox.showerror('检查失败', str(exc), parent=self.parent); return
        if results == ['ok']: messagebox.showinfo('检查完成', '数据库完整性正常。', parent=self.parent)
        else: messagebox.showwarning('发现问题', '\n'.join(results[:10]), parent=self.parent)

    def on_copy_diagnostics(self):
        summary = '\n'.join((
            f'本地成本台账系统{APP_VERSION} 诊断摘要', f'Python: {platform.python_version()}',
            f'系统: {platform.system()} {platform.release()}', f'数据库: {DB_PATH}',
            f'附件目录: {DEFAULT_UPLOAD_DIR}', f'AI服务商: {self.selected_provider()}',
            f'AI凭据: {masked_api_key(self.build_ai_settings().get("api_key"))}',
        ))
        self.parent.clipboard_clear(); self.parent.clipboard_append(summary)
        messagebox.showinfo('已复制', '脱敏诊断摘要已复制，不包含 API Key。', parent=self.parent)

    def on_backup(self):
        root = filedialog.askdirectory(parent=self.parent, title='选择备份保存位置')
        if not root:
            return
        try:
            db.connect().commit()
            backup_dir = create_backup(root, DB_PATH, DEFAULT_UPLOAD_DIR)
        except Exception as exc:
            messagebox.showerror('备份失败', str(exc), parent=self.parent)
            return
        messagebox.showinfo('备份完成', f'数据库和附件已备份到：\n{backup_dir}', parent=self.parent)

    def on_restore(self):
        backup_dir = filedialog.askdirectory(parent=self.parent, title='选择要恢复的备份目录')
        if not backup_dir:
            return
        try:
            database_path = validate_backup(backup_dir)
        except ValueError as exc:
            messagebox.showwarning('无法恢复', str(exc), parent=self.parent)
            return
        if not messagebox.askyesno('确认恢复', '恢复会覆盖当前数据库和受管附件。系统会先创建当前数据备份，是否继续？', parent=self.parent, icon='warning'):
            return
        try:
            safety_root = os.path.join(DATA_DIR, 'backups')
            os.makedirs(safety_root, exist_ok=True)
            db.connect().commit()
            create_backup(safety_root, DB_PATH, DEFAULT_UPLOAD_DIR)
            db.close()
            shutil.copy2(database_path, DB_PATH)
            source_files = os.path.join(backup_dir, 'files')
            if os.path.isdir(source_files):
                if os.path.isdir(DEFAULT_UPLOAD_DIR):
                    shutil.rmtree(DEFAULT_UPLOAD_DIR)
                shutil.copytree(source_files, DEFAULT_UPLOAD_DIR)
            db.connect()
        except Exception as exc:
            messagebox.showerror('恢复失败', f'恢复未完成：{exc}', parent=self.parent)
            return
        messagebox.showinfo('恢复完成', '数据已恢复。请重新启动软件后继续使用；AI 凭据未被覆盖。', parent=self.parent)
