import unittest
from unittest.mock import patch

from src.views import dashboard_html
from src.views.dashboard_html import build_dashboard_html, format_money


class DashboardHtmlTest(unittest.TestCase):
    def dashboard_data(self):
        return {
            'metrics': {
                'contract_count': 3,
                'settled_contract_count': 1,
                'contract_amount_origin': 100_000_000,
                'contract_amount_dynamic': 120_000_000,
                'change_amount': -50_000,
                'settlement_amount': 60_000_000,
                'output_amount_confirmed': 40_000_000,
                'paid_amount': 30_000_000,
            },
            'performance_distribution': [
                {'label': '履行中<script>', 'count': 2},
                {'label': '履约结束', 'count': 1},
            ],
            'settlement_distribution': [
                {'label': '未结算', 'count': 2},
                {'label': '已结算', 'count': 1},
            ],
            'progress': [
                {'key': 'settlement_amount', 'label': '结算金额', 'ratio': 0.5},
                {'key': 'output_amount_confirmed', 'label': '确认产值', 'ratio': 1 / 3},
                {'key': 'paid_amount', 'label': '已付款', 'ratio': 0.25},
            ],
            'amount_comparison': [
                {'key': 'contract_amount_origin', 'label': '原始合同额', 'amount': 100_000_000},
                {'key': 'contract_amount_dynamic', 'label': '动态合同额', 'amount': 120_000_000},
                {'key': 'output_amount_confirmed', 'label': '确认产值', 'amount': 40_000_000},
                {'key': 'paid_amount', 'label': '已付款金额', 'amount': 30_000_000},
            ],
        }

    def test_html_contains_metrics_and_all_charts(self):
        html = build_dashboard_html(self.dashboard_data())
        for text in (
            '变更签证金额', '¥-5.00万', '履约状态分布', '结算状态分布',
            '变更签证金额占比', '合同产值付款对比', '原始合同额', '动态合同额',
            '确认产值', '已付款金额', '¥1.20亿',
        ):
            self.assertIn(text, html)

        self.assertEqual(html.count('class="metric-card"'), 9)
        self.assertEqual(html.count('class="panel"'), 4)
        self.assertIn('核心数据', html)
        self.assertIn('>3份</div>', html)
        self.assertIn('>1份</div>', html)
        self.assertEqual(html.count('>3</strong>　份合同</div>'), 2)
        self.assertIn('状态与进度', html)
        self.assertIn('合同产值付款对比', html)
        self.assertIn('>-0.04%</strong>　变更签证金额占比', html)
        self.assertIn('alt="变更签证金额占比"', html)
        self.assertNotIn('付款完成度', html)

    def test_html_uses_tkinterweb_safe_raster_charts(self):
        html = build_dashboard_html(self.dashboard_data())
        self.assertEqual(html.count('data:image/png;base64,'), 4)
        self.assertIn('<img width="195" height="155"', html)
        self.assertIn('<img width="210" height="124"', html)
        self.assertIn('<img width="760" height="215"', html)
        self.assertIn('.amount-legend { width:760px; margin:2px auto 0 auto;', html)
        self.assertNotIn('<svg', html)
        self.assertNotIn('display:flex', html)
        self.assertNotIn('display:grid', html)

    def test_chart_text_and_progress_bars_are_enlarged(self):
        html = build_dashboard_html(self.dashboard_data())
        self.assertIn('.panel-title { color:', html)
        self.assertIn('font-size:17px', html)
        self.assertIn('.chart-total strong { color:', html)
        self.assertIn('font-size:23px', html)
        self.assertIn('.bar-track { background:', html)
        self.assertIn('height:11px', html)
        self.assertIn('.amount-legend td { text-align:center;', html)

    def test_donut_charts_use_table_legends_with_matching_series_colors(self):
        html = build_dashboard_html(self.dashboard_data())
        self.assertEqual(html.count('<table class="donut-layout">'), 2)
        self.assertEqual(html.count('<table class="donut-legend">'), 2)
        self.assertIn('.donut-layout { border-spacing:0; width:auto; margin:0 auto;', html)
        self.assertIn('.donut-value { color:', html)
        self.assertIn('text-align:left !important;', html)
        self.assertIn('class="donut-color" bgcolor="#2780E3"', html)
        self.assertIn('class="donut-color" bgcolor="#3FB618"', html)
        self.assertIn('履行中&lt;script&gt;</td><td class="donut-value">2 · 67%</td>', html)
        self.assertIn('已结算</td><td class="donut-value">1 · 33%</td>', html)

    def test_amount_values_are_rendered_in_the_png_and_labels_remain_below(self):
        with patch('src.views.dashboard_html._amount_png', return_value='data:image/png;base64,test') as renderer:
            html = build_dashboard_html(self.dashboard_data())

        self.assertNotIn('amount-values', html)
        self.assertIn('<table class="amount-legend">', html)
        self.assertLess(html.index('alt="合同产值付款对比"'), html.index('<table class="amount-legend">'))
        self.assertEqual(
            renderer.call_args.args[1],
            ['¥1.00亿', '¥1.20亿', '¥4,000.00万', '¥3,000.00万'],
        )

    def test_amount_labels_use_an_emphasized_chart_font(self):
        self.assertEqual(dashboard_html._amount_chart_font(18).size, 18)

    def test_business_theme_and_negative_amount_styling(self):
        html = build_dashboard_html(self.dashboard_data())
        self.assertIn('#2780E3', html)
        self.assertIn('#FF7518', html)
        self.assertIn('#FF0039', html)
        self.assertIn('.metric-value.count-value { font-size:30px;', html)
        self.assertIn('.metric-value.money-value { font-size:28px;', html)
        self.assertIn('metric-value money-value negative', html)
        self.assertIn('style="color:#2780E3">¥1.00亿</div>', html)
        self.assertIn('style="color:#FF0039">¥-5.00万</div>', html)
        self.assertIn('履行中&lt;script&gt;</td><td class="donut-value">2 · 67%</td>', html)

    def test_custom_palette_is_applied_without_changing_the_data_contract(self):
        html = build_dashboard_html(
            self.dashboard_data(),
            palette={
                'primary': '#123456',
                'danger': '#654321',
                'light': '#ABCDEF',
            },
        )
        self.assertIn('background:#ABCDEF', html)
        self.assertIn('background:#123456', html)
        self.assertIn('color:#654321', html)
        self.assertEqual(html.count('data:image/png;base64,'), 4)

    def test_html_escapes_labels(self):
        html = build_dashboard_html(self.dashboard_data())
        self.assertNotIn('履行中<script>', html)
        self.assertIn('履行中&lt;script&gt;', html)

    def test_zero_and_empty_data_are_safe(self):
        data = self.dashboard_data()
        data['metrics'] = {key: 0 for key in data['metrics']}
        data['performance_distribution'] = []
        data['settlement_distribution'] = []
        data['progress'] = []
        data['amount_comparison'] = [
            {'key': 'contract_amount_origin', 'label': '原始合同额', 'amount': 0},
        ]
        html = build_dashboard_html(data)
        self.assertIn('暂无数据', html)
        self.assertIn('暂无金额数据', html)
        self.assertEqual(format_money(0), '¥0.00')


if __name__ == '__main__':
    unittest.main()
