"""查看数据库里的实际内容，人工核对解析质量（一次性工具）。"""
import sqlite3

conn = sqlite3.connect("data/market.db")
conn.row_factory = sqlite3.Row

print("== 公告（按金额降序前 10）==")
for row in conn.execute(
    "SELECT title, purchaser, total_amount_yuan, method, supplier_count, item_count, is_medical "
    "FROM notice ORDER BY total_amount_yuan DESC LIMIT 10"
):
    print(
        f"{(row['total_amount_yuan'] or 0):>12,} | s={row['supplier_count']} i={row['item_count']} "
        f"| med={row['is_medical']} | {(row['purchaser'] or '')[:20]} | {(row['title'] or '')[:40]}"
    )

print("\n== 明细数分布 ==")
for row in conn.execute(
    "SELECT item_count, COUNT(*) n FROM notice GROUP BY item_count ORDER BY item_count"
):
    print(f"  明细 {row['item_count']:>3} 条的公告：{row['n']} 个")

print("\n== 供应商样例 ==")
for row in conn.execute("SELECT * FROM award_supplier LIMIT 5"):
    print(f"  {row['supplier_name'][:30]} | {row['credit_code']} | {row['amount_yuan']} | 分={row['score']}")

print("\n== 商品明细样例 ==")
for row in conn.execute("SELECT * FROM award_item LIMIT 5"):
    print(f"  {row['item_name'][:20]} | {row['spec']} | qty={row['quantity']} | {row['unit_price_yuan']}")

print("\n== 分类统计 ==")
for row in conn.execute(
    "SELECT level, kind, COUNT(*) n, SUM(total_amount_yuan) amt FROM notice GROUP BY level, kind"
):
    print(f"  {row['level']} {row['kind']}: {row['n']} 条, {row['amt'] or 0:,} 元")
