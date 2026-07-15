import os
import sys
import unittest


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from src.views.live_search import SEARCH_MATCH_TAG, highlight_treeview_matches, row_matches_keyword


class FakeTreeview:
    def __init__(self, rows):
        self.rows = {item_id: {'values': values, 'tags': tuple(tags)} for item_id, values, tags in rows}
        self.tag_styles = {}
        self.seen_item = None

    def tag_configure(self, tag, **kwargs):
        self.tag_styles[tag] = kwargs

    def get_children(self):
        return tuple(self.rows)

    def item(self, item_id, **kwargs):
        if kwargs:
            self.rows[item_id].update(kwargs)
        return dict(self.rows[item_id])

    def see(self, item_id):
        self.seen_item = item_id


class LiveSearchTest(unittest.TestCase):
    def setUp(self):
        self.tree = FakeTreeview((
            ('one', ('HT-001', '示范合同', '项目甲'), ('pending_ocr_review',)),
            ('two', ('HT-002', '普通合同', '项目乙'), ('near_limit',)),
            ('three', ('HT-003', '示范补充协议', '项目甲'), ()),
        ))

    def test_row_match_is_case_insensitive(self):
        self.assertTrue(row_matches_keyword(('Alpha Project',), 'project'))
        self.assertFalse(row_matches_keyword(('Alpha Project',), 'beta'))

    def test_highlight_adds_and_clears_only_search_tag(self):
        matches = highlight_treeview_matches(self.tree, '示范')
        self.assertEqual(matches, ['one', 'three'])
        self.assertEqual(self.tree.seen_item, 'one')
        self.assertIn(SEARCH_MATCH_TAG, self.tree.rows['one']['tags'])
        self.assertIn('pending_ocr_review', self.tree.rows['one']['tags'])
        self.assertNotIn(SEARCH_MATCH_TAG, self.tree.rows['two']['tags'])
        self.assertIn('near_limit', self.tree.rows['two']['tags'])

        matches = highlight_treeview_matches(self.tree, '')
        self.assertEqual(matches, [])
        self.assertNotIn(SEARCH_MATCH_TAG, self.tree.rows['one']['tags'])
        self.assertIn('pending_ocr_review', self.tree.rows['one']['tags'])
