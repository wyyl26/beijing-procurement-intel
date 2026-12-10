"""数据库读写：所有 SQL 都收在这里，别的模块不直接写 SQL。

两条原则：
1. 写入用 upsert（存在就更新），保证同一个脚本跑两遍不会出现两份数据；
2. 明细表整体替换（先删后插），避免残留旧明细。
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
PARSE_VERSION = "v1"


def connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()


# --------------------------------------------------------------------------
# 链接池
# --------------------------------------------------------------------------
def add_links(conn: sqlite3.Connection, rows: list[dict]) -> int:
    """把列表页发现的公告放进池子，重复的自动忽略。返回新增条数。"""
    if not rows:
        return 0
    before = conn.total_changes
    conn.executemany(
        """
        INSERT OR IGNORE INTO link_pool
            (detail_url, column_code, level, kind, list_title, list_date)
        VALUES (:detail_url, :column_code, :level, :kind, :list_title, :list_date)
        """,
        rows,
    )
    conn.commit()
    return conn.total_changes - before


def pending_links(
    conn: sqlite3.Connection,
    limit: int = 0,
    kind: str | None = None,
    column: str | None = None,
) -> list[sqlite3.Row]:
    sql = "SELECT * FROM link_pool WHERE status IN ('pending','failed')"
    params: list = []
    if kind:
        sql += " AND kind = ?"
        params.append(kind)
    if column:
        sql += " AND column_code = ?"
        params.append(column)
    sql += " ORDER BY list_date DESC, detail_url"
    if limit > 0:
        sql += f" LIMIT {int(limit)}"
    return conn.execute(sql, params).fetchall()


def mark_link(
    conn: sqlite3.Connection,
    url: str,
    status: str,
    *,
    error: str | None = None,
    raw_path: str | None = None,
    bump_attempt: bool = False,
) -> None:
    conn.execute(
        """
        UPDATE link_pool
           SET status = ?, last_error = ?, raw_path = COALESCE(?, raw_path),
               attempts = attempts + ?, updated_at = datetime('now','localtime')
         WHERE detail_url = ?
        """,
        (status, error, raw_path, 1 if bump_attempt else 0, url),
    )
    conn.commit()


def link_status_counts(conn: sqlite3.Connection) -> dict[str, int]:
    rows = conn.execute("SELECT status, COUNT(*) AS n FROM link_pool GROUP BY status").fetchall()
    return {r["status"]: r["n"] for r in rows}


# --------------------------------------------------------------------------
# 公告
# --------------------------------------------------------------------------
NOTICE_FIELDS = [
    "notice_id", "url", "column_code", "level", "kind", "title",
    "project_no", "project_name", "publish_date", "award_date", "tender_publish_date",
    "total_amount_yuan", "total_amount_text", "budget_yuan", "budget_text",
    "purchaser", "agency", "method", "package_nos",
    "supplier_count", "item_count", "attachment_count",
    "is_medical", "is_volume_purchase",
    "content_hash", "body_text_len", "raw_path", "missing_fields", "parse_version",
]


def upsert_notice(conn: sqlite3.Connection, notice: dict, commit: bool = True) -> None:
    data = {field: notice.get(field) for field in NOTICE_FIELDS}
    # 列表型字段统一转成逗号分隔字符串（空列表也要转，否则 sqlite 无法绑定）
    for field in ("package_nos", "missing_fields"):
        value = data.get(field)
        if isinstance(value, (list, tuple)):
            data[field] = ",".join(str(x) for x in value)
    data["parse_version"] = data.get("parse_version") or PARSE_VERSION

    placeholders = ", ".join(f":{field}" for field in NOTICE_FIELDS)
    updates = ", ".join(
        f"{field}=excluded.{field}" for field in NOTICE_FIELDS if field != "notice_id"
    )
    conn.execute(
        f"INSERT INTO notice ({', '.join(NOTICE_FIELDS)}) VALUES ({placeholders}) "
        f"ON CONFLICT(notice_id) DO UPDATE SET {updates}",
        data,
    )
    if commit:
        conn.commit()


def replace_suppliers(conn: sqlite3.Connection, notice_id: str, suppliers: list[dict], commit: bool = True) -> None:
    conn.execute("DELETE FROM award_supplier WHERE notice_id = ?", (notice_id,))
    if suppliers:
        conn.executemany(
            """
            INSERT INTO award_supplier
                (notice_id, seq, supplier_name, supplier_address, credit_code,
                 amount_yuan, amount_text, score)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    notice_id, idx, item.get("name"), item.get("address"),
                    item.get("credit_code"), item.get("amount_yuan"),
                    item.get("amount_text"), item.get("score"),
                )
                for idx, item in enumerate(suppliers, start=1)
            ],
        )
    if commit:
        conn.commit()


def replace_items(conn: sqlite3.Connection, notice_id: str, items: list[dict], commit: bool = True) -> None:
    conn.execute("DELETE FROM award_item WHERE notice_id = ?", (notice_id,))
    if items:
        conn.executemany(
            """
            INSERT INTO award_item
                (notice_id, seq, supplier, item_name, spec, quantity,
                 unit_price_yuan, total_price_yuan, note)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    notice_id, idx, item.get("supplier"), item.get("item_name"),
                    item.get("spec"), item.get("quantity"), item.get("unit_price_yuan"),
                    item.get("total_price_yuan"), item.get("note"),
                )
                for idx, item in enumerate(items, start=1)
            ],
        )
    if commit:
        conn.commit()


def upsert_tender_budget(conn: sqlite3.Connection, row: dict, commit: bool = True) -> None:
    conn.execute(
        """
        INSERT INTO tender_budget
            (project_no, notice_id, title, purchaser, budget_yuan, budget_text, publish_date, url)
        VALUES (:project_no, :notice_id, :title, :purchaser, :budget_yuan, :budget_text, :publish_date, :url)
        ON CONFLICT(project_no) DO UPDATE SET
            notice_id=excluded.notice_id,
            budget_yuan=COALESCE(excluded.budget_yuan, tender_budget.budget_yuan),
            budget_text=COALESCE(excluded.budget_text, tender_budget.budget_text),
            publish_date=COALESCE(excluded.publish_date, tender_budget.publish_date),
            url=excluded.url
        """,
        row,
    )
    if commit:
        conn.commit()


# --------------------------------------------------------------------------
# 运行记录
# --------------------------------------------------------------------------
def new_run_id() -> str:
    return f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:4]}"


def start_run(conn: sqlite3.Connection, run_id: str, stage: str) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO crawl_run (run_id, started_at, stage) VALUES (?, datetime('now','localtime'), ?)",
        (run_id, stage),
    )
    conn.commit()


def finish_run(conn: sqlite3.Connection, run_id: str, **counters) -> None:
    fields = ["pages", "links_found", "fetched", "parsed", "failed"]
    values = {f: int(counters.get(f, 0) or 0) for f in fields}
    conn.execute(
        """
        UPDATE crawl_run
           SET finished_at = datetime('now','localtime'),
               pages = ?, links_found = ?, fetched = ?, parsed = ?, failed = ?,
               notes = ?
         WHERE run_id = ?
        """,
        (
            values["pages"], values["links_found"], values["fetched"],
            values["parsed"], values["failed"], counters.get("notes"), run_id,
        ),
    )
    conn.commit()


def save_quality(conn: sqlite3.Connection, run_id: str, metrics: list[tuple[str, float, str]]) -> None:
    conn.execute("DELETE FROM quality_snapshot WHERE run_id = ?", (run_id,))
    conn.executemany(
        "INSERT INTO quality_snapshot (run_id, metric, value, note) VALUES (?, ?, ?, ?)",
        [(run_id, name, value, note) for name, value, note in metrics],
    )
    conn.commit()
