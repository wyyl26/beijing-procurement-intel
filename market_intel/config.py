"""配置加载：把 TOML 读成字典，补齐默认值，校验明显错误。

设计原则：
- 代码里不出现写死的网址、路径、限速；
- 配置写错时尽早报错，并给出人能看懂的提示。
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Any

# 项目根目录（本文件在 <root>/market_intel/config.py）
ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "config" / "settings.toml"

# 缺省值：配置里没写也能跑
DEFAULTS: dict[str, Any] = {
    "project": {"name": "market-intel", "timezone": "Asia/Shanghai"},
    "site": {
        "base_url": "",
        "referer": "/",
        "user_agent": "Mozilla/5.0 (compatible; market-intel/0.1)",
        "delay_seconds": 1.0,
        "timeout_seconds": 20,
        "retries": 3,
        "retry_backoff": 2.0,
    },
    "fetch": {
        "max_pages_per_column": 0,
        "stop_before_date": None,
        "detail_limit": 0,
    },
    "storage": {
        "db_path": "data/market.db",
        "raw_dir": "data/raw",
        "export_dir": "data/exports",
    },
    "analysis": {
        "top_n": 5,
        "medical_device_keywords": [],
        "medical_org_keywords": [],
        "volume_purchase_keywords": [],
    },
    "report": {"out_dir": "reports", "title": "市场情报报告", "subtitle": ""},
}


class ConfigError(ValueError):
    """配置有问题时抛出，信息面向使用的人，不是面向机器。"""


def _deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(path: str | Path | None = None) -> dict:
    """读取并校验配置，返回普通字典（带绝对路径）。"""
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if not cfg_path.exists():
        raise ConfigError(f"找不到配置文件：{cfg_path}")

    with cfg_path.open("rb") as fh:
        raw = tomllib.load(fh)

    cfg = _deep_merge(DEFAULTS, raw)

    # ---- 站点 ----
    site = cfg["site"]
    if not site.get("base_url"):
        raise ConfigError("配置缺少 site.base_url（目标网站根地址）")
    site["base_url"] = site["base_url"].rstrip("/")

    # ---- 栏目 ----
    columns = raw.get("columns") or []
    if not columns:
        raise ConfigError("配置里至少要有一个 [[columns]] 栏目")
    enabled = []
    for col in columns:
        for key in ("code", "label", "kind", "url"):
            if not col.get(key):
                raise ConfigError(f"栏目缺少字段 {key}：{col}")
        if "{page}" not in col["url"]:
            raise ConfigError(f"栏目 {col['code']} 的 url 缺少 {{page}} 占位符：{col['url']}")
        col.setdefault("level", "")
        col.setdefault("enabled", True)
        if col["enabled"]:
            enabled.append(col)
    if not enabled:
        raise ConfigError("所有栏目都被禁用了（enabled = false），没有可抓的内容")
    cfg["columns"] = columns
    cfg["enabled_columns"] = enabled

    # ---- 路径：一律转成绝对路径，避免"从哪个目录运行"导致的问题 ----
    storage = cfg["storage"]
    for key in ("db_path", "raw_dir", "export_dir"):
        storage[key] = str((ROOT / storage[key]).resolve()) if not Path(storage[key]).is_absolute() else storage[key]
    report = cfg["report"]
    report["out_dir"] = str((ROOT / report["out_dir"]).resolve()) if not Path(report["out_dir"]).is_absolute() else report["out_dir"]

    cfg["_config_path"] = str(cfg_path)
    cfg["_root"] = str(ROOT)
    return cfg


def column_by_code(cfg: dict, code: str) -> dict:
    for col in cfg["columns"]:
        if col["code"] == code:
            return col
    raise ConfigError(f"没有找到栏目：{code}")


def columns_by_kind(cfg: dict, kind: str) -> list[dict]:
    return [c for c in cfg["enabled_columns"] if c["kind"] == kind]
