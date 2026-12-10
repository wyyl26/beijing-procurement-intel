"""排查预算配对率异常（一次性工具）。"""
import sqlite3

conn = sqlite3.connect("data/market.db")
conn.row_factory = sqlite3.Row

print("tender_budget 行数:", conn.execute("SELECT COUNT(*) FROM tender_budget").fetchone()[0])
print("tender 公告数:", conn.execute("SELECT COUNT(*) FROM notice WHERE kind='tender'").fetchone()[0])

print("\n招标公告样例（project_no / budget）:")
for row in conn.execute(
    "SELECT project_no, budget_yuan, budget_text, title FROM notice WHERE kind='tender' LIMIT 6"
):
    print(f"  {row['project_no']!r:40} {row['budget_yuan']} | {row['budget_text']!r} | {(row['title'] or '')[:26]}")

print("\n中标公告样例:")
for row in conn.execute(
    "SELECT project_no, total_amount_yuan, title FROM notice WHERE kind='award' LIMIT 6"
):
    print(f"  {row['project_no']!r:40} {row['total_amount_yuan']} | {(row['title'] or '')[:26]}")

print("\n两边项目编号是否有交集:")
award = {r[0] for r in conn.execute("SELECT project_no FROM notice WHERE kind='award' AND project_no IS NOT NULL")}
tender = {r[0] for r in conn.execute("SELECT project_no FROM notice WHERE kind='tender' AND project_no IS NOT NULL")}
print(f"  award {len(award)} 个, tender {len(tender)} 个, 交集 {len(award & tender)} 个")
print("  交集样例:", list(award & tender)[:5])
print("  招标编号样例:", list(tender)[:5])

print("\n日期范围:")
for kind in ("award", "tender"):
    row = conn.execute(
        "SELECT MIN(publish_date), MAX(publish_date) FROM notice WHERE kind=?", (kind,)
    ).fetchone()
    print(f"  {kind}: {row[0]} ~ {row[1]}")
