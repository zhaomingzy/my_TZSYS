"""High-DPI native dashboard renderer for the Tkinter desktop client.

The legacy Tkhtml renderer cannot reliably draw rounded corners or anti-aliased
vectors.  This module draws one high-density Pillow surface and exposes the
business click targets back to Tkinter through a normal Canvas.
"""

from __future__ import annotations

import tkinter as tk
from dataclasses import dataclass
from math import pi

from PIL import Image, ImageDraw, ImageFont, ImageTk

from src.views.dashboard_html import format_money


BASE_WIDTH = 1320
SCALE = 2
BACKGROUND = '#F4F7FB'


@dataclass(frozen=True)
class DashboardHotspot:
    key: str
    bounds: tuple[int, int, int, int]


def _font(size, bold=False):
    names = ('msyhbd.ttc', 'msyh.ttc') if bold else ('msyh.ttc', 'msyhbd.ttc')
    for name in names:
        try:
            return ImageFont.truetype(rf'C:\Windows\Fonts\{name}', size * SCALE)
        except OSError:
            continue
    return ImageFont.load_default()


def _rgb(hex_value):
    value = str(hex_value).lstrip('#')
    return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))


def _draw_text(draw, xy, text, font, fill, *, anchor='la'):
    draw.text((xy[0] * SCALE, xy[1] * SCALE), str(text), font=font, fill=fill, anchor=anchor)


def _rounded(draw, bounds, radius, fill, outline=None, width=1):
    bounds = tuple(value * SCALE for value in bounds)
    draw.rounded_rectangle(bounds, radius * SCALE, fill=fill, outline=outline, width=width * SCALE)


def _card(draw, bounds, accent, palette):
    left, top, right, bottom = bounds
    _rounded(draw, (left + 2, top + 3, right + 2, bottom + 3), 16, '#DDE5F0')
    _rounded(draw, bounds, 16, palette['bg'], outline='#E0E7F0')
    _rounded(draw, (left, top, right, top + 5), 16, accent)


def _ratio_text(value):
    return f'{value * 100:.1f}%'


def _legend_summary_text(count, ratio):
    """Return the compact count-and-ratio text used beside donut legends."""
    return f'{int(count)}份｜{_ratio_text(ratio)}'


def _draw_bar_amount(draw, centre_x, bar_top, amount, palette):
    """Draw a larger amount and a smaller Chinese unit just above a bar."""
    text = format_money(amount)
    unit = text[-1] if text.endswith(('亿', '万')) else ''
    main = text[:-1] if unit else text
    amount_font = _font(16, True)
    unit_font = _font(10, True)
    main_width = draw.textlength(main, font=amount_font) / SCALE
    unit_width = draw.textlength(unit, font=unit_font) / SCALE if unit else 0
    gap = 3 if unit else 0
    left = centre_x - (main_width + gap + unit_width) / 2
    baseline = bar_top - 7
    _draw_text(draw, (left, baseline), main, amount_font, _rgb(palette['dark']), anchor='ls')
    if unit:
        _draw_text(draw, (left + main_width + gap, baseline), unit, unit_font, _rgb(palette['secondary']), anchor='ls')


def build_dashboard_image(data, palette=None, width=BASE_WIDTH):
    """Return an anti-aliased dashboard image and its logical click regions."""
    palette = dict(palette or {})
    palette.setdefault('primary', '#2F80ED')
    palette.setdefault('success', '#27AE60')
    palette.setdefault('info', '#8E5AC7')
    palette.setdefault('warning', '#F2994A')
    palette.setdefault('danger', '#E85D75')
    palette.setdefault('dark', '#1D2939')
    palette.setdefault('secondary', '#667085')
    palette.setdefault('bg', '#FFFFFF')
    width = max(980, int(width))
    # Keep enough room for the full comparison card.  The card used to extend
    # below the bitmap and was silently clipped by the canvas image.
    height = 1010
    image = Image.new('RGB', (width * SCALE, height * SCALE), BACKGROUND)
    draw = ImageDraw.Draw(image)
    hotspots = []
    margin = 18
    content_width = width - margin * 2
    title_font = _font(18, True)
    subtitle_font = _font(10)
    label_font = _font(11)
    value_font = _font(25, True)
    large_font = _font(22, True)
    small_bold = _font(11, True)
    small_font = _font(10)

    _draw_text(draw, (margin, 16), '核心数据', title_font, _rgb(palette['dark']))
    _draw_text(draw, (margin, 40), '当前筛选范围内的合同规模与资金执行概览', subtitle_font, _rgb(palette['secondary']))

    metric_defs = (
        ('contract_count', '合同数量', False, palette['dark']),
        ('settled_contract_count', '已结算合同数量', False, palette['success']),
        ('contract_amount_origin', '签约金额', True, palette['primary']),
        ('contract_amount_cost_included', '纳入成本金额', True, palette['success']),
        ('contract_amount_dynamic', '动态合同金额', True, palette['warning']),
        ('change_amount', '变更签证金额', True, palette['info']),
        ('settlement_amount', '结算金额', True, palette['primary']),
        ('output_amount_confirmed', '确认产值', True, palette['success']),
        ('paid_amount', '已付款金额', True, palette['warning']),
    )
    metrics = data.get('metrics') or {}
    metric_columns = 5
    gap = 10
    card_width = (content_width - gap * (metric_columns - 1)) // metric_columns
    card_height = 88
    for index, (key, label, money, color) in enumerate(metric_defs):
        row, column = divmod(index, metric_columns)
        left = margin + column * (card_width + gap)
        top = 58 + row * (card_height + gap)
        bounds = (left, top, left + card_width, top + card_height)
        _card(draw, bounds, color, palette)
        _draw_text(draw, (left + 14, top + 18), label, label_font, _rgb(palette['secondary']))
        raw = float(metrics.get(key, 0) or 0)
        value = format_money(raw) if money else f'{int(raw)}份'
        value_color = palette['danger'] if money and raw < 0 else color
        _draw_text(draw, (left + 14, top + 56), value, value_font, _rgb(value_color), anchor='lm')
        hotspots.append(DashboardHotspot(key, bounds))

    section_top = 258
    _draw_text(draw, (margin, section_top), '状态与进度', title_font, _rgb(palette['dark']))
    _draw_text(draw, (margin, section_top + 24), '履约、结算及付款执行情况', subtitle_font, _rgb(palette['secondary']))
    panel_top, panel_bottom = section_top + 43, 700
    panel_gap = 12
    panel_width = (content_width - panel_gap * 2) // 3
    series = (palette['primary'], palette['success'], palette['warning'], palette['info'], palette['danger'])

    def draw_donut_panel(left, title, subtitle, rows, key_prefix):
        bounds = (left, panel_top, left + panel_width, panel_bottom)
        hotspots.append(DashboardHotspot(key_prefix, bounds))
        _card(draw, bounds, palette['primary'], palette)
        _draw_text(draw, (left + 16, panel_top + 22), title, _font(17, True), _rgb(palette['dark']))
        _draw_text(draw, (left + 16, panel_top + 49), subtitle, _font(13), _rgb(palette['secondary']))
        total = sum(max(float(row.get('count', 0) or 0), 0) for row in rows)
        # Keep the ring and its legend as one compact group centred within a
        # responsive panel, rather than leaving a large blank area on wide
        # monitors.
        group_width = min(430, panel_width - 12)
        group_left = left + max(6, (panel_width - group_width) // 2)
        radius = min(80, max(60, (group_width - 175) // 2))
        ring = 24
        centre = (group_left + radius + 8, panel_top + 174)
        if total:
            start = -90
            for index, row in enumerate(rows):
                count = max(float(row.get('count', 0) or 0), 0)
                extent = 360 * count / total
                draw.arc(
                    ((centre[0] - radius) * SCALE, (centre[1] - radius) * SCALE,
                     (centre[0] + radius) * SCALE, (centre[1] + radius) * SCALE),
                    start=start, end=start + extent, fill=_rgb(series[index % len(series)]), width=ring * SCALE,
                )
                start += extent
            _draw_text(draw, centre, str(int(total)), _font(35, True), _rgb(palette['dark']), anchor='mm')
            _draw_text(draw, (centre[0], centre[1] + 39), '份合同', _font(14), _rgb(palette['secondary']), anchor='ma')
        else:
            _draw_text(draw, centre, '暂无数据', small_font, _rgb(palette['secondary']), anchor='mm')
        legend_left = group_left + radius * 2 + 20
        legend_label_font = _font(14)
        legend_summary_font = _font(14, True)
        for index, row in enumerate(rows):
            count = max(float(row.get('count', 0) or 0), 0)
            item_top = panel_top + 104 + index * 36
            color = series[index % len(series)]
            _rounded(draw, (legend_left, item_top, legend_left + 18, item_top + 18), 6, color)
            label = row.get('label') or ''
            label_left = legend_left + 28
            _draw_text(draw, (label_left, item_top + 9), label, legend_label_font, _rgb(palette['dark']), anchor='lm')
            ratio = count / total if total else 0
            summary = _legend_summary_text(count, ratio)
            label_width = draw.textlength(label, font=legend_label_font) / SCALE
            summary_width = draw.textlength(summary, font=legend_summary_font) / SCALE
            summary_left = label_left + label_width + 10
            # Keep the value close to its legend label, while preventing it
            # from extending past the compact legend group on narrow panels.
            summary_left = min(summary_left, group_left + group_width - 4 - summary_width)
            _draw_text(draw, (summary_left, item_top + 9), summary, legend_summary_font, _rgb(palette['secondary']), anchor='lm')
            value = row.get('value')
            if value is not None:
                hotspots.append(DashboardHotspot(f'{key_prefix}:{value}', (legend_left, item_top - 4, group_left + group_width, item_top + 23)))

    draw_donut_panel(margin, '履约状态分布', '合同履约阶段构成', data.get('performance_distribution') or [], 'performance_status')
    draw_donut_panel(margin + panel_width + panel_gap, '结算状态分布', '合同结算进度构成', data.get('settlement_distribution') or [], 'settlement_status')

    progress_left = margin + (panel_width + panel_gap) * 2
    progress_bounds = (progress_left, panel_top, progress_left + panel_width, panel_bottom)
    _card(draw, progress_bounds, palette['info'], palette)
    _draw_text(draw, (progress_left + 16, panel_top + 22), '金额执行进度', _font(17, True), _rgb(palette['dark']))
    _draw_text(draw, (progress_left + 16, panel_top + 49), '以动态合同金额为基准', _font(13), _rgb(palette['secondary']))
    dynamic = float(metrics.get('contract_amount_dynamic', 0) or 0)
    change = float(metrics.get('change_amount', 0) or 0)
    change_ratio = change / dynamic if dynamic else 0
    gauge_colour = palette['danger'] if change_ratio < 0 else palette['info']
    centre = (progress_left + panel_width // 2, panel_top + 166)
    box = ((centre[0] - 82) * SCALE, (centre[1] - 82) * SCALE, (centre[0] + 82) * SCALE, (centre[1] + 82) * SCALE)
    draw.arc(box, 180, 360, fill='#D9E1EB', width=24 * SCALE)
    draw.arc(box, 180, 180 + min(abs(change_ratio), 1) * 180, fill=_rgb(gauge_colour), width=24 * SCALE)
    _draw_text(draw, (centre[0], centre[1] - 12), f'{change_ratio * 100:.2f}%', _font(35, True), _rgb(palette['dark']), anchor='mm')
    _draw_text(draw, (centre[0], centre[1] + 30), '变更签证金额占比', _font(14), _rgb(palette['secondary']), anchor='ma')
    hotspots.append(DashboardHotspot('change_amount', (progress_left + 80, panel_top + 78, progress_left + panel_width - 80, panel_top + 220)))
    for index, row in enumerate(data.get('progress') or []):
        y = panel_top + 246 + index * 53
        ratio = min(max(float(row.get('ratio', 0) or 0), 0), 1)
        color = series[(index + 1) % len(series)]
        _draw_text(draw, (progress_left + 16, y), row.get('label') or '', _font(14, True), _rgb(palette['dark']))
        _draw_text(draw, (progress_left + panel_width - 16, y), _ratio_text(ratio), _font(14, True), _rgb(palette['secondary']), anchor='ra')
        _rounded(draw, (progress_left + 16, y + 22, progress_left + panel_width - 16, y + 42), 10, '#E5EAF1')
        _rounded(draw, (progress_left + 16, y + 22, progress_left + 16 + int((panel_width - 32) * ratio), y + 42), 10, color)
        hotspots.append(DashboardHotspot(str(row.get('key') or ''), (progress_left + 12, y - 5, progress_left + panel_width - 12, y + 46)))

    comparison_top = 730
    _draw_text(draw, (margin, comparison_top), '合同产值付款对比', title_font, _rgb(palette['dark']))
    _draw_text(draw, (margin, comparison_top + 23), '签约、纳入成本、动态合同、确认产值与已付款金额', subtitle_font, _rgb(palette['secondary']))
    comparison_bounds = (margin, comparison_top + 42, width - margin, 1000)
    _card(draw, comparison_bounds, palette['primary'], palette)
    hotspots.append(DashboardHotspot('amount_comparison', comparison_bounds))
    available_chart_width = width - margin * 2 - 78
    chart_group_width = min(680, available_chart_width)
    chart_left = (width - chart_group_width) // 2
    chart_right = chart_left + chart_group_width
    baseline, chart_top = 965, comparison_top + 70
    draw.line((chart_left * SCALE, baseline * SCALE, chart_right * SCALE, baseline * SCALE), fill='#D9E1EB', width=SCALE)
    rows = data.get('amount_comparison') or []
    amounts = [float(row.get('amount', 0) or 0) for row in rows]
    maximum = max([abs(amount) for amount in amounts] or [0])
    if maximum:
        slot = (chart_right - chart_left) / len(rows)
        for index, (row, amount) in enumerate(zip(rows, amounts)):
            centre_x = chart_left + slot * (index + .5)
            bar_height = max(3, int(abs(amount) / maximum * 160))
            bar_width = min(90, int(slot * .56))
            top = baseline - bar_height
            color = series[index % len(series)]
            _rounded(draw, (int(centre_x - bar_width / 2), top, int(centre_x + bar_width / 2), baseline), 10, color)
            _draw_bar_amount(draw, centre_x, top, amount, palette)
            # Match the status-panel annotation hierarchy so the comparison
            # labels remain readable at the same dashboard scale.
            _draw_text(draw, (centre_x, baseline + 18), row.get('label') or '', _font(14), _rgb(palette['secondary']), anchor='ma')
            hotspots.append(DashboardHotspot(str(row.get('key') or ''), (int(centre_x - bar_width / 2 - 10), top - 28, int(centre_x + bar_width / 2 + 10), baseline + 32)))
    else:
        _draw_text(draw, ((chart_left + chart_right) // 2, comparison_top + 132), '暂无金额数据', label_font, _rgb(palette['secondary']), anchor='mm')
    return image.resize((width, height), Image.Resampling.LANCZOS), hotspots


class DashboardCanvas(tk.Frame):
    """Scrollable native canvas with anti-aliased dashboard artwork and hotspots."""

    def __init__(self, parent, on_detail):
        super().__init__(parent, background=BACKGROUND)
        self.on_detail = on_detail
        self.data = None
        self.palette = None
        self.hotspots = []
        self.image = None
        self._after_id = None
        self.canvas = tk.Canvas(self, background=BACKGROUND, highlightthickness=0, cursor='arrow')
        self.scrollbar = ttk_scroll = tk.Scrollbar(self, orient=tk.VERTICAL, command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=ttk_scroll.set)
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        ttk_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.canvas.bind('<Configure>', self._schedule_render)
        self.canvas.bind('<Button-1>', self._on_click)
        self.canvas.bind('<Motion>', self._on_motion)

    def update_dashboard(self, data, palette):
        self.data = data
        self.palette = palette
        self._schedule_render()

    def _schedule_render(self, _event=None):
        if self.data is None:
            return
        if self._after_id is not None:
            self.after_cancel(self._after_id)
        self._after_id = self.after(70, self._render)

    def _render(self):
        self._after_id = None
        width = max(self.canvas.winfo_width(), 980)
        # Fill the usable viewport instead of preserving a fixed desktop-width
        # bitmap, which previously left a large blank strip on maximized views.
        logical_width = max(width, 980)
        image, self.hotspots = build_dashboard_image(self.data, self.palette, logical_width)
        self.image = ImageTk.PhotoImage(image)
        self.canvas.delete('all')
        self.canvas.create_image(0, 0, anchor='nw', image=self.image)
        self.canvas.configure(scrollregion=(0, 0, logical_width, image.height))

    def _hotspot_at(self, event):
        x, y = self.canvas.canvasx(event.x), self.canvas.canvasy(event.y)
        for hotspot in reversed(self.hotspots):
            left, top, right, bottom = hotspot.bounds
            if left <= x <= right and top <= y <= bottom and hotspot.key:
                return hotspot
        return None

    def _on_motion(self, event):
        self.canvas.configure(cursor='hand2' if self._hotspot_at(event) else 'arrow')

    def _on_click(self, event):
        hotspot = self._hotspot_at(event)
        if hotspot:
            self.on_detail(hotspot.key)
