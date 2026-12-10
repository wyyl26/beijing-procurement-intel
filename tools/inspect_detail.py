"""检查详情页 HTML 结构，为写解析器做准备（一次性工具）。"""
import re
from pathlib import Path

html = Path("probe/detail_1.htm").read_text(encoding="utf-8", errors="replace")

for kw in ["项目编号", "总中标", "供应商名称", "统一社会信用代码", "代理机构", "主要标的", "公告日期", "采购人"]:
    i = html.find(kw)
    print("=" * 30, kw, "at", i)
    if i > 0:
        seg = html[max(0, i - 500): i + 500]
        seg = re.sub(r"\s+", " ", seg)
        print(seg)
    print()

# 打印所有 <table> 的 class 与行数，判断结构
print("=" * 30, "TABLES")
for m in re.finditer(r"<table[^>]*>", html):
    tag = m.group(0)
    print(tag[:160])
