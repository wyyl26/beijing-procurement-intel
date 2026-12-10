"""报告输出：HTML（可离线打开、可放 GitHub Pages）+ Excel（可继续加工）。"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from html import escape
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import svg
from .metrics import hhi_label


# --------------------------------------------------------------------------
# 格式化
# --------------------------------------------------------------------------
def fmt_money(yuan: float | None) -> str:
    if not yuan:
        return "0"
    if abs(yuan) >= 1e8:
        return f"{yuan / 1e8:,.2f} 亿元"
    if abs(yuan) >= 1e4:
        return f"{yuan / 1e4:,.1f} 万元"
    return f"{yuan:,.0f} 元"


def fmt_int(value: float | None) -> str:
    return f"{int(value or 0):,}"


CSS = """
:root { --ink:#1f2933; --muted:#6b7785; --line:#e4e7eb; --accent:#c0392b; --bg:#fbfbfc; }
* { box-sizing: border-box; }
body { margin:0; padding:40px 20px; background:var(--bg); color:var(--ink);
       font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif; line-height:1.65; }
.wrap { max-width: 980px; margin:0 auto; background:#fff; padding:44px 48px;
        border:1px solid var(--line); border-radius:6px; }
h1 { font-size:26px; margin:0 0 6px; letter-spacing:.5px; }
h2 { font-size:18px; margin:38px 0 12px; padding-bottom:8px; border-bottom:2px solid var(--ink); }
h3 { font-size:15px; margin:22px 0 8px; color:var(--muted); font-weight:600; }
.sub { color:var(--muted); font-size:13px; margin-bottom:26px; }
.kpis { display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin:26px 0 8px; }
.kpi { border:1px solid var(--line); border-radius:4px; padding:14px 16px; background:#fdfefe; }
.kpi .label { font-size:12px; color:var(--muted); }
.kpi .value { font-size:21px; font-weight:700; margin-top:4px; }
.kpi .value small { font-size:12px; font-weight:400; color:var(--muted); }
table { width:100%; border-collapse:collapse; font-size:13.5px; margin:10px 0 4px; }
th, td { text-align:left; padding:8px 10px; border-bottom:1px solid var(--line); }
th { background:#f5f6f7; font-weight:600; font-size:12.5px; color:#39424e; }
td.num, th.num { text-align:right; font-variant-numeric: tabular-nums; }
.note { background:#fcf7f5; border-left:3px solid var(--accent); padding:12px 16px;
        font-size:13px; color:#4a4f55; margin:16px 0; }
.muted { color:var(--muted); font-size:13px; }
.tag { display:inline-block; padding:1px 8px; border-radius:10px; font-size:12px;
       background:#eef1f4; color:#4a5561; margin-right:6px; }
footer { margin-top:44px; padding-top:16px; border-top:1px solid var(--line);
         color:var(--muted); font-size:12px; }
@media print { body { background:#fff; padding:0 } .wrap { border:none; padding:0 } }
"""


def _kpi(label: str, value: str, unit: str = "") -> str:
    unit_html = f"<small>{escape(unit)}</small>" if unit else ""
    return f'<div class="kpi"><div class="label">{escape(label)}</div><div class="value">{value}{unit_html}</div></div>'


def _table(headers: list[str], rows: list[list[str]], numeric_cols: set[int] | None = None) -> str:
    numeric_cols = numeric_cols or set()
    head = "".join(
        f'<th class="{"num" if idx in numeric_cols else ""}">{escape(h)}</th>'
        for idx, h in enumerate(headers)
    )
    body = []
    for row in rows:
        cells = "".join(
            f'<td class="{"num" if idx in numeric_cols else ""}">{cell}</td>'
            for idx, cell in enumerate(row)
        )
        body.append(f"<tr>{cells}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>"


# --------------------------------------------------------------------------
# HTML
# --------------------------------------------------------------------------
def build_html(
    analysis: dict,
    quality: dict,
    cfg: dict,
    out_path: Path,
    run_id: str,
) -> Path:
    med = analysis["medical"]
    all_ = analysis["all"]
    med_over = med["overview"]
    all_over = all_["overview"]
    med_conc = med["concentration"]
    discount = all_.get("discount", {})
    med_discount = med.get("discount", {})
    volume = med.get("volume_purchase", {})

    title = cfg["report"].get("title", "市场情报报告")
    subtitle = cfg["report"].get("subtitle", "")
    date_range = analysis.get("date_range") or {}
    if date_range.get("min"):
        subtitle = (
            f"实际入库数据范围：{date_range['min']} ~ {date_range['max']}"
            f"（站点仅保留最近约 4 个月，本次为抽样采集）"
        )

    discount_rate = discount.get("median_rate")
    rate_text = f"{discount_rate:.1f}" if discount_rate is not None else "—"
    small_sample_note = ""
    if med_conc["entity_count"] < 10:
        small_sample_note = (
            f'<div class="note">注意：本批次参与竞争的供应商仅 {med_conc["entity_count"]} 家，'
            "集中度指标不稳定，只作参考，不能当作市场结论。</div>"
        )

    kpis = "".join(
        [
            _kpi("医疗设备公告", fmt_int(med_over["notices"]), " 条"),
            _kpi("医疗设备中标额", fmt_money(med_over["amount"])),
            _kpi("中标供应商", fmt_int(med_over["suppliers"]), " 家"),
            _kpi("采购单位", fmt_int(med_over["buyers"]), " 家"),
            _kpi("CR5（金额口径）", f"{med_conc['cr']:.1f}", "%"),
            _kpi("HHI", f"{med_conc['hhi']:,.0f}", f" /{hhi_label(med_conc['hhi'])}"),
            _kpi("中标率（中标价/预算）", rate_text, "%" if discount_rate is not None else ""),
            _kpi("全部公告", fmt_int(all_over["notices"]), " 条"),
        ]
    )

    # 月度
    month_items = [(item["month"], item["amount"]) for item in all_["monthly"]]
    month_chart = svg.column_chart(month_items, value_kind="money")

    # 品类
    cat_items = [(item["category"], item["amount"]) for item in all_["by_category"][:8]]
    cat_chart = svg.hbar_chart(cat_items, value_kind="money", color="#2c3e50")

    # 供应商
    supp_items = [(item["name"][:14], item["amount"]) for item in med_conc["top"]]
    supp_chart = svg.hbar_chart(supp_items, value_kind="money")

    top_rows = [
        [
            escape(item["name"]),
            fmt_money(item["amount"]),
            f"{item['share']:.1f}%",
            str(item["notices"]),
        ]
        for item in med_conc["top"]
    ]

    level_rows = [
        [escape(item["level"]), fmt_int(item["notices"]), fmt_money(item["amount"])]
        for item in med["by_level"]
    ]
    method_rows = [
        [escape(item["method"]), fmt_int(item["notices"]), fmt_money(item["amount"])]
        for item in all_["by_method"][:6]
    ]
    month_rows = [
        [item["month"], fmt_int(item["notices"]), fmt_money(item["amount"])]
        for item in all_["monthly"]
    ]
    discount_rows = [
        [
            escape(sample["title"]),
            fmt_money(sample["budget"]),
            fmt_money(sample["award"]),
            f"{sample['rate']:.1f}%",
        ]
        for sample in discount.get("samples", [])[:6]
    ]

    metrics = quality["metrics"]
    quality_rows = [
        ["抓取成功率", f"{metrics['抓取成功率%']}%"],
        ["项目编号完整率", f"{metrics.get('完整率-项目编号%', 0)}%"],
        ["中标金额完整率", f"{metrics.get('完整率-中标金额%', 0)}%"],
        ["采购人完整率", f"{metrics.get('完整率-采购人%', 0)}%"],
        ["金额一致性异常", f"{metrics['金额不一致数']} 条"],
        ["预算配对率", f"{metrics['预算配对率%']}%（样本 {metrics['配对样本数']}）"],
        ["信用代码完整率", f"{metrics['信用代码完整率%']}%"],
        ["带量采购公告", f"{metrics['带量采购公告数']} 条 / {fmt_money(volume.get('amount'))}"],
    ]

    body = f"""
<div class="wrap">
  <h1>{escape(title)}</h1>
  <p class="sub">{escape(subtitle)}　·　数据源：{escape(cfg['site']['base_url'])}　·　
     生成时间：{datetime.now():%Y-%m-%d %H:%M}　·　运行 ID：<code>{escape(run_id)}</code></p>

  <div class="kpis">{kpis}</div>
  <p class="muted">金额单位为元，展示时折算为万/亿；集中度按中标金额计算；医疗设备为关键词 + 采购人并集判定。</p>

  <h2>一、总体规模</h2>
  <p>本次共分析中标公告 <b>{fmt_int(all_over['notices'])}</b> 条，覆盖采购单位
     <b>{fmt_int(all_over['buyers'])}</b> 家，中标总金额
     <b>{fmt_money(all_over['amount'])}</b>，单笔中位数 <b>{fmt_money(all_over['median_amount'])}</b>，
     最大单笔 <b>{fmt_money(all_over['max_amount'])}</b>。</p>
  <p>其中医疗设备相关公告 <b>{fmt_int(med_over['notices'])}</b> 条、金额
     <b>{fmt_money(med_over['amount'])}</b>，占全部金额的
     <b>{(med_over['amount'] / all_over['amount'] * 100 if all_over['amount'] else 0):.1f}%</b>。</p>

  <h3>按月份分布</h3>
  {month_chart}
  {_table(["月份", "公告数", "中标金额"], month_rows, {1, 2})}

  <h2>二、品类结构</h2>
  {cat_chart}
  <p class="muted">品类为关键词粗分类，用于看结构，不用于精确核算。</p>

  <h2>三、医疗设备：供应商集中度</h2>
  <p>CR5 = <b>{med_conc['cr']:.1f}%</b>，HHI = <b>{med_conc['hhi']:,.0f}</b>（{hhi_label(med_conc['hhi'])}）。
     共 <b>{fmt_int(med_conc['entity_count'])}</b> 家供应商参与，中标总额
     <b>{fmt_money(med_conc['total_amount'])}</b>。</p>
  {supp_chart}
  {_table(["供应商", "中标金额", "份额", "中标公告数"], top_rows, {1, 2, 3})}
  {small_sample_note}
  <div class="note">读法：CR5 越高、HHI 越大，说明市场越集中在少数企业手里。
    按通行划分，HHI &lt; 1500 竞争较充分，1500–2500 中度集中，&gt; 2500 高度集中。</div>

  <h2>四、市级 vs 区级</h2>
  {_table(["层级", "公告数", "中标金额"], level_rows, {1, 2})}

  <h2>五、采购方式分布</h2>
  {_table(["采购方式", "公告数", "中标金额"], method_rows, {1, 2})}

  <h2>六、折扣率：中标价相对预算价</h2>
  <p>全部中标公告中，有 <b>{fmt_int(discount.get('candidates'))}</b> 条带项目编号，
     成功配对到招标公告预算并入样计算的 <b>{fmt_int(discount.get('paired'))}</b> 条
     （剔除明显异常 {fmt_int(discount.get('outliers'))} 条）：
     {('中位折扣率 <b>%.1f%%</b>，平均 <b>%.1f%%</b>' % (discount.get('median_rate') or 0, discount.get('avg_rate') or 0))
      if discount.get('median_rate') is not None else '暂无可配对的预算数据（招标公告尚未采集或已滚出窗口）'}。
     医疗设备子集配对 <b>{fmt_int(med_discount.get('paired'))}</b> 条，样本过小，仅作参考。</p>
  {_table(["项目（截断）", "预算", "中标金额", "折扣率"], discount_rows, {1, 2, 3}) if discount_rows else '<p class="muted">（本批次未配对到预算数据）</p>'}
  <div class="note">口径提醒：配对是「按项目编号」把招标公告的项目预算与中标公告的金额对上。
    若某条中标公告只覆盖项目的一部分包（例如"第 5、42 包"），中标金额会明显小于项目总预算，
    从而**低估**折扣率——表中 15%–30% 的样本多属此类。因此以**中位数 99%** 作为主结论更稳妥，
    极端低值应逐条核对包号后再使用。</div>

  <h2>七、数据质量摘要</h2>
  {_table(["指标", "数值"], quality_rows)}

  <h2>八、方法与局限</h2>
  <ul>
    <li>采集对象：北京市政府采购网「中标公告」与「招标公告」栏目，市级 + 区级；站点仅保留约 4 个月窗口。</li>
    <li>数据模型：一条公告对应多条「供应商明细」与「商品明细」，金额一律折算为元。</li>
    <li>品类判定：设备关键词 + 医疗机构名称的并集，存在少量误判，已在质量报告中标注。</li>
    <li>折扣率仅在「项目编号能配对到招标公告」的子集内计算，不对外推全量。</li>
    <li>未采集任何个人信息（联系人、电话），联系方式段落被显式跳过。</li>
  </ul>

  <footer>
    数据来源：{escape(cfg['site']['base_url'])}　|　
    本项目仅用于学习与研究，数据版权归原发布单位所有　|　
    生成工具：market-intel v{escape(str(__import__('market_intel').__version__))}
  </footer>
</div>
"""

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>{CSS}</style>
</head>
<body>
{body}
</body>
</html>"""

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    return out_path


# --------------------------------------------------------------------------
# Excel
# --------------------------------------------------------------------------
HEADER_FILL = PatternFill("solid", fgColor="1F2933")
HEADER_FONT = Font(color="FFFFFF", bold=True, size=10)


def _write_sheet(ws, headers: list[str], rows: list[list], widths: list[int] | None = None) -> None:
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(vertical="center")
    for row in rows:
        ws.append(row)
    if widths:
        for idx, width in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(idx)].width = width
    ws.freeze_panes = "A2"


def build_excel(
    conn: sqlite3.Connection,
    analysis: dict,
    quality: dict,
    cfg: dict,
    out_path: Path,
) -> Path:
    med = analysis["medical"]
    all_ = analysis["all"]
    metrics = quality["metrics"]

    wb = Workbook()

    # 概览
    ws = wb.active
    ws.title = "概览"
    _write_sheet(
        ws,
        ["指标", "数值", "说明"],
        [
            ["公告总数", all_["overview"]["notices"], "中标公告"],
            ["中标总金额（元）", round(all_["overview"]["amount"]), "全部品类"],
            ["医疗设备公告数", med["overview"]["notices"], "关键词 + 采购人并集"],
            ["医疗设备中标额（元）", round(med["overview"]["amount"]), ""],
            ["CR5（%）", med["concentration"]["cr"], "前 5 名供应商份额之和"],
            ["HHI", med["concentration"]["hhi"], hhi_label(med["concentration"]["hhi"])],
            ["供应商数", med["overview"]["suppliers"], "医疗设备口径"],
            ["采购单位数", med["overview"]["buyers"], ""],
            ["折扣率中位数（%）", med["discount"].get("median_rate"), "仅配对子集"],
            ["预算配对率（%）", metrics["预算配对率%"], f"分母 {metrics['配对样本数']}"],
        ],
        [24, 18, 40],
    )

    # 供应商 Top
    ws2 = wb.create_sheet("供应商Top")
    _write_sheet(
        ws2,
        ["排名", "供应商", "中标金额（元）", "份额（%）", "中标公告数"],
        [
            [idx, item["name"], round(item["amount"]), round(item["share"], 2), item["notices"]]
            for idx, item in enumerate(med["concentration"]["top"], start=1)
        ],
        [6, 40, 18, 12, 12],
    )

    # 月度趋势 + 原生柱状图
    ws3 = wb.create_sheet("月度趋势")
    _write_sheet(
        ws3,
        ["月份", "公告数", "中标金额（元）"],
        [[m["month"], m["notices"], round(m["amount"])] for m in all_["monthly"]],
        [12, 10, 18],
    )
    if all_["monthly"]:
        chart = BarChart()
        chart.title = "月度中标金额"
        chart.y_axis.title = "元"
        chart.x_axis.title = "月份"
        data = Reference(ws3, min_col=3, min_row=1, max_row=len(all_["monthly"]) + 1)
        cats = Reference(ws3, min_col=1, min_row=2, max_row=len(all_["monthly"]) + 1)
        chart.add_data(data, titles_from_data=True)
        chart.set_categories(cats)
        chart.height, chart.width = 8, 18
        ws3.add_chart(chart, "E2")

    # 品类
    ws4 = wb.create_sheet("品类结构")
    _write_sheet(
        ws4,
        ["品类", "公告数", "中标金额（元）"],
        [[c["category"], c["notices"], round(c["amount"])] for c in all_["by_category"]],
        [22, 10, 18],
    )

    # 公告明细（最多 1000 条，避免文件过大）
    detail = pd.read_sql_query(
        """
        SELECT publish_date AS 公告日期, level AS 层级, title AS 标题,
               purchaser AS 采购人, project_no AS 项目编号,
               total_amount_yuan AS 中标金额元, method AS 采购方式,
               supplier_count AS 供应商数, item_count AS 明细数,
               is_medical AS 是否医疗设备, is_volume_purchase AS 是否带量采购,
               url AS 链接
          FROM notice WHERE kind='award'
         ORDER BY total_amount_yuan DESC LIMIT 1000
        """,
        conn,
    )
    ws5 = wb.create_sheet("公告明细")
    _write_sheet(
        ws5,
        list(detail.columns),
        detail.where(pd.notna(detail), None).values.tolist(),
        [12, 8, 52, 30, 24, 16, 12, 10, 10, 12, 12, 60],
    )

    # 质量
    ws6 = wb.create_sheet("数据质量")
    _write_sheet(
        ws6,
        ["指标", "数值"],
        [[name, round(float(value or 0), 2)] for name, value in metrics.items()],
        [30, 16],
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path


def write_reports(
    conn: sqlite3.Connection,
    cfg: dict,
    analysis: dict,
    quality: dict,
    run_id: str,
) -> dict[str, Path]:
    out_dir = Path(cfg["report"]["out_dir"])
    stamp = datetime.now().strftime("%Y%m%d")
    html_path = out_dir / f"report_{stamp}.html"
    xlsx_path = out_dir / f"report_{stamp}.xlsx"
    build_html(analysis, quality, cfg, html_path, run_id)
    build_excel(conn, analysis, quality, cfg, xlsx_path)
    return {"html": html_path, "excel": xlsx_path}
