"""测一下当前详情页的响应耗时，判断是站点慢还是程序卡住。"""
import sqlite3
import time
import urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/122.0 Safari/537.36"
conn = sqlite3.connect("file:data/market.db?mode=ro", uri=True)
rows = conn.execute(
    "SELECT detail_url FROM link_pool WHERE status='pending' ORDER BY list_date DESC LIMIT 3"
).fetchall()

for (url,) in rows:
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = resp.read()
        print(f"{(time.monotonic()-t0)*1000:7.0f} ms  200  {len(body):>7} B  {url[-46:]}")
    except Exception as exc:
        print(f"{(time.monotonic()-t0)*1000:7.0f} ms  ERR  {type(exc).__name__}: {exc}")
    time.sleep(1)
