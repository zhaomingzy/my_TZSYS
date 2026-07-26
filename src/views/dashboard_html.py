"""Offline HTML renderer for the contract dashboard.

The markup deliberately uses conservative table-based layout and offline PNG
charts. TkinterWeb is based on Tkhtml rather than a modern browser engine, so
avoiding flex/grid and inline SVG keeps the desktop rendering stable.
"""

import base64
import struct
import zlib
from html import escape
from math import atan2, pi, sqrt

from PIL import Image, ImageDraw, ImageFont


METRIC_DEFS = (
    ('contract_count', '合同数量', False, 'navy'),
    ('settled_contract_count', '已结算合同数量', False, 'teal'),
    ('contract_amount_origin', '签约金额', True, 'blue'),
    ('contract_amount_cost_included', '纳入成本金额', True, 'green'),
    ('contract_amount_dynamic', '动态合同金额', True, 'gold'),
    ('change_amount', '变更签证金额', True, 'violet'),
    ('settlement_amount', '结算金额', True, 'cyan'),
    ('output_amount_confirmed', '确认产值', True, 'green'),
    ('paid_amount', '已付款金额', True, 'orange'),
)

DEFAULT_PALETTE = {
    # ttkbootstrap Cosmo defaults; callers may provide the active theme colors.
    'primary': '#2780E3',
    'secondary': '#7E8081',
    'success': '#3FB618',
    'info': '#9954BB',
    'warning': '#FF7518',
    'danger': '#FF0039',
    'light': '#F8F9FA',
    'dark': '#373A3C',
    'bg': '#FFFFFF',
    'fg': '#373A3C',
    'border': '#CED4DA',
    'inputbg': '#FDFDFE',
}


def _normalized_palette(palette):
    normalized = dict(DEFAULT_PALETTE)
    if palette:
        normalized.update({key: str(value) for key, value in palette.items() if key in normalized and value})
    return normalized


def _series_colors(palette):
    return (
        palette['primary'],
        palette['success'],
        palette['warning'],
        palette['info'],
        palette['danger'],
        palette['secondary'],
    )


def format_money(value):
    amount = float(value or 0)
    if abs(amount) >= 100_000_000:
        return f'¥{amount / 100_000_000:,.2f}亿'
    if abs(amount) >= 10_000:
        return f'¥{amount / 10_000:,.2f}万'
    return f'¥{amount:,.2f}'


def _detail_href(key):
    """Return an internal dashboard link handled by DashboardView."""
    return f'dashboard-detail://{escape(str(key), quote=True)}'


def build_dashboard_html(data, palette=None):
    palette = _normalized_palette(palette)
    metric_colors = {
        'navy': palette['dark'],
        'teal': palette['success'],
        'blue': palette['primary'],
        'gold': palette['warning'],
        'violet': palette['info'],
        'cyan': palette['primary'],
        'green': palette['success'],
        'orange': palette['warning'],
    }
    metrics = data.get('metrics') or {}
    cards = []
    for key, label, is_money, tone in METRIC_DEFS:
        raw_value = metrics.get(key, 0)
        value = format_money(raw_value) if is_money else f'{int(raw_value or 0)}份'
        negative_class = ' negative' if is_money and float(raw_value or 0) < 0 else ''
        value_kind = ' money-value' if is_money else ' count-value'
        color = metric_colors[tone]
        value_color = palette['danger'] if negative_class else color
        cards.append(
            f'<td class="metric-cell"><a class="detail-link metric-link" href="{_detail_href(key)}"><div class="metric-card">'
            f'<div class="metric-accent" style="background:{color}"></div>'
            f'<div class="metric-label">{escape(label)}</div>'
            f'<div class="metric-value{value_kind}{negative_class}" style="color:{value_color}">{escape(value)}</div>'
            f'</div></a></td>'
        )
    metric_rows = ''.join(
        '<tr>' + ''.join(cards[index:index + 4]) + '</tr>'
        for index in range(0, len(cards), 4)
    )

    performance = _donut_chart('履约状态分布', '合同履约阶段构成', data.get('performance_distribution') or [], 'performance_status', palette)
    settlement = _donut_chart('结算状态分布', '合同结算进度构成', data.get('settlement_distribution') or [], 'settlement_status', palette)
    progress = _progress_chart(data.get('progress') or [], metrics, palette)
    comparison = _amount_chart(data.get('amount_comparison') or [], palette)
    return f'''<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8"><style>
html, body {{ margin:0; padding:0; background:{palette['light']}; color:{palette['fg']}; font-family:"Microsoft YaHei","Segoe UI",sans-serif; }}
.dashboard {{ padding:1px 6px 3px 5px; }}
.section-head {{ padding:3px 8px 0 8px; }}
.section-title {{ color:{palette['dark']}; font-size:16px; font-weight:bold; letter-spacing:1px; }}
.section-subtitle {{ color:{palette['secondary']}; font-size:11px; padding-top:2px; }}
table {{ border-collapse:separate; border-spacing:4px; width:100%; table-layout:fixed; }}
.metric-cell {{ width:25%; padding:0; vertical-align:top; }}
.metric-card {{ background:{palette['bg']}; border:1px solid {palette['border']}; border-radius:8px; padding:0 12px 8px 12px; min-height:60px; }}
.metric-accent {{ height:3px; margin:0 -12px 6px -12px; border-radius:8px 8px 0 0; }}
.metric-label {{ color:{palette['secondary']}; font-size:12px; margin-bottom:3px; }}
.metric-value {{ font-weight:bold; line-height:1.16; white-space:nowrap; }}
.metric-value.count-value {{ font-size:30px; }}
.metric-value.money-value {{ font-size:28px; }}
.metric-value.negative {{ color:{palette['danger']}; }}
.detail-link {{ color:inherit; text-decoration:none; }}
.metric-link {{ display:block; cursor:pointer; }}
.panel {{ background:{palette['bg']}; border:1px solid {palette['border']}; border-radius:8px; padding:8px 10px; vertical-align:top; }}
.chart-table td {{ width:33.33%; }}
.panel-title {{ color:{palette['dark']}; font-size:17px; font-weight:bold; }}
.panel-subtitle {{ color:{palette['secondary']}; font-size:12px; margin:2px 0 4px 0; }}
.chart-wrap {{ text-align:center; }}
.chart-wrap img {{ display:block; margin:0 auto; }}
.chart-total {{ color:{palette['secondary']}; font-size:13px; margin-top:1px; }}
.chart-total strong {{ color:{palette['dark']}; font-size:23px; }}
.donut-composite {{ text-align:center; }}
.donut-layout {{ border-spacing:0; width:auto; margin:0 auto; table-layout:auto; }}
.donut-chart-cell {{ width:195px; padding:0; vertical-align:middle; }}
.donut-legend-cell {{ padding:0 0 0 6px; vertical-align:middle; text-align:left; }}
.donut-legend {{ border-spacing:0; width:auto; margin:0; table-layout:auto; }}
.donut-legend td {{ padding:3px 0; font-size:12px; text-align:left; vertical-align:middle; white-space:nowrap; }}
.donut-color {{ width:12px; height:12px; padding:0 !important; }}
.donut-label {{ color:{palette['fg']}; padding-left:6px !important; }}
.donut-value {{ color:{palette['secondary']}; padding-left:4px !important; text-align:left !important; }}
.swatch {{ display:inline-block; width:10px; height:10px; border-radius:5px; margin-right:8px; }}
.empty {{ color:{palette['secondary']}; text-align:center; padding:70px 0; font-size:12px; }}
.progress-label {{ font-size:13px; color:{palette['fg']}; margin:5px 0 2px 0; }}
.progress-value {{ color:{palette['dark']}; font-size:15px; font-weight:bold; }}
.bar-track {{ background:{palette['border']}; height:11px; border-radius:6px; }}
.bar-fill {{ height:11px; border-radius:6px; }}
.amount-legend {{ width:760px; margin:2px auto 0 auto; border-spacing:3px; table-layout:fixed; }}
.amount-legend td {{ text-align:center; color:{palette['secondary']}; font-size:13px; }}
.amount-label {{ white-space:nowrap; }}
</style></head><body><div class="dashboard">
<div class="section-head"><div class="section-title">核心数据</div><div class="section-subtitle">当前筛选范围内的合同规模与资金执行概览</div></div>
<table class="metric-table" aria-label="核心指标">{metric_rows}</table>
<div class="section-head"><div class="section-title">状态与进度</div><div class="section-subtitle">履约、结算及付款执行情况</div></div>
<table class="chart-table"><tr>
<td class="panel">{performance}</td>
<td class="panel">{settlement}</td>
<td class="panel">{progress}</td>
</tr></table>
<div class="section-head"><div class="section-title">合同产值付款对比</div><div class="section-subtitle">原始合同额、动态合同额、确认产值与已付款金额对比</div></div>
<table><tr><td class="panel">{comparison}</td></tr></table>
</div></body></html>'''


def _donut_chart(title, subtitle, rows, status_key, palette):
    series_colors = _series_colors(palette)
    total = sum(max(float(row.get('count', 0) or 0), 0) for row in rows)
    heading = (
        f'<div class="panel-title">{escape(title)}</div>'
        f'<div class="panel-subtitle">{escape(subtitle)}</div>'
    )
    if total <= 0:
        return heading + '<div class="empty">暂无数据</div>'

    legend = []
    for index, row in enumerate(rows):
        count = max(float(row.get('count', 0) or 0), 0)
        color = series_colors[index % len(series_colors)]
        label = escape(str(row.get('label') or ''))
        detail_key = f'{status_key}:{row.get("value", "")}'
        legend.append(
            f'<tr><td class="donut-color" bgcolor="{color}" style="background-color:{color}">&nbsp;</td>'
            f'<td class="donut-label"><a class="detail-link" href="{_detail_href(detail_key)}">{label}</a></td>'
            f'<td class="donut-value"><a class="detail-link" href="{_detail_href(detail_key)}">{int(count)} · {count / total * 100:.0f}%</a></td></tr>'
        )
    chart_uri = _donut_png(rows, total, series_colors, palette)
    return (
        heading + '<div class="donut-composite"><table class="donut-layout"><tr>'
        f'<td class="donut-chart-cell" width="195"><a class="detail-link" href="{_detail_href(status_key)}"><div class="chart-wrap">'
        f'<img width="195" height="155" src="{chart_uri}" alt="{escape(title)}">'
        f'<div class="chart-total"><strong>{int(total)}</strong>　份合同</div></div></a></td>'
        f'<td class="donut-legend-cell"><table class="donut-legend">{"".join(legend)}</table></td>'
        '</tr></table></div>'
    )


def _progress_chart(rows, metrics, palette):
    series_colors = _series_colors(palette)
    heading = '<div class="panel-title">金额执行进度</div><div class="panel-subtitle">以动态合同金额为基准</div>'
    if not rows:
        return heading + '<div class="empty">暂无数据</div>'
    dynamic_amount = float(metrics.get('contract_amount_dynamic', 0) or 0)
    change_amount = float(metrics.get('change_amount', 0) or 0)
    change_ratio = change_amount / dynamic_amount if dynamic_amount else 0
    gauge_ratio = min(abs(change_ratio), 1)
    gauge_color = palette['danger'] if change_ratio < 0 else palette['info']
    bars = []
    for index, row in enumerate(rows):
        ratio = min(max(float(row.get('ratio', 0) or 0), 0), 1)
        color = series_colors[(index + 1) % len(series_colors)]
        bars.append(
            f'<a class="detail-link" href="{_detail_href(row.get("key") or "")}"><div class="progress-label">{escape(str(row.get("label") or ""))}　'
            f'<span class="progress-value">{ratio * 100:.1f}%</span></div>'
            f'<div class="bar-track"><div class="bar-fill" style="width:{ratio * 100:.2f}%;background:{color}"></div></div></a>'
        )
    chart_uri = _gauge_png(gauge_ratio, palette, gauge_color)
    return (
        heading + '<div class="chart-wrap">'
        f'<a class="detail-link" href="{_detail_href("change_amount")}"><img width="210" height="124" src="{chart_uri}" alt="变更签证金额占比">'
        f'<div class="chart-total"><strong>{change_ratio * 100:.2f}%</strong>　变更签证金额占比</div></a></div>'
        + ''.join(bars)
    )


def _amount_chart(rows, palette):
    series_colors = _series_colors(palette)
    if not rows:
        return '<div class="empty">暂无数据</div>'
    amounts = [float(row.get('amount', 0) or 0) for row in rows]
    maximum = max((abs(amount) for amount in amounts), default=0)
    if maximum <= 0:
        return '<div class="empty">暂无金额数据</div>'

    amount_labels = [format_money(amount) for amount in amounts]
    chart_uri = _amount_png(amounts, amount_labels, series_colors, palette)
    legend_columns = []
    for index, (row, amount) in enumerate(zip(rows, amounts)):
        color = series_colors[index % len(series_colors)]
        legend_columns.append(
            f'<td><a class="detail-link" href="{_detail_href(row.get("key") or "")}"><span class="swatch" style="background:{color}"></span>'
            f'<span class="amount-label">{escape(str(row.get("label") or ""))}</span></a></td>'
        )
    return (
        f'<div class="chart-wrap"><a class="detail-link" href="{_detail_href("amount_comparison")}">'
        f'<img width="760" height="215" src="{chart_uri}" alt="合同产值付款对比"></a></div>'
        f'<table class="amount-legend"><tr>{"".join(legend_columns)}</tr></table>'
    )


def _donut_png(rows, total, series_colors, palette):
    width, height = 195, 155
    pixels = _canvas(width, height, _hex_rgb(palette['bg']))
    values = [max(float(row.get('count', 0) or 0), 0) / total for row in rows]
    cumulative = []
    running = 0.0
    for value in values:
        running += value
        cumulative.append(running)
    colors = [_hex_rgb(series_colors[index % len(series_colors)]) for index in range(len(rows))]
    centre_x, centre_y = width // 2, height // 2
    for y in range(height):
        for x in range(width):
            distance = sqrt((x - centre_x) ** 2 + (y - centre_y) ** 2)
            if 38 <= distance <= 60:
                fraction = ((atan2(y - centre_y, x - centre_x) + pi / 2) % (2 * pi)) / (2 * pi)
                color = _hex_rgb(palette['border'])
                for index, boundary in enumerate(cumulative):
                    if fraction <= boundary:
                        color = colors[index]
                        break
                _put_pixel(pixels, width, x, y, color)
    return _png_uri(width, height, pixels)


def _gauge_png(ratio, palette, active_color=None):
    width, height = 210, 124
    pixels = _canvas(width, height, _hex_rgb(palette['bg']))
    centre_x, centre_y = width // 2, 109
    track = _hex_rgb(palette['border'])
    active = _hex_rgb(active_color or palette['primary'])
    for y in range(height):
        for x in range(width):
            distance = sqrt((x - centre_x) ** 2 + (y - centre_y) ** 2)
            if 57 <= distance <= 76 and y <= centre_y:
                angle = atan2(y - centre_y, x - centre_x)
                fraction = (angle + pi) / pi
                _put_pixel(pixels, width, x, y, active if fraction <= ratio else track)
    return _png_uri(width, height, pixels)


def _amount_png(amounts, amount_labels, series_colors, palette):
    width, height = 760, 215
    pixels = _canvas(width, height, _hex_rgb(palette['bg']))
    left, right, top, baseline = 38, 24, 16, 188
    grid = _hex_rgb(palette['light'])
    axis = _hex_rgb(palette['border'])
    for grid_index in range(4):
        y = int(top + (baseline - top) * grid_index / 3)
        _fill_rect(pixels, width, left, y, width - right, y + 1, grid)
    _fill_rect(pixels, width, left, baseline, width - right, baseline + 1, axis)

    maximum = max((abs(amount) for amount in amounts), default=1) or 1
    slot = (width - left - right) / len(amounts)
    labels = []
    for index, amount in enumerate(amounts):
        bar_height = max(3, int(abs(amount) / maximum * 145))
        centre = int(left + slot * (index + 0.5))
        bar_width = min(92, int(slot * 0.54))
        color = _hex_rgb(series_colors[index % len(series_colors)])
        _fill_rounded_rect(
            pixels,
            width,
            centre - bar_width // 2,
            baseline - bar_height,
            centre + bar_width // 2,
            baseline,
            7,
            color,
        )
        labels.append((centre, baseline - bar_height, str(amount_labels[index])))

    _draw_amount_labels(pixels, width, height, labels, _hex_rgb(palette['dark']))
    return _png_uri(width, height, pixels)


def _draw_amount_labels(pixels, width, height, labels, color):
    """Render amount text inside the fixed-height PNG, just above each bar."""
    image = Image.frombytes('RGB', (width, height), bytes(pixels))
    draw = ImageDraw.Draw(image)
    font = _amount_chart_font(18)
    for centre_x, bar_top, text in labels:
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font)
        text_width = right - left
        text_height = bottom - top
        text_x = max(2, min(centre_x - text_width // 2, width - text_width - 2))
        text_y = max(3, bar_top - text_height - 5)
        draw.text((text_x, text_y), text, font=font, fill=color)
    pixels[:] = image.tobytes()


def _amount_chart_font(size):
    for path in (r'C:\Windows\Fonts\msyhbd.ttc', r'C:\Windows\Fonts\msyh.ttc'):
        try:
            return ImageFont.truetype(path, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _canvas(width, height, color=(255, 255, 255)):
    return bytearray(color * (width * height))


def _hex_rgb(value):
    value = value.lstrip('#')
    return tuple(int(value[index:index + 2], 16) for index in (0, 2, 4))


def _put_pixel(pixels, width, x, y, color):
    index = (y * width + x) * 3
    pixels[index:index + 3] = bytes(color)


def _fill_rect(pixels, width, left, top, right, bottom, color):
    row = bytes(color) * max(right - left, 0)
    for y in range(max(top, 0), max(bottom, 0)):
        start = (y * width + max(left, 0)) * 3
        pixels[start:start + len(row)] = row


def _fill_rounded_rect(pixels, width, left, top, right, bottom, radius, color):
    for y in range(top, bottom):
        for x in range(left, right):
            corner_x = left + radius if x < left + radius else right - radius - 1 if x >= right - radius else x
            corner_y = top + radius if y < top + radius else bottom - radius - 1 if y >= bottom - radius else y
            if (x - corner_x) ** 2 + (y - corner_y) ** 2 <= radius ** 2:
                _put_pixel(pixels, width, x, y, color)


def _png_uri(width, height, pixels):
    raw = b''.join(
        b'\x00' + bytes(pixels[row * width * 3:(row + 1) * width * 3])
        for row in range(height)
    )
    header = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    png = b'\x89PNG\r\n\x1a\n' + _png_chunk(b'IHDR', header) + _png_chunk(b'IDAT', zlib.compress(raw, 9)) + _png_chunk(b'IEND', b'')
    return 'data:image/png;base64,' + base64.b64encode(png).decode('ascii')


def _png_chunk(kind, data):
    return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xFFFFFFFF)
