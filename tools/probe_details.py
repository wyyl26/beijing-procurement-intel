"""抓 3 条不同类型的公告，打印表格结构，验证解析方案（一次性工具）。"""
import re
import time
import urllib.request
from pathlib import Path

import lxml.html as LH

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0 Safari/537.36"
BASE = "http://www.ccgp-beijing.gov.cn"
LIST = BASE + "/xxgg/sjxxgg/zbggs/A002004001002index_1.htm"
OUT = Path("probe")
OUT.mkdir(exist_ok=True)


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


html = get(LIST).decode("utf-8", "replace")
items = re.findall(
    r'<li><a href="([^"]+\.htm)"[^>]*>([^<]+)</a><span class="datetime"[^>]*>([\d-]+)</span>', html
)
print(f"列表条目 {len(items)} 条")
for i, (href, title, date) in enumerate(items[:6]):
    print(f"  [{i}] {date} {title[:50]}")

picks = [0, 1, 3]  # 医疗多包 / 磋商成交 / 单供应商服务
for idx in picks:
    href, title, date = items[idx]
    url = href if href.startswith("http") else "http:" + href
    raw = get(url)
    path = OUT / f"d{idx}.htm"
    path.write_bytes(raw)
    doc = LH.fromstring(raw.decode("utf-8", "replace"))
    print("\n" + "=" * 70)
    print(f"[{idx}] {title[:60]}  ({date})")
    print(f"    保存 {path}  {len(raw)} bytes")

    # 正文文本
    main = doc.get_element_by_id("mainText") if doc.get_element_by_id("mainText") is not None else doc
    text = main.text_content()
    for kw in ["项目编号", "总中标成交金额", "总中标", "成交金额"]:
        m = re.search(kw + r"[:：]\s*([^\n]{0,40})", text)
        if m:
            print(f"    命中 {kw}: {m.group(1)[:40]!r}")
            break

    tables = main.xpath(".//table")
    print(f"    表格数: {len(tables)}")
    for t_i, t in enumerate(tables):
        rows = t.xpath(".//tr")
        header = [c.text_content().strip() for c in rows[0].xpath("./th|./td")] if rows else []
        print(f"      表{t_i}: {len(rows)} 行, 表头={header[:8]}")
        if len(rows) > 1:
            first = [c.text_content().strip() for c in rows[1].xpath("./td")]
            print(f"             首行={[x[:24] for x in first[:8]]}")

    # 采购人 / 代理机构 / 附件
    seg = text[text.find("采购人信息"):] if "采购人信息" in text else ""
    m = re.search(r"名\s*称[:：]\s*([^\n]{2,40})", seg)
    print(f"    采购人: {m.group(1).strip() if m else '未匹配'}")
    m2 = re.search(r"采购代理机构信息([\s\S]{0,120})", text)
    if m2:
        m3 = re.search(r"名\s*称[:：]\s*([^\n]{2,40})", m2.group(1))
        print(f"    代理机构: {m3.group(1).strip() if m3 else '未匹配'}")
    att = re.findall(r'href="([^"]*content_file[^"]*)"[^>]*>([^<]{0,20})', text and raw.decode("utf-8", "replace"))
    print(f"    附件: {att}")
    time.sleep(1.2)
