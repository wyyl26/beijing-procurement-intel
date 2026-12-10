"""命令行入口。

用法示例：
    python -m market_intel.cli init
    python -m market_intel.cli fetch-list --max-pages 2
    python -m market_intel.cli fetch-detail --limit 30
    python -m market_intel.cli parse
    python -m market_intel.cli quality
    python -m market_intel.cli report
    python -m market_intel.cli all --max-pages 2 --limit 30
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import ConfigError, load_config
from .store import db

log = logging.getLogger("market_intel.cli")


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--config", default=None, help="配置文件路径（默认 config/settings.toml）")
    parser.add_argument("--quiet", action="store_true", help="只写日志文件，不打印到屏幕")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="market-intel",
        description="北京市政府采购中标公告采集与分析",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="初始化数据库（建表）")
    _add_common(p_init)

    for name, help_text in [
        ("fetch-list", "翻列表页，收集详情页链接"),
        ("fetch-detail", "抓详情页原文并落盘"),
        ("parse", "解析已抓取的原文，写入数据库"),
        ("all", "一条龙：列表 → 详情 → 解析 → 质检 → 报告"),
    ]:
        p = sub.add_parser(name, help=help_text)
        _add_common(p)
        p.add_argument("--max-pages", type=int, default=0, help="每个栏目最多翻多少页（0=全部）")
        p.add_argument("--limit", type=int, default=0, help="最多处理多少条详情（0=全部）")
        p.add_argument("--column", default=None, help="只处理某个栏目，如 sj_tender")

    p_quality = sub.add_parser("quality", help="生成数据质量报告")
    _add_common(p_quality)

    p_report = sub.add_parser("report", help="生成分析报告（HTML + Excel）")
    _add_common(p_report)

    p_stat = sub.add_parser("stats", help="查看当前数据库概况")
    _add_common(p_stat)

    return parser


def _bootstrap(args):
    from .logging_setup import setup_logging

    cfg = load_config(args.config)
    logger = setup_logging(Path(cfg["_root"]), quiet=args.quiet)
    conn = db.connect(cfg["storage"]["db_path"])
    db.init_db(conn)
    return cfg, conn, logger


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    try:
        cfg, conn, _ = _bootstrap(args)
    except ConfigError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return 2

    from . import pipeline

    run_id = db.new_run_id()

    if args.command == "init":
        log.info("数据库已初始化：%s", cfg["storage"]["db_path"])
        print(f"✅ 数据库结构已就绪：{cfg['storage']['db_path']}")
        return 0

    if args.command == "fetch-list":
        result = pipeline.crawl_list(cfg, conn, max_pages=args.max_pages)
        print(f"✅ 列表采集：{result['pages']} 页，新增链接 {result['links_found']} 条")
        return 0

    if args.command == "fetch-detail":
        result = pipeline.crawl_detail(cfg, conn, limit=args.limit, column=args.column)
        print(f"✅ 详情抓取：成功 {result['fetched']}，失败 {result['failed']}")
        return 0

    if args.command == "parse":
        result = pipeline.parse_all(cfg, conn, limit=args.limit)
        print(
            f"✅ 解析完成：成功 {result['parsed']}，"
            f"无供应商明细 {result['skipped']}，失败 {result['failed']}"
        )
        return 0

    if args.command == "quality":
        result = pipeline.run_quality(cfg, conn, run_id)
        print(f"✅ 质量报告：{Path(cfg['report']['out_dir']) / 'quality_report.md'}")
        print(f"   公告 {result['metrics']['公告总数']} 条，抓取成功率 {result['metrics']['抓取成功率%']}%")
        return 0

    if args.command == "report":
        result = pipeline.run_report(cfg, conn, run_id)
        print(f"✅ HTML 报告：{result['paths']['html']}")
        print(f"✅ Excel 报告：{result['paths']['excel']}")
        return 0

    if args.command == "all":
        result = pipeline.run_all(cfg, conn, max_pages=args.max_pages, limit=args.limit)
        print("=" * 56)
        print(f"运行 ID：{result['run_id']}")
        print(f"列表页：{result['list']['pages']} 页，新增链接 {result['list']['links_found']} 条")
        print(f"详情页：成功 {result['detail']['fetched']}，失败 {result['detail']['failed']}")
        print(f"解析入库：{result['parse']['parsed']} 条")
        print(f"HTML 报告：{result['paths']['html']}")
        print(f"Excel 报告：{result['paths']['excel']}")
        print("=" * 56)
        return 0

    if args.command == "stats":
        counts = db.link_status_counts(conn)
        notices = conn.execute("SELECT kind, COUNT(*) n FROM notice GROUP BY kind").fetchall()
        print("链接池：", counts or "（空）")
        print("公告：", {row["kind"]: row["n"] for row in notices} or "（空）")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
