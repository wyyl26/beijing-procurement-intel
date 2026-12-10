"""流水线：把「翻列表 → 抓详情 → 解析入库 → 质检 → 出报告」串起来。

每一步都可以单独跑，因为它们之间只通过数据库和文件系统通信。
这样调试时不用每次从头跑一遍。
"""

from __future__ import annotations

import logging
import sqlite3
from datetime import datetime
from pathlib import Path

from .adapters import get_adapter
from .adapters.beijing import extract_method, strip_method_prefix
from .http_client import HttpClient, url_hash
from .store import db
from .transform import classify
from .transform import quality as quality_mod

log = logging.getLogger("market_intel.pipeline")


def _client(cfg: dict) -> HttpClient:
    return HttpClient(cfg, logging.getLogger("market_intel.http"))


def _adapter(cfg: dict):
    return get_adapter(cfg["site"].get("adapter", "beijing_ccgp"))


def raw_path_for(cfg: dict, column_code: str, list_date: str, url: str) -> Path:
    """原始文件按「栏目/年-月/哈希.html」存放，方便按时间清理或归档。"""
    month = (list_date or "")[:7] if list_date else datetime.now().strftime("%Y-%m")
    return Path(cfg["storage"]["raw_dir"]) / column_code / month / f"{url_hash(url, 16)}.html"


# --------------------------------------------------------------------------
# 第一步：翻列表，收集详情页链接
# --------------------------------------------------------------------------
def crawl_list(
    cfg: dict,
    conn: sqlite3.Connection,
    *,
    max_pages: int = 0,
    stop_before: str | None = None,
    client: HttpClient | None = None,
) -> dict:
    adapter = _adapter(cfg)
    client = client or _client(cfg)
    base_url = cfg["site"]["base_url"]
    stop_before = stop_before or cfg["fetch"].get("stop_before_date")

    pages = 0
    links_found = 0
    per_column: dict[str, int] = {}

    for column in cfg["enabled_columns"]:
        code = column["code"]
        page = 1
        column_links = 0
        while True:
            url = client.url_for(adapter.list_url(column, page))
            result = client.get(url)
            if not result.ok:
                log.error("列表页失败 %s：%s", url, result.error)
                break

            parsed = adapter.parse_list(result.text, code, base_url)
            rows = [
                {
                    "detail_url": item.href,
                    "column_code": code,
                    "level": column.get("level", ""),
                    "kind": column["kind"],
                    "list_title": item.title,
                    "list_date": item.publish_date,
                }
                for item in parsed.items
            ]
            added = db.add_links(conn, rows)
            pages += 1
            links_found += added
            column_links += added
            log.info(
                "列表 %s 第 %d/%d 页：%d 条，新增 %d",
                column["label"], page, parsed.total_pages or page, len(rows), added,
            )

            if not rows:
                break
            if stop_before:
                dates = sorted(r["list_date"] for r in rows if r["list_date"])
                if dates and dates[0] < stop_before:
                    log.info("到达时间下界 %s（本页最早 %s），停止翻页", stop_before, dates[0])
                    break
            if max_pages and page >= max_pages:
                log.info("达到页数上限 %d，停止", max_pages)
                break
            if parsed.total_pages and page >= parsed.total_pages:
                break
            page += 1

        per_column[code] = column_links

    log.info("列表采集完成：%d 页，新增链接 %d 条", pages, links_found)
    return {"pages": pages, "links_found": links_found, "per_column": per_column, "stats": client.stats}


# --------------------------------------------------------------------------
# 第二步：抓详情页原文
# --------------------------------------------------------------------------
def crawl_detail(
    cfg: dict,
    conn: sqlite3.Connection,
    *,
    limit: int = 0,
    column: str | None = None,
    client: HttpClient | None = None,
) -> dict:
    client = client or _client(cfg)
    rows = list(db.pending_links(conn, limit=0, column=column))
    if limit and len(rows) > limit:
        if column:
            rows = rows[:limit]
        else:
            # 抽样时按栏目轮流取，避免"只抓到某一个栏目"造成样本偏差
            buckets: dict[str, list] = {}
            for row in rows:
                buckets.setdefault(row["column_code"], []).append(row)
            picked = []
            while len(picked) < limit and any(buckets.values()):
                for code in list(buckets):
                    if buckets[code] and len(picked) < limit:
                        picked.append(buckets[code].pop(0))
            rows = picked
    log.info("待抓详情 %d 条", len(rows))

    fetched = 0
    failed = 0
    slow_streak = 0
    stopped_reason = ""
    for idx, row in enumerate(rows, start=1):
        path = raw_path_for(cfg, row["column_code"], row["list_date"], row["detail_url"])
        result = client.get(row["detail_url"], save_to=path)
        if result.ok:
            db.mark_link(conn, row["detail_url"], "done", raw_path=str(path), bump_attempt=True)
            fetched += 1
            # 自我保护：站点变慢通常意味着限流，继续抓只会更糟
            slow_streak = slow_streak + 1 if result.elapsed_ms > 5000 else 0
        else:
            db.mark_link(conn, row["detail_url"], "failed", error=result.error, bump_attempt=True)
            failed += 1
            log.warning("详情失败 %s：%s", row["detail_url"], result.error)
        if idx % 20 == 0:
            log.info("进度 %d/%d（成功 %d，失败 %d）", idx, len(rows), fetched, failed)
        if slow_streak >= 10:
            stopped_reason = "slow_site"
            log.warning(
                "连续 %d 页响应超过 5 秒，判定站点已限流，主动停止本轮抓取（已抓 %d 条）",
                slow_streak, fetched,
            )
            break

    log.info("详情抓取完成：成功 %d，失败 %d", fetched, failed)
    return {"fetched": fetched, "failed": failed, "stats": client.stats, "stopped_reason": stopped_reason}


# --------------------------------------------------------------------------
# 第三步：解析入库
# --------------------------------------------------------------------------
def parse_all(cfg: dict, conn: sqlite3.Connection, *, limit: int = 0) -> dict:
    adapter = _adapter(cfg)
    base_url = cfg["site"]["base_url"]
    analysis_cfg = cfg["analysis"]

    sql = "SELECT * FROM link_pool WHERE status='done' AND raw_path IS NOT NULL ORDER BY list_date DESC"
    if limit:
        sql += f" LIMIT {int(limit)}"
    rows = conn.execute(sql).fetchall()
    log.info("待解析 %d 条", len(rows))

    parsed = 0
    skipped = 0
    failed = 0
    for row in rows:
        try:
            html = Path(row["raw_path"]).read_text(encoding="utf-8", errors="replace")
            data = adapter.parse_detail(
                html, row["detail_url"], fallback_title=row["list_title"] or "", base_url=base_url
            )
        except Exception as exc:  # 单条解析失败不能拖垮整批
            failed += 1
            log.error("解析失败 %s：%s", row["detail_url"], exc)
            continue

        notice_id = url_hash(row["detail_url"], 16)
        is_medical, hits = classify.is_medical(
            data.get("title", ""), data.get("project_name", ""), data.get("purchaser", ""), analysis_cfg
        )
        is_volume = classify.is_volume_purchase(
            data.get("title", ""), data.get("project_name", ""), analysis_cfg=analysis_cfg
        )

        notice = {
            "notice_id": notice_id,
            "url": row["detail_url"],
            "column_code": row["column_code"],
            "level": row["level"],
            "kind": row["kind"],
            "title": strip_method_prefix(data.get("title") or row["list_title"]),
            "project_no": data.get("project_no"),
            "project_name": data.get("project_name"),
            "publish_date": row["list_date"],
            "award_date": data["award_date"].isoformat() if data.get("award_date") else None,
            "tender_publish_date": data["tender_publish_date"].isoformat() if data.get("tender_publish_date") else None,
            "total_amount_yuan": data.get("total_amount_yuan"),
            "total_amount_text": data.get("total_amount_text"),
            "budget_yuan": data.get("budget_yuan"),
            "budget_text": data.get("budget_text"),
            "purchaser": data.get("purchaser"),
            "agency": data.get("agency"),
            "method": extract_method(row["list_title"] or data.get("title") or ""),
            "package_nos": data.get("package_nos") or [],
            "supplier_count": len(data.get("suppliers") or []),
            "item_count": len(data.get("items") or []),
            "attachment_count": len(data.get("attachments") or []),
            "is_medical": 1 if is_medical else 0,
            "is_volume_purchase": 1 if is_volume else 0,
            "content_hash": data.get("content_hash"),
            "body_text_len": data.get("body_text_len"),
            "raw_path": row["raw_path"],
            "missing_fields": data.get("missing") or [],
            "parse_version": db.PARSE_VERSION,
        }

        db.upsert_notice(conn, notice, commit=False)
        if row["kind"] == "award":
            db.replace_suppliers(conn, notice_id, data.get("suppliers") or [], commit=False)
            db.replace_items(conn, notice_id, data.get("items") or [], commit=False)
        if row["kind"] == "tender" and notice["project_no"] and (data.get("budget_yuan") or data.get("budget_text")):
            db.upsert_tender_budget(
                conn,
                {
                    "project_no": notice["project_no"],
                    "notice_id": notice_id,
                    "title": notice["title"],
                    "purchaser": notice["purchaser"],
                    "budget_yuan": data.get("budget_yuan"),
                    "budget_text": data.get("budget_text"),
                    "publish_date": notice["publish_date"],
                    "url": row["detail_url"],
                },
                commit=False,
            )
        parsed += 1
        if parsed % 50 == 0:
            conn.commit()
        if not data.get("suppliers") and row["kind"] == "award":
            skipped += 1

    log.info("解析完成：成功 %d，无供应商明细 %d，失败 %d", parsed, skipped, failed)
    conn.commit()
    return {"parsed": parsed, "skipped": skipped, "failed": failed}


# --------------------------------------------------------------------------
# 第四步、第五步
# --------------------------------------------------------------------------
def run_quality(cfg: dict, conn: sqlite3.Connection, run_id: str) -> dict:
    result = quality_mod.compute_quality(conn, cfg)
    quality_mod.write_quality_report(result, cfg, cfg["report"]["out_dir"], run_id)
    db.save_quality(conn, run_id, quality_mod.metrics_for_db(result))
    log.info("质量报告已生成：%s", Path(cfg["report"]["out_dir"]) / "quality_report.md")
    return result


def run_report(cfg: dict, conn: sqlite3.Connection, run_id: str, quality: dict | None = None) -> dict:
    from .analyze import metrics as metrics_mod
    from .analyze import report as report_mod

    quality = quality or quality_mod.compute_quality(conn, cfg)
    analysis = metrics_mod.build_analysis(conn, cfg)
    paths = report_mod.write_reports(conn, cfg, analysis, quality, run_id)
    log.info("报告已生成：%s", paths["html"])
    return {"paths": paths, "analysis": analysis}


def run_all(cfg: dict, conn: sqlite3.Connection, *, max_pages: int = 0, limit: int = 0) -> dict:
    run_id = db.new_run_id()
    db.start_run(conn, run_id, "all")
    list_result = crawl_list(cfg, conn, max_pages=max_pages)
    detail_result = crawl_detail(cfg, conn, limit=limit)
    parse_result = parse_all(cfg, conn, limit=limit if limit else 0)
    quality = run_quality(cfg, conn, run_id)
    report = run_report(cfg, conn, run_id, quality)
    db.finish_run(
        conn,
        run_id,
        pages=list_result["pages"],
        links_found=list_result["links_found"],
        fetched=detail_result["fetched"],
        parsed=parse_result["parsed"],
        failed=detail_result["failed"],
    )
    return {
        "run_id": run_id,
        "list": list_result,
        "detail": detail_result,
        "parse": parse_result,
        "quality": quality["metrics"],
        "paths": report["paths"],
    }
