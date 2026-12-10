"""零依赖图表：直接生成内联 SVG。

为什么不用 matplotlib：
- 装了要多一个重依赖，没装就出不了图；
- HTML 里内联 SVG，单个文件就能打开，不依赖外部图片。
"""

from __future__ import annotations

from html import escape


def _fmt(value: float, kind: str = "money") -> str:
    if kind == "money":
        if abs(value) >= 1e8:
            return f"{value / 1e8:.2f} 亿"
        if abs(value) >= 1e4:
            return f"{value / 1e4:.1f} 万"
        return f"{value:,.0f}"
    if kind == "pct":
        return f"{value:.1f}%"
    return f"{value:,.0f}"


def hbar_chart(
    items: list[tuple[str, float]],
    *,
    width: int = 760,
    bar_height: int = 26,
    gap: int = 12,
    label_width: int = 150,
    value_kind: str = "money",
    color: str = "#c0392b",
) -> str:
    """横向条形图：标签在左、条在右，适合中文品类名。"""
    if not items:
        return '<p class="muted">（暂无数据）</p>'

    rows = len(items)
    height = rows * (bar_height + gap) + gap + 30
    chart_width = width - label_width - 90
    max_value = max(value for _, value in items) or 1

    parts = [
        f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" '
        f'xmlns="http://www.w3.org/2000/svg" role="img">'
    ]
    for idx, (label, value) in enumerate(items):
        y = gap + idx * (bar_height + gap)
        bar_w = max(2, chart_width * (value / max_value))
        parts.append(
            f'<text x="0" y="{y + bar_height * 0.72}" font-size="13" fill="#444">'
            f"{escape(str(label))[:16]}</text>"
        )
        parts.append(
            f'<rect x="{label_width}" y="{y}" width="{bar_w:.1f}" height="{bar_height}" '
            f'rx="3" fill="{color}" opacity="{1 - idx * 0.05:.2f}"/>'
        )
        parts.append(
            f'<text x="{label_width + bar_w + 8}" y="{y + bar_height * 0.72}" '
            f'font-size="12" fill="#666">{escape(_fmt(value, value_kind))}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)


def column_chart(
    items: list[tuple[str, float]],
    *,
    width: int = 760,
    height: int = 240,
    value_kind: str = "money",
    color: str = "#2c3e50",
) -> str:
    """纵向柱状图，适合月份序列。"""
    if not items:
        return '<p class="muted">（暂无数据）</p>'

    pad_left, pad_bottom, pad_top = 40, 34, 24
    plot_w = width - pad_left - 20
    plot_h = height - pad_bottom - pad_top
    max_value = max(value for _, value in items) or 1
    slot = plot_w / len(items)

    parts = [f'<svg viewBox="0 0 {width} {height}" width="100%" height="{height}" xmlns="http://www.w3.org/2000/svg">']
    # 基线
    parts.append(
        f'<line x1="{pad_left}" y1="{pad_top + plot_h}" x2="{width - 20}" '
        f'y2="{pad_top + plot_h}" stroke="#ddd"/>'
    )
    for idx, (label, value) in enumerate(items):
        bar_w = slot * 0.55
        x = pad_left + slot * idx + (slot - bar_w) / 2
        bar_h = max(1, plot_h * (value / max_value))
        y = pad_top + plot_h - bar_h
        parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" '
            f'rx="2" fill="{color}"/>'
        )
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{y - 6:.1f}" font-size="11" '
            f'fill="#555" text-anchor="middle">{escape(_fmt(value, value_kind))}</text>'
        )
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{pad_top + plot_h + 18}" font-size="11" '
            f'fill="#777" text-anchor="middle">{escape(str(label))}</text>'
        )
    parts.append("</svg>")
    return "".join(parts)
