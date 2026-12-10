"""日志：同时写控制台和文件。

为什么不用 print：
- 出问题时能翻历史记录；
- 抓取类程序跑几十分钟，必须能事后复盘"哪一条失败了、为什么"。
"""

from __future__ import annotations

import logging
import sys
from datetime import datetime
from pathlib import Path


def setup_logging(root: Path, level: int = logging.INFO, quiet: bool = False) -> logging.Logger:
    log_dir = Path(root) / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"run-{datetime.now():%Y%m%d}.log"

    logger = logging.getLogger("market_intel")
    logger.setLevel(level)
    logger.handlers.clear()

    fmt = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )

    # utf-8-sig：带 BOM，Windows 记事本 / Get-Content 打开不会乱码
    fh = logging.FileHandler(log_file, encoding="utf-8-sig")
    fh.setFormatter(fmt)
    logger.addHandler(fh)

    if not quiet:
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        logger.addHandler(sh)

    # 第三方库的噪音降级
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    return logger
