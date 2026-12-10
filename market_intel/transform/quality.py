"""数据质量校验：给数据做体检，输出可读的报告。

为什么这一步不能省：
- 采集类项目最容易死在"看起来都抓到了，其实缺了一大块"；
- 面试官问"你的数据可信吗"，答案就在这份报告里。
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

import pandas as pd


def _pct(numerator: float, denominator: float) -> float:
    return round(numerator / denominator * 100, 2) if denominator else 0.0


def load_frames(conn: sqlite3.Connection) -> dict[str, pd.DataFrame]:
    frames = {}
    for name, sql in {
        "notice": "SELECT * FROM notice",
        "supplier": "SELECT * FROM award_supplier",
        "item": "SELECT * FROM award_item",
        "link": "SELECT * FROM link_pool",
        "tender": "SELECT * FROM tender_budget",
    }.items():
        frames[name] = pd.read_sql_query(sql, conn)
    return frames


def compute_quality(conn: sqlite3.Connection, cfg: dict) -> dict:
    data = load_frames(conn)
    notice = data["notice"]
    supplier = data["supplier"]
    item = data["item"]
    link = data["link"]
    tender = data["tender"]

    total_notices = len(notice)
    award = notice[notice["kind"] == "award"] if total_notices else notice
    tender_notice = notice[notice["kind"] == "tender"] if total_notices else notice

    # ---------- 抓取成功率 ----------
    done = int((link["status"] == "done").sum()) if len(link) else 0
    failed = int((link["status"] == "failed").sum()) if len(link) else 0
    pending = int((link["status"] == "pending").sum()) if len(link) else 0
    # 成功率只看"已尝试"的链接：pending 是还没抓，不算失败
    success_rate = _pct(done, done + failed)
    # 覆盖率看整体进度：已抓 / 全部发现
    coverage = _pct(done, done + failed + pending)

    # ---------- 字段完整率（只看中标公告：招标公告本来就没有中标金额） ----------
    completeness = {}
    base = award if len(award) else notice
    if len(base):
        for field, label in [
            ("project_no", "项目编号"),
            ("project_name", "项目名称"),
            ("total_amount_yuan", "中标金额"),
            ("purchaser", "采购人"),
            ("agency", "代理机构"),
            ("publish_date", "公告日期"),
        ]:
            completeness[label] = _pct(base[field].notna().sum(), len(base))

    # ---------- 金额一致性（总金额 vs 供应商之和） ----------
    amount_mismatch = 0
    amount_checked = 0
    if len(award) and len(supplier):
        sums = supplier.groupby("notice_id")["amount_yuan"].sum(min_count=1)
        merged = award.set_index("notice_id")[["total_amount_yuan"]].join(sums.rename("supplier_sum"))
        merged = merged.dropna(subset=["total_amount_yuan", "supplier_sum"])
        amount_checked = len(merged)
        if amount_checked:
            diff = (merged["total_amount_yuan"] - merged["supplier_sum"]).abs()
            tolerance = merged["total_amount_yuan"].abs() * 0.01
            amount_mismatch = int((diff > tolerance).sum())

    # ---------- 金额数量级异常 ----------
    magnitude_outliers = 0
    if len(award) and award["total_amount_yuan"].notna().any():
        valid = award[award["total_amount_yuan"].notna() & (award["total_amount_yuan"] > 0)]
        if len(valid):
            q99 = valid["total_amount_yuan"].quantile(0.99)
            magnitude_outliers = int(
                ((valid["total_amount_yuan"] < 1000) | (valid["total_amount_yuan"] > q99 * 3)).sum()
            )

    # ---------- 日期越界 ----------
    date_anomaly = 0
    if len(award) and award["publish_date"].notna().any():
        parsed = pd.to_datetime(award["publish_date"], errors="coerce")
        today = pd.Timestamp(date.today())
        date_anomaly = int(((parsed > today) | (parsed < pd.Timestamp("2020-01-01"))).sum())

    # ---------- 重复 ----------
    dup_url = int(link["detail_url"].duplicated().sum()) if len(link) else 0
    dup_content = 0
    if total_notices:
        hashed = notice[notice["content_hash"].notna()]
        dup_content = int(hashed["content_hash"].duplicated().sum())

    # ---------- 预算配对率 ----------
    paired = 0
    pair_base = 0
    if len(award):
        candidates = award[award["project_no"].notna() & (award["project_no"] != "")]
        pair_base = len(candidates)
        if pair_base and len(tender):
            paired = int(candidates["project_no"].isin(tender["project_no"]).sum())

    # ---------- 明细规模 ----------
    suppliers_per_notice = round(len(supplier) / len(award), 2) if len(award) else 0
    items_per_notice = round(len(item) / len(award), 2) if len(award) else 0
    with_credit = _pct(
        (supplier["credit_code"].notna() & (supplier["credit_code"].astype(str).str.len() == 18)).sum(),
        len(supplier),
    ) if len(supplier) else 0.0

    # ---------- 标题截断率（列表页限制） ----------
    truncated = _pct(notice["title"].astype(str).str.endswith(("…", "...")).sum(), total_notices) if total_notices else 0.0

    metrics = {
        "公告总数": total_notices,
        "中标公告数": len(award),
        "招标公告数": len(tender_notice),
        "供应商明细数": len(supplier),
        "商品明细数": len(item),
        "抓取成功率%": success_rate,
        "链接覆盖率%": coverage,
        "待抓链接数": pending,
        "抓取失败数": failed,
        "同URL重复数": dup_url,
        "同内容重复数": dup_content,
        "医疗设备公告数": int(award["is_medical"].fillna(0).sum()) if len(award) else 0,
        "带量采购公告数": int(award["is_volume_purchase"].fillna(0).sum()) if len(award) else 0,
        "预算配对率%": _pct(paired, pair_base),
        "配对样本数": pair_base,
        "金额校验样本数": amount_checked,
        "金额不一致数": amount_mismatch,
        "金额数量级异常": magnitude_outliers,
        "日期越界数": date_anomaly,
        "信用代码完整率%": with_credit,
        "平均供应商数": suppliers_per_notice,
        "平均商品明细数": items_per_notice,
        "标题截断率%": truncated,
    }
    for label, value in completeness.items():
        metrics[f"完整率-{label}%"] = value

    return {"metrics": metrics, "completeness": completeness, "frames": data}


def write_quality_report(result: dict, cfg: dict, out_dir: str | Path, run_id: str) -> Path:
    metrics = result["metrics"]
    out_path = Path(out_dir) / "quality_report.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    def status_of(key: str, ok: float, warn: float) -> str:
        value = metrics.get(key, 0) or 0
        if value >= ok:
            return "✅"
        return "⚠️" if value >= warn else "❌"

    lines = [
        f"# 数据质量报告",
        "",
        f"- 运行 ID：`{run_id}`",
        f"- 生成时间：{datetime.now():%Y-%m-%d %H:%M:%S}",
        f"- 数据源：{cfg['site']['base_url']}",
        f"- 公告总数：**{metrics['公告总数']}**（中标 {metrics['中标公告数']} / 招标 {metrics['招标公告数']}）",
        "",
        "## 一、抓取情况",
        "",
        "| 指标 | 数值 | 判断 |",
        "| --- | ---: | :---: |",
        f"| 抓取成功率 | {metrics['抓取成功率%']}% | {status_of('抓取成功率%', 95, 85)} |",
        f"| 链接覆盖率 | {metrics['链接覆盖率%']}%（已抓/已发现） | — |",
        f"| 待抓链接 | {metrics['待抓链接数']} | — |",
        f"| 抓取失败 | {metrics['抓取失败数']} | {'✅' if metrics['抓取失败数'] == 0 else '⚠️'} |",
        f"| 平均供应商数/公告 | {metrics['平均供应商数']} | — |",
        f"| 平均商品明细数/公告 | {metrics['平均商品明细数']} | — |",
        "",
        "## 二、字段完整率",
        "",
        "| 字段 | 完整率 | 判断 |",
        "| --- | ---: | :---: |",
    ]
    for label, value in result["completeness"].items():
        mark = "✅" if value >= 98 else ("⚠️" if value >= 90 else "❌")
        lines.append(f"| {label} | {value}% | {mark} |")

    lines += [
        "",
        "## 三、一致性与异常",
        "",
        "| 指标 | 数值 | 说明 |",
        "| --- | ---: | --- |",
        f"| 总金额 vs 供应商合计不一致 | {metrics['金额不一致数']} / {metrics['金额校验样本数']} | 容差 1%，超过即口径存疑 |",
        f"| 金额数量级异常 | {metrics['金额数量级异常']} | <1000 元或 >P99×3，多半是单位错误 |",
        f"| 日期越界 | {metrics['日期越界数']} | 未来日期或早于 2020 年 |",
        f"| 同 URL 重复 | {metrics['同URL重复数']} | 应为 0（主键约束） |",
        f"| 同内容重复 | {metrics['同内容重复数']} | 同一份正文挂在多个链接下 |",
        f"| 标题截断率 | {metrics['标题截断率%']}% | 列表页标题被省略号截断 |",
        f"| 信用代码完整率 | {metrics['信用代码完整率%']}% | 18 位统一社会信用代码 |",
        "",
        "## 四、口径与配对",
        "",
        "| 指标 | 数值 | 说明 |",
        "| --- | ---: | --- |",
        f"| 医疗设备公告 | {metrics['医疗设备公告数']} | 关键词命中（含少量误判，需人工抽查） |",
        f"| 带量采购公告 | {metrics['带量采购公告数']} | 已单列标签，未混入常规统计 |",
        f"| 预算配对率 | {metrics['预算配对率%']}% | 分母 {metrics['配对样本数']} 条有项目编号的中标公告 |",
        "",
        "## 五、结论与已知局限",
        "",
    ]

    # 自动生成人话结论
    conclusions = []
    if metrics["抓取成功率%"] < 95:
        conclusions.append(f"抓取成功率仅 {metrics['抓取成功率%']}%，需检查失败原因（见日志 failed 记录）。")
    if metrics["金额不一致数"]:
        conclusions.append(
            f"有 {metrics['金额不一致数']} 条公告的总金额与供应商明细合计不符，报告中的规模指标按「总金额」口径计算。"
        )
    if metrics["预算配对率%"] < 60:
        conclusions.append(
            f"预算配对率 {metrics['预算配对率%']}%，折扣率结论只能作为子集分析，不能外推到全量。"
        )
    if metrics["标题截断率%"] > 5:
        conclusions.append("部分标题取自列表页且被截断，正文标题更可靠（解析优先使用详情页标题）。")
    if not conclusions:
        conclusions.append("各项指标均在可接受范围。")
    lines += [f"- {item}" for item in conclusions]
    lines += [
        "",
        "> 口径提示：本报告所有金额单位为**元**；集中度按**中标金额**计算，笔数作辅助参考。",
    ]

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


def metrics_for_db(result: dict) -> list[tuple[str, float, str]]:
    return [(name, float(value or 0), "") for name, value in result["metrics"].items()]
