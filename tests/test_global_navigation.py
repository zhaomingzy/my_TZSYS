import unittest

from src.services.global_navigation import (
    build_navigation_suggestions,
    navigation_sources_for_view,
)
from src.views.help_view import HELP_TOPICS, get_help_search_entries
from src.views.settings_view import get_settings_search_entries


class GlobalNavigationTests(unittest.TestCase):
    def setUp(self):
        self.project_rows = [
            {'project_id': 7, 'project_name': '星河花园', 'id': 12, 'period_name': '一期', 'period_code': 'XH-01'},
        ]
        self.entries = get_help_search_entries() + get_settings_search_entries()

    def test_project_period_result_is_preserved(self):
        results = build_navigation_suggestions('星河', self.project_rows, self.entries)
        self.assertTrue(any(item['kind'] == 'project' for item in results))

    def test_help_section_result_carries_stable_target(self):
        results = build_navigation_suggestions('动态金额', self.project_rows, self.entries)
        result = next(item for item in results if item['kind'] == 'help')
        self.assertTrue(result['target_id'].startswith('help.topic.'))
        self.assertEqual(result['search_text'], '动态金额')

    def test_settings_item_result_carries_stable_target(self):
        results = build_navigation_suggestions('备份', self.project_rows, self.entries)
        result = next(item for item in results if item['target_id'] == 'data.backup')
        self.assertEqual(result['kind'], 'settings')

    def test_empty_keyword_has_no_navigation_results(self):
        self.assertEqual(build_navigation_suggestions('', self.project_rows, self.entries), [])

    def test_overview_and_feature_highlights_precede_business_rules(self):
        self.assertEqual(HELP_TOPICS[0]['title'], '系统介绍概览')
        self.assertEqual(HELP_TOPICS[1]['title'], '首次使用')
        self.assertEqual(HELP_TOPICS[2]['title'], '系统功能亮点')
        self.assertEqual(HELP_TOPICS[3]['category'], '核心业务规则')
        self.assertNotIn('page', HELP_TOPICS[0])
        self.assertNotIn('page', HELP_TOPICS[2])

    def test_feature_highlights_are_searchable_by_key_capabilities(self):
        entries = get_help_search_entries()
        for keyword in ('全局搜索', '扫描识别', 'AI', '跨期', '导出附件', '看板', '备份'):
            results = build_navigation_suggestions(keyword, (), entries)
            self.assertTrue(
                any(item['kind'] == 'help' and '系统功能亮点' in item['label'] for item in results),
                keyword,
            )

    def test_system_overview_is_searchable_by_new_user_questions(self):
        entries = get_help_search_entries()
        for keyword in ('系统是干什么的', '用途', '合同管理', '适用人员', '主要输出'):
            results = build_navigation_suggestions(keyword, (), entries)
            self.assertTrue(
                any(item['kind'] == 'help' and '系统介绍概览' in item['label'] for item in results),
                keyword,
            )

    def test_navigation_sources_are_scoped_to_the_active_view(self):
        help_entries = get_help_search_entries()
        settings_entries = get_settings_search_entries()

        dashboard_rows, dashboard_entries = navigation_sources_for_view(
            'dashboard', self.project_rows, help_entries, settings_entries,
        )
        help_rows, scoped_help_entries = navigation_sources_for_view(
            'help', self.project_rows, help_entries, settings_entries,
        )
        settings_rows, scoped_settings_entries = navigation_sources_for_view(
            'settings', self.project_rows, help_entries, settings_entries,
        )
        ledger_rows, ledger_entries = navigation_sources_for_view(
            'contract', self.project_rows, help_entries, settings_entries,
        )

        self.assertEqual(dashboard_rows, self.project_rows)
        self.assertEqual(dashboard_entries, ())
        self.assertEqual(help_rows, ())
        self.assertEqual(scoped_help_entries, help_entries)
        self.assertEqual(settings_rows, ())
        self.assertEqual(scoped_settings_entries, settings_entries)
        self.assertEqual(ledger_rows, ())
        self.assertEqual(ledger_entries, ())


if __name__ == '__main__':
    unittest.main()
