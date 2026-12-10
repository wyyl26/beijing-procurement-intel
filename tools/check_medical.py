"""只读查看进度与医疗设备样本（不写库，可在抓取进行中运行）。"""
import sqlite3

conn = sqlite3.connect("file:data/market.db?mode=ro", uri=True)

print("已抓详情:", conn.execute("SELECT COUNT(*) FROM link_pool WHERE status='done'").fetchone()[0])
print(
    "其中招标:",
    conn.execute(
        "SELECT COUNT(*) FROM link_pool WHERE status='done' AND column_code='sj_tender'"
    ).fetchone()[0],
)

print("\n医疗设备样本（前 10 条）:")
for row in conn.execute("SELECT title, purchaser, total_amount_yuan FROM notice WHERE is_medical=1 LIMIT 10"):
    print(f"  {(row[2] or 0):>12,} | {(row[1] or '')[:18]} | {(row[0] or '')[:44]}")

print("\n可能误判（标题含'信息'且被判医疗）:")
for row in conn.execute(
    "SELECT title FROM notice WHERE is_medical=1 AND (title LIKE '%信息%' OR title LIKE '%软件%') LIMIT 5"
):
    print("  ", row[0][:60])
