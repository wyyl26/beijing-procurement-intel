"""HTTP 客户端：所有请求都从这里出去。

这一层集中解决四件事，避免散落在业务代码里：
1. 限速（两次请求之间至少间隔 delay 秒）
2. 重试 + 指数退避（网络抖动、5xx、429 才重试，404 不重试）
3. 编码识别（UTF-8 / GB18030，中文站点常见两种）
4. 原始响应落盘（抓到什么就存什么，方便回溯和重跑解析）

用标准库 urllib 实现，零第三方依赖；将来要换 requests / httpx，
只需要替换本文件，其他层不用动。
"""

from __future__ import annotations

import hashlib
import logging
import time
import urllib.robotparser
from dataclasses import dataclass, field
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlparse
from urllib.request import HTTPCookieProcessor, Request, build_opener
from http.cookiejar import CookieJar

RETRY_STATUS = {429, 500, 502, 503, 504}


@dataclass
class FetchResult:
    """一次请求的结果。ok=False 时靠 error 说明原因。"""

    url: str
    ok: bool
    status: int | None = None
    text: str = ""
    raw: bytes = b""
    elapsed_ms: int = 0
    attempts: int = 0
    error: str = ""
    raw_path: str | None = None

    def __bool__(self) -> bool:  # 允许 `if result:`
        return self.ok


@dataclass
class FetchStats:
    """运行时统计，最后会写进日志和数据库。"""

    requests: int = 0
    ok: int = 0
    failed: int = 0
    bytes_downloaded: int = 0
    by_status: dict[str, int] = field(default_factory=dict)

    def record(self, result: FetchResult) -> None:
        self.requests += 1
        if result.ok:
            self.ok += 1
            self.bytes_downloaded += len(result.raw)
        else:
            self.failed += 1
        key = str(result.status or ("error" if result.error else "unknown"))
        self.by_status[key] = self.by_status.get(key, 0) + 1


class RobotsGate:
    """读取 robots.txt 并据此判断能否访问。

    目标站点 robots.txt 返回 404（不存在），此时按"未声明限制"处理，
    但仍然保持保守的抓取频率。这个类的意义是：把合规判断写进代码，
    而不是靠口头承诺。
    """

    def __init__(self, base_url: str, user_agent: str, timeout: float = 10.0):
        self.base_url = base_url.rstrip("/")
        self.user_agent = user_agent
        self.timeout = timeout
        self._parser: urllib.robotparser.RobotFileParser | None = None
        self._loaded = False
        self.status = "unknown"

    def _load(self) -> None:
        if self._loaded:
            return
        self._loaded = True
        robots_url = self.base_url + "/robots.txt"
        parser = urllib.robotparser.RobotFileParser()
        parser.set_url(robots_url)
        try:
            req = Request(robots_url, headers={"User-Agent": self.user_agent})
            with build_opener().open(req, timeout=self.timeout) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            parser.parse(body.splitlines())
            self._parser = parser
            self.status = "found"
        except HTTPError as exc:
            # 404 = 站点没有 robots.txt，视为未声明限制
            self.status = f"http_{exc.code}"
            self._parser = None
        except Exception as exc:  # 网络问题也不阻断，但记下来
            self.status = f"error:{type(exc).__name__}"
            self._parser = None

    def allowed(self, url: str) -> bool:
        self._load()
        if self._parser is None:
            return True
        try:
            result = self._parser.can_fetch(self.user_agent, url)
        except Exception:
            return True
        if not result:
            logging.getLogger("market_intel.robots").warning(
                "robots.txt 不允许抓取，已跳过：%s", url
            )
        return result


class HttpClient:
    def __init__(self, cfg: dict, logger: logging.Logger | None = None):
        site = cfg["site"]
        self.base_url = site["base_url"].rstrip("/")
        self.user_agent = site["user_agent"]
        self.delay = float(site["delay_seconds"])
        self.timeout = float(site["timeout_seconds"])
        self.retries = int(site["retries"])
        self.backoff = float(site["retry_backoff"])
        self.referer = urljoin(self.base_url + "/", site.get("referer", "/").lstrip("/"))

        self.log = logger or logging.getLogger("market_intel.http")
        self.stats = FetchStats()
        self.robots = RobotsGate(self.base_url, self.user_agent, self.timeout)
        self._opener = build_opener(HTTPCookieProcessor(CookieJar()))
        self._last_request_at = 0.0

    # ---------------- 内部工具 ----------------
    def _throttle(self) -> None:
        if self.delay <= 0:
            return
        elapsed = time.monotonic() - self._last_request_at
        wait = self.delay - elapsed
        if wait > 0:
            time.sleep(wait)

    @staticmethod
    def _decode(raw: bytes, headers: dict) -> str:
        charset = ""
        content_type = headers.get("Content-Type", "") if headers else ""
        if "charset=" in content_type.lower():
            charset = content_type.lower().split("charset=")[-1].split(";")[0].strip()
        candidates = [c for c in (charset, "utf-8", "gb18030") if c]
        for enc in candidates:
            try:
                return raw.decode(enc)
            except (UnicodeDecodeError, LookupError):
                continue
        return raw.decode("utf-8", errors="replace")

    def url_for(self, path: str) -> str:
        if path.startswith("http://") or path.startswith("https://"):
            return path
        if path.startswith("//"):
            return f"{urlparse(self.base_url).scheme}:{path}"
        return urljoin(self.base_url + "/", path.lstrip("/"))

    # ---------------- 对外接口 ----------------
    def get(self, url: str, *, save_to: str | Path | None = None, referer: str | None = None) -> FetchResult:
        url = self.url_for(url)
        if not self.robots.allowed(url):
            return FetchResult(url=url, ok=False, error="blocked_by_robots")

        last_error = ""
        attempts = 0
        for attempt in range(1, self.retries + 1):
            attempts = attempt
            self._throttle()
            started = time.monotonic()
            req = Request(
                url,
                headers={
                    "User-Agent": self.user_agent,
                    "Referer": referer or self.referer,
                    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                    "Accept-Language": "zh-CN,zh;q=0.9",
                },
            )
            try:
                with self._opener.open(req, timeout=self.timeout) as resp:
                    raw = resp.read()
                    headers = dict(resp.headers.items())
                    status = resp.status
                elapsed_ms = int((time.monotonic() - started) * 1000)
                self._last_request_at = time.monotonic()

                text = self._decode(raw, headers)
                raw_path = None
                if save_to:
                    path = Path(save_to)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(raw)
                    raw_path = str(path)

                result = FetchResult(
                    url=url, ok=True, status=status, text=text, raw=raw,
                    elapsed_ms=elapsed_ms, attempts=attempts, raw_path=raw_path,
                )
                self.stats.record(result)
                return result

            except HTTPError as exc:
                self._last_request_at = time.monotonic()
                last_error = f"HTTP {exc.code}"
                if exc.code in RETRY_STATUS and attempt < self.retries:
                    sleep_for = self.backoff ** attempt
                    self.log.warning("%s → %s，%.1fs 后重试（%d/%d）", url, last_error, sleep_for, attempt, self.retries)
                    time.sleep(sleep_for)
                    continue
                result = FetchResult(url=url, ok=False, status=exc.code, error=last_error, attempts=attempts)
                self.stats.record(result)
                return result

            except (URLError, TimeoutError, OSError) as exc:
                self._last_request_at = time.monotonic()
                last_error = f"{type(exc).__name__}: {exc}"
                if attempt < self.retries:
                    sleep_for = self.backoff ** attempt
                    self.log.warning("%s → %s，%.1fs 后重试（%d/%d）", url, last_error, sleep_for, attempt, self.retries)
                    time.sleep(sleep_for)
                    continue
                result = FetchResult(url=url, ok=False, error=last_error, attempts=attempts)
                self.stats.record(result)
                return result

        result = FetchResult(url=url, ok=False, error=last_error or "unknown", attempts=attempts)
        self.stats.record(result)
        return result


def url_hash(url: str, length: int = 20) -> str:
    """把 URL 变成稳定的短哈希，用于目录/文件名。"""
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:length]
