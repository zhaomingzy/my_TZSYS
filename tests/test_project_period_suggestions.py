import unittest

from src.views.project_period_suggestions import (
    find_project_period_suggestions,
    move_suggestion_index,
)


class ProjectPeriodSuggestionTest(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {'project_period_id': 1, 'project_name': '项目甲', 'period_name': '一期', 'project_period_code': 'A-1', 'is_virtual_cross_period': 0},
            {'project_period_id': 2, 'project_name': '项目甲', 'period_name': '二期', 'project_period_code': 'A-2', 'is_virtual_cross_period': 0},
            {'project_period_id': 3, 'project_name': '项目乙', 'period_name': '跨期', 'project_period_code': 'B-CROSS', 'is_virtual_cross_period': 1},
        ]

    def test_matches_projects_and_periods_without_duplicates(self):
        suggestions = find_project_period_suggestions(self.rows, '项目甲')

        self.assertEqual([item['label'] for item in suggestions], [
            '项目：项目甲',
            '分期：项目甲 / 一期 [A-1]',
            '分期：项目甲 / 二期 [A-2]',
        ])
        self.assertEqual(suggestions[2]['search_text'], '项目甲 / 二期')
        self.assertEqual(suggestions[2]['period_name'], '二期')

    def test_virtual_cross_period_keeps_project_but_hides_virtual_phase(self):
        suggestions = find_project_period_suggestions(self.rows, '项目乙')

        self.assertEqual([item['label'] for item in suggestions], ['项目：项目乙'])

    def test_empty_keyword_returns_no_popup_rows(self):
        self.assertEqual(find_project_period_suggestions(self.rows, '  '), [])

    def test_keyboard_navigation_clamps_at_first_and_last_suggestion(self):
        self.assertEqual(move_suggestion_index(None, 1, 3), 0)
        self.assertEqual(move_suggestion_index(0, -1, 3), 0)
        self.assertEqual(move_suggestion_index(1, 1, 3), 2)
        self.assertEqual(move_suggestion_index(2, 1, 3), 2)
        self.assertIsNone(move_suggestion_index(None, 1, 0))


if __name__ == '__main__':
    unittest.main()
