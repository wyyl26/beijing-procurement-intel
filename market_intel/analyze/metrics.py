"""分析指标：把清洗后的数据算成能写进报告的结论。

口径约定（写在报告里，避免"数字对不上"）：
- 金额一律为「元」
- 集中度按「中标金额」计算，CR5 = 前 5 名份额之和，HHI = 份额百分比的平方和（0–10000）
- "医疗设备"是关键词 + 采购人的并集判定，允许人工复核
- 带量采购单独标注，不混入常规口径
"""

from __future__ import annotations

import sqlite3

import pandas as pd

from ..transform.normalize import month_key


def load_frames(conn: sqlite3.Connection) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    notices = pd.read_sql_query("SELECT * FROM notice WHERE kind='award'", conn)
    suppliers = pd.read_sql_query("SELECT * FROM award_supplier", conn)
    tender = pd.read_sql_query("SELECT * FROM tender_budget", conn)
    return notices, suppliers, tender


def _entity_key(df: pd.DataFrame) -> pd.Series:
    """企业主体：优先用统一信用代码，没有才退回名称（同名不同公司会分不开）。"""
    credit = df["credit_code"].fillna("").astype(str).str.strip()
    name = df["supplier_name"].fillna("").astype(str).str.strip()
    return credit.where(credit.str.len() == 18, name)


def concentration(suppliers: pd.DataFrame, top_n: int = 5) -> dict:
    """CR5 与 HHI。金额口径为主，笔数为辅。"""
    if suppliers.empty or suppliers["amount_yuan"].notna().sum() == 0:
        return {"cr": 0.0, "hhi": 0.0, "top": [], "total_amount": 0, "entity_count": 0}

    df = suppliers.dropna(subset=["amount_yuan"]).copy()
    df = df[df["amount_yuan"] > 0]
    df["entity"] = _entity_key(df)
    grouped = df.groupby("entity").agg(
        amount=("amount_yuan", "sum"),
        notices=("notice_id", "nunique"),
        name=("supplier_name", "first"),
    )
    total = float(grouped["amount"].sum())
    if total <= 0:
        return {"cr": 0.0, "hhi": 0.0, "top": [], "total_amount": 0, "entity_count": 0}

    grouped["share_pct"] = grouped["amount"] / total * 100
    grouped = grouped.sort_values("amount", ascending=False)

    cr = float(grouped["share_pct"].head(top_n).sum())
    hhi = float((grouped["share_pct"] ** 2).sum())

    top = [
        {
            "name": row["name"],
            "amount": float(row["amount"]),
            "share": float(row["share_pct"]),
            "notices": int(row["notices"]),
        }
        for _, row in grouped.head(top_n).iterrows()
    ]
    return {
        "cr": round(cr, 2),
        "hhi": round(hhi, 1),
        "top": top,
        "total_amount": total,
        "entity_count": int(len(grouped)),
    }


def hhi_label(hhi: float) -> str:
    if hhi >= 2500:
        return "高度集中"
    if hhi >= 1500:
        return "中度集中"
    return "竞争较充分"


def overview(notices: pd.DataFrame, suppliers: pd.DataFrame) -> dict:
    if notices.empty:
        return {
            "notices": 0, "amount": 0, "suppliers": 0, "buyers": 0,
            "avg_amount": 0, "median_amount": 0, "max_amount": 0,
        }
    amounts = notices["total_amount_yuan"].dropna()
    amounts = amounts[amounts > 0]
    return {
        "notices": int(len(notices)),
        "amount": float(amounts.sum()),
        "suppliers": int(suppliers["supplier_name"].nunique()) if not suppliers.empty else 0,
        "buyers": int(notices["purchaser"].nunique()),
        "avg_amount": float(amounts.mean()) if len(amounts) else 0,
        "median_amount": float(amounts.median()) if len(amounts) else 0,
        "max_amount": float(amounts.max()) if len(amounts) else 0,
    }


def monthly(notices: pd.DataFrame) -> list[dict]:
    if notices.empty:
        return []
    df = notices.dropna(subset=["publish_date"]).copy()
    if df.empty:
        return []
    df["month"] = df["publish_date"].map(month_key)
    grouped = df.groupby("month").agg(
        notices=("notice_id", "count"),
        amount=("total_amount_yuan", "sum"),
    ).sort_index()
    return [
        {"month": month, "notices": int(row["notices"]), "amount": float(row["amount"] or 0)}
        for month, row in grouped.iterrows()
    ]


def by_level(notices: pd.DataFrame) -> list[dict]:
    if notices.empty:
        return []
    grouped = notices.groupby(notices["level"].fillna("未标注")).agg(
        notices=("notice_id", "count"),
        amount=("total_amount_yuan", "sum"),
    ).sort_values("amount", ascending=False)
    return [
        {"level": level, "notices": int(row["notices"]), "amount": float(row["amount"] or 0)}
        for level, row in grouped.iterrows()
    ]


def by_category(notices: pd.DataFrame) -> list[dict]:
    if notices.empty or "category" not in notices:
        return []
    grouped = notices.groupby("category").agg(
        notices=("notice_id", "count"),
        amount=("total_amount_yuan", "sum"),
    ).sort_values("amount", ascending=False)
    return [
        {"category": cat, "notices": int(row["notices"]), "amount": float(row["amount"] or 0)}
        for cat, row in grouped.iterrows()
    ]


def by_method(notices: pd.DataFrame) -> list[dict]:
    if notices.empty or "method" not in notices:
        return []
    grouped = notices.groupby(notices["method"].fillna("未标注")).agg(
        notices=("notice_id", "count"),
        amount=("total_amount_yuan", "sum"),
    ).sort_values("notices", ascending=False)
    return [
        {"method": method, "notices": int(row["notices"]), "amount": float(row["amount"] or 0)}
        for method, row in grouped.iterrows()
    ]


def discount_analysis(notices: pd.DataFrame, tender: pd.DataFrame) -> dict:
    """中标价 / 预算价 = 折扣率。只在能配对上的子集里算。

    注意：notice 表自身也有 budget_yuan 列（中标公告为空），
    所以先把招标预算重命名，避免 merge 后取错列（这是一个真实踩过的坑）。
    """
    if notices.empty or tender.empty:
        return {"paired": 0, "candidates": 0, "median_rate": None, "avg_rate": None,
                "samples": [], "outliers": 0}

    candidates = notices[notices["project_no"].notna() & (notices["project_no"].astype(str) != "")]
    budget = tender[["project_no", "budget_yuan"]].rename(columns={"budget_yuan": "tender_budget_yuan"})
    merged = candidates.merge(budget, on="project_no", how="inner")
    merged = merged.dropna(subset=["total_amount_yuan", "tender_budget_yuan"])
    merged = merged[(merged["tender_budget_yuan"] > 0) & (merged["total_amount_yuan"] > 0)]
    if merged.empty:
        return {"paired": 0, "candidates": int(len(candidates)), "median_rate": None,
                "avg_rate": None, "samples": [], "outliers": 0}

    merged = merged.assign(rate=merged["total_amount_yuan"] / merged["tender_budget_yuan"])
    # 折扣率异常值：明显大于 1（中标价超预算）或小于 0.1 的先剔除，另行说明
    normal = merged[(merged["rate"] > 0.1) & (merged["rate"] <= 1.05)]
    samples = [
        {
            "title": str(row["title"])[:40],
            "budget": float(row["tender_budget_yuan"]),
            "award": float(row["total_amount_yuan"]),
            "rate": round(float(row["rate"]) * 100, 1),
        }
        for _, row in normal.sort_values("rate").head(10).iterrows()
    ]
    return {
        "paired": int(len(merged)),
        "candidates": int(len(candidates)),
        "median_rate": round(float(normal["rate"].median()) * 100, 1) if len(normal) else None,
        "avg_rate": round(float(normal["rate"].mean()) * 100, 1) if len(normal) else None,
        "samples": samples,
        "outliers": int(len(merged) - len(normal)),
    }


def build_analysis(conn: sqlite3.Connection, cfg: dict) -> dict:
    """产出一份完整的分析结果，供报告层使用。"""
    notices, suppliers, tender = load_frames(conn)
    top_n = int(cfg["analysis"].get("top_n", 5))

    if not notices.empty:
        notices = notices.copy()
        notices["category"] = notices.apply(
            lambda r: _category_of(r, cfg), axis=1
        )

    medical = notices[notices["is_medical"] == 1] if not notices.empty else notices
    medical_ids = set(medical["notice_id"]) if not medical.empty else set()
    medical_suppliers = suppliers[suppliers["notice_id"].isin(medical_ids)] if not suppliers.empty else suppliers

    date_min = date_max = None
    if not notices.empty:
        dates = notices["publish_date"].dropna().sort_values()
        if len(dates):
            date_min, date_max = str(dates.iloc[0]), str(dates.iloc[-1])

    return {
        "date_range": {"min": date_min, "max": date_max},
        "all": {
            "overview": overview(notices, suppliers),
            "by_level": by_level(notices),
            "by_category": sorted(by_category(notices), key=lambda x: x["amount"], reverse=True),
            "by_method": by_method(notices),
            "monthly": monthly(notices),
            "concentration": concentration(suppliers, top_n),
            # 折扣率用全量中标公告配对，样本更大；医疗设备子集单独给出
            "discount": discount_analysis(notices, tender),
        },
        "medical": {
            "overview": overview(medical, medical_suppliers),
            "by_level": by_level(medical),
            "monthly": monthly(medical),
            "concentration": concentration(medical_suppliers, top_n),
            "discount": discount_analysis(medical, tender),
            "volume_purchase": {
                "count": int((medical["is_volume_purchase"] == 1).sum()) if not medical.empty else 0,
                "amount": float(
                    medical.loc[medical["is_volume_purchase"] == 1, "total_amount_yuan"].sum()
                ) if not medical.empty else 0.0,
            },
        },
        "raw_counts": {
            "notices": int(len(notices)),
            "suppliers": int(len(suppliers)),
            "tender": int(len(tender)),
        },
    }


def _category_of(row, cfg: dict) -> str:
    from ..transform.classify import guess_category

    return guess_category(
        str(row.get("title") or ""),
        str(row.get("project_name") or ""),
        str(row.get("purchaser") or ""),
        cfg["analysis"],
    )
