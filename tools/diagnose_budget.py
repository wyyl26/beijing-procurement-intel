"""检查 tender_budget 表为什么没参与配对。"""
import sqlite3

conn = sqlite3.connect("file:data/market.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row

print("tender_budget 行数:", conn.execute("SELECT COUNT(*) FROM tender_budget").fetchone()[0])
print("其中 budget_yuan 非空:", conn.execute("SELECT COUNT(*) FROM tender_budget WHERE budget_yuan IS NOT NULL").fetchone()[0])
print("其中 budget_yuan 为空:", conn.execute("SELECT COUNT(*) FROM tender_budget WHERE budget_yuan IS NULL").fetchone()[0])

print("\n样例:")
for row in conn.execute("SELECT project_no, budget_yuan, budget_text FROM tender_budget LIMIT 5"):
    print("  ", row["project_no"], "|", row["budget_yuan"], "|", row["budget_text"])

print("\n招标公告里 budget 字段情况:")
print("  notice 表 tender 且 budget_yuan 非空:",
      conn.execute("SELECT COUNT(*) FROM notice WHERE kind='tender' AND budget_yuan IS NOT NULL").fetchone()[0])
print("  notice 表 tender 且 budget_text 非空:",
      conn.execute("SELECT COUNT(*) FROM notice WHERE kind='tender' AND budget_text IS NOT NULL").fetchone()[0])

print("\n交集测试:")
row = conn.execute(
    """
    SELECT COUNT(*) FROM notice n
    JOIN tender_budget t ON t.project_no = n.project_no
    WHERE n.kind='award' AND n.total_amount_yuan IS NOT NULL AND t.budget_yuan > 0
    """
).fetchone()
print("  可计算折扣率的行数:", row[0])
