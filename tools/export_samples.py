"""导出可提交到 Git 的样本数据（最多 200 行），避免仓库被全量数据撑大。

用法：python tools/export_samples.py
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "market.db"
OUT = ROOT / "data" / "samples"
LIMIT = 200


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB)

    notices = pd.read_sql_query(
        """
        SELECT notice_id, publish_date, level, title, purchaser, project_no,
               total_amount_yuan, method, supplier_count, item_count,
               is_medical, is_volume_purchase, url
          FROM notice ORDER BY publish_date DESC, total_amount_yuan DESC LIMIT ?
        """,
        conn,
        params=(LIMIT,),
    )
    notices.to_csv(OUT / "notices_sample.csv", index=False, encoding="utf-8-sig")

    ids = tuple(notices["notice_id"].tolist())
    if ids:
        placeholders = ",".join("?" * len(ids))
        suppliers = pd.read_sql_query(
            f"SELECT * FROM award_supplier WHERE notice_id IN ({placeholders}) LIMIT ?",
            conn,
            params=(*ids, LIMIT * 3),
        )
        suppliers.to_csv(OUT / "suppliers_sample.csv", index=False, encoding="utf-8-sig")

        items = pd.read_sql_query(
            f"SELECT * FROM award_item WHERE notice_id IN ({placeholders}) LIMIT ?",
            conn,
            params=(*ids, LIMIT * 3),
        )
        items.to_csv(OUT / "items_sample.csv", index=False, encoding="utf-8-sig")

    print(f"已导出样本到 {OUT}")
    print(f"  公告 {len(notices)} 行")


if __name__ == "__main__":
    main()
