"""归一化工具：把网页上"人看得懂但机器难算"的内容变成规整的值。

这里每个函数都对应一种真实存在的脏数据：
- 金额单位混用：万元 / 元 / 亿元
- 日期写法：2026年12月8日、2026-12-08、2026/12/8
- 名称里夹全角空格、括号、多余标点
- 统一信用代码大小写不一、带空格
"""

from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

# 金额单位 → 换算成"元"的倍数
AMOUNT_UNITS = [
    ("亿元", Decimal(100_000_000)),
    ("亿", Decimal(100_000_000)),
    ("万元", Decimal(10_000)),
    ("万", Decimal(10_000)),
    ("元", Decimal(1)),
]

MONEY_RE = re.compile(r"(-?[\d,]+(?:\.\d+)?)\s*(亿元|亿|万元|万|元)?")
DATE_PATTERNS = [
    re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日"),
    re.compile(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})"),
]
CREDIT_RE = re.compile(r"^[0-9A-Z]{18}$")
PACKAGE_RE = re.compile(r"第\s*([\d,、，和\s]+?)\s*包")

# 明显不是金额的占位符
NULL_TOKENS = {"", "-", "—", "/", "无", "详见", "详见附件", "略"}


def clean_text(value: str | None) -> str:
    """去空白（含全角空格 \\u3000）、去首尾标点。"""
    if not value:
        return ""
    text = str(value).replace("\u3000", " ").replace("\xa0", " ")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = text.strip()
    return text.strip(" 　:：、,，")


def amount_to_yuan(value: str | None) -> int | None:
    """把 "648 万元" / "1,234.56元" / "1.2亿元" 转成整数元。

    返回 None 表示"这不是一个可用的金额"（空、占位符、乱码）。
    """
    text = clean_text(value)
    if not text or text in NULL_TOKENS:
        return None
    match = MONEY_RE.search(text)
    if not match:
        return None
    number_part, unit = match.group(1), match.group(2)
    try:
        number = Decimal(number_part.replace(",", ""))
    except InvalidOperation:
        return None

    multiplier = Decimal(1)
    for token, factor in AMOUNT_UNITS:
        if unit == token:
            multiplier = factor
            break
    else:
        # 没写单位时，业务上默认按"元"处理，但调用方可据此打异常标记
        multiplier = Decimal(1)

    result = number * multiplier
    # 金额四舍五入到元，去掉小数（保留整数元足够做统计）
    return int(result.quantize(Decimal("1")))


def has_unit(value: str | None) -> bool:
    """判断金额文本里有没有写单位（用于质量校验：没写单位的可疑）。"""
    text = clean_text(value)
    return bool(re.search(r"(亿元|亿|万元|万|元)\s*$", text))


def parse_date(value: str | None) -> date | None:
    """支持"2026年12月8日"、"2026-12-08"、"2026/12/8"。"""
    text = clean_text(value)
    if not text:
        return None
    for pattern in DATE_PATTERNS:
        match = pattern.search(text)
        if not match:
            continue
        year, month, day = (int(x) for x in match.groups())
        try:
            return date(year, month, day)
        except ValueError:
            return None
    return None


def normalize_credit_code(value: str | None) -> str:
    """统一社会信用代码：去空格、转大写、校验 18 位。

    不合法时返回清洗后的原值并截断，交由质量报告标记。
    """
    text = re.sub(r"\s+", "", clean_text(value)).upper()
    if CREDIT_RE.match(text):
        return text
    return text[:18]


def is_valid_credit_code(value: str | None) -> bool:
    return bool(CREDIT_RE.match(re.sub(r"\s+", "", clean_text(value)).upper()))


def extract_package_nos(title: str | None) -> list[int]:
    """从标题里抽包号，如"…（第1、7包）" / "第7包、第19包" → [1, 7]。"""
    text = clean_text(title)
    numbers: list[int] = []
    for match in PACKAGE_RE.finditer(text):
        for piece in re.split(r"[,、，和\s]+", match.group(1)):
            if piece.isdigit():
                numbers.append(int(piece))
    # 去重保序
    seen = set()
    ordered = []
    for n in numbers:
        if n not in seen:
            seen.add(n)
            ordered.append(n)
    return ordered


def extract_score(value: str | None) -> float | None:
    """从"评审总得分(综合评分法)： 92.75 分"里取分数。"""
    text = clean_text(value)
    match = re.search(r"(\d+(?:\.\d+)?)\s*分", text)
    return float(match.group(1)) if match else None


def parse_int(value: str | None) -> int | None:
    text = clean_text(value)
    match = re.search(r"(\d+)", text)
    return int(match.group(1)) if match else None


def safe_ratio(numerator: float, denominator: float) -> float | None:
    if not denominator:
        return None
    return numerator / denominator


def month_key(value: date | datetime | str | None) -> str | None:
    """统一成 "2026-09" 形式，方便按月聚合。"""
    if value is None:
        return None
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return f"{value.year:04d}-{value.month:02d}"
    text = clean_text(str(value))
    match = re.match(r"(\d{4})[-/](\d{1,2})", text)
    if match:
        return f"{int(match.group(1)):04d}-{int(match.group(2)):02d}"
    parsed = parse_date(text)
    return f"{parsed.year:04d}-{parsed.month:02d}" if parsed else None
