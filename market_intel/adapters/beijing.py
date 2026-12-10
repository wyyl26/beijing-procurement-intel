"""站点适配器：北京市政府采购网（ccgp-beijing.gov.cn）。

只有本文件知道"网页长什么样"：
- 列表页的分页规则与条目结构
- 详情页里每个字段在哪个位置
换站点 = 新增一个同接口的适配器，其他层不用改。

适配器对外承诺 5 个函数：
    list_url(column, page)            → 第 N 页地址
    parse_list(html, column_code)      → 总页数 + 条目
    parse_detail(html, url, title)     → 结构化字段
    extract_method(title)              → 采购方式
    page_title(html)                   → 页面标题（兜底用）
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

import lxml.html as LH

from ..transform.normalize import (
    amount_to_yuan,
    clean_text,
    extract_package_nos,
    extract_score,
    normalize_credit_code,
    parse_date,
    parse_int,
)

# 采购方式：标题前缀 [公开] / [磋商] / [竞谈] …
METHOD_PREFIX = {
    "公开": "公开招标",
    "磋商": "竞争性磋商",
    "竞谈": "竞争性谈判",
    "谈判": "竞争性谈判",
    "询价": "询价",
    "单一": "单一来源",
    "邀请": "邀请招标",
    "框架": "框架协议",
    "竞标": "竞争性谈判",
}

# 段落级"标签：值"的匹配规则（用 search，允许前面有序号"一、"）
PARA_RULES: dict[str, list[str]] = {
    "project_no": [r"项目编号\s*[:：]\s*(.+)$"],
    "project_name": [r"项目名称\s*[:：]\s*(.+)$"],
    "total_amount_text": [
        r"总中标成交金额\s*[:：]\s*(.+)$",
        r"总成交金额\s*[:：]\s*(.+)$",
        r"中标成交金额\s*[:：]\s*(.+)$",
        r"采购预算金额\s*[:：]\s*(.+)$",
    ],
    "award_date_text": [r"定标日期\s*[:：]\s*(.+)$", r"中标日期\s*[:：]\s*(.+)$"],
    "tender_publish_date_text": [r"招标公告发布日期\s*[:：]\s*(.+)$"],
    "budget_text": [r"预算金额\s*[:：]\s*(.+)$", r"最高限价\s*[:：]\s*(.+)$"],
}


@dataclass
class ListItem:
    href: str
    title: str
    publish_date: str = ""


@dataclass
class ListPage:
    total_pages: int = 0
    items: list[ListItem] = field(default_factory=list)


# --------------------------------------------------------------------------
# 列表页
# --------------------------------------------------------------------------
def list_url(column: dict, page: int) -> str:
    return column["url"].format(page=page)


def _absolute_href(href: str, base_url: str = "") -> str:
    """列表里的链接是"协议相对"写法（//域名/路径），必须补全协议。"""
    href = href.strip()
    if href.startswith("//"):
        scheme = base_url.split("://")[0] if "://" in base_url else "http"
        return f"{scheme}:{href}"
    if href.startswith("/") and base_url:
        return base_url.rstrip("/") + href
    return href


def parse_list(html: str, column_code: str = "", base_url: str = "") -> ListPage:
    """解析列表页：总页数写在 <input id="TotalPage">；条目是 ul.inner-ul > li。"""
    doc = LH.fromstring(html)

    total_pages = 0
    values = doc.xpath('//input[@id="TotalPage"]/@value')
    if values and values[0].strip().isdigit():
        total_pages = int(values[0].strip())

    items: list[ListItem] = []
    for li in doc.xpath('//ul[contains(@class,"inner-ul")]/li'):
        anchors = li.xpath(".//a[@href]")
        if not anchors:
            continue
        anchor = anchors[0]
        href = (anchor.get("href") or "").strip()
        if not href or "javascript" in href:
            continue
        title = clean_text(anchor.text_content())
        dates = li.xpath('.//span[contains(@class,"datetime")]/text()')
        publish_date = clean_text(dates[0]) if dates else ""
        items.append(ListItem(href=_absolute_href(href, base_url), title=title, publish_date=publish_date))

    return ListPage(total_pages=total_pages, items=items)


# --------------------------------------------------------------------------
# 详情页
# --------------------------------------------------------------------------
def page_title(html: str) -> str:
    doc = LH.fromstring(html)
    for xpath in ("//h1", "//h2", '//div[contains(@class,"article")]//h3'):
        nodes = doc.xpath(xpath)
        if nodes:
            text = clean_text(nodes[0].text_content())
            if text:
                return text
    nodes = doc.xpath("//title/text()")
    return clean_text(nodes[0]) if nodes else ""


def _paragraphs(main) -> list[str]:
    out: list[str] = []
    for node in main.xpath(".//p"):
        text = clean_text(node.text_content())
        if text:
            out.append(text)
    return out


def _match_para(paras: list[str], patterns: list[str]) -> str:
    for para in paras:
        for pattern in patterns:
            match = re.search(pattern, para)
            if match:
                return clean_text(match.group(1))
    return ""


def _org_name_after(paras: list[str], marker: str, window: int = 6) -> str:
    """在 marker（如"采购人信息"）之后若干段里找"名 称：XXX"。

    注意：详情页里"联系方式：李老师,010-xxxx"属于个人信息，
    本项目**明确不采集**，只取机构名称。
    """
    for idx, para in enumerate(paras):
        if marker in para:
            for offset in range(1, window):
                if idx + offset >= len(paras):
                    break
                candidate = paras[idx + offset]
                match = re.search(r"名\s*称\s*[:：]\s*(.+)", candidate)
                if not match:
                    continue
                value = clean_text(match.group(1))
                # 同一段里常把地址接在后面，切掉
                value = re.split(r"地\s*址\s*[:：]", value)[0]
                value = re.split(r"联系方式", value)[0]
                return clean_text(value)
    return ""


def _table_header(table) -> list[str]:
    rows = table.xpath(".//tr")
    if not rows:
        return []
    cells = rows[0].xpath("./th|./td")
    return [clean_text(c.text_content()) for c in cells]


def _row_cells(row) -> list[str]:
    return [clean_text(c.text_content()) for c in row.xpath("./td")]


def _index_of(header: list[str], *keywords: str) -> int | None:
    for idx, name in enumerate(header):
        if any(keyword in name for keyword in keywords):
            return idx
    return None


def _pick(cells: list[str], idx: int | None) -> str:
    if idx is None or idx >= len(cells):
        return ""
    return cells[idx]


def _parse_tables(main, url: str) -> tuple[list[dict], list[dict]]:
    """从两张表里抽「供应商明细」和「主要标的信息」。"""
    suppliers: list[dict] = []
    items: list[dict] = []

    for table in main.xpath(".//table"):
        header = _table_header(table)
        header_join = "|".join(header)
        rows = table.xpath(".//tr")[1:]

        if "信用代码" in header_join or "供应商地址" in header_join:
            i_name = _index_of(header, "供应商名称", "供应商")
            i_addr = _index_of(header, "供应商地址", "地址")
            i_credit = _index_of(header, "信用代码")
            i_amount = _index_of(header, "中标金额", "成交金额", "金额")
            i_note = _index_of(header, "备注", "说明")
            for row in rows:
                cells = _row_cells(row)
                name = _pick(cells, i_name)
                if not name:
                    continue
                amount_text = _pick(cells, i_amount)
                note = _pick(cells, i_note)
                suppliers.append(
                    {
                        "name": name,
                        "address": _pick(cells, i_addr),
                        "credit_code": normalize_credit_code(_pick(cells, i_credit)),
                        "amount_text": amount_text,
                        "amount_yuan": amount_to_yuan(amount_text),
                        "score": extract_score(note),
                    }
                )
            continue

        if "商品名称" in header_join or "规格型号" in header_join:
            i_supplier = _index_of(header, "供应商")
            i_item = _index_of(header, "商品名称", "标的名称", "名称")
            i_spec = _index_of(header, "规格型号", "型号")
            i_qty = _index_of(header, "数量")
            i_unit = _index_of(header, "单价")
            i_total = _index_of(header, "总价", "合计")
            i_note = _index_of(header, "服务要求", "备注")
            for row in rows:
                cells = _row_cells(row)
                item_name = _pick(cells, i_item)
                if not item_name:
                    continue
                items.append(
                    {
                        "supplier": _pick(cells, i_supplier),
                        "item_name": item_name,
                        "spec": _pick(cells, i_spec),
                        "quantity": parse_int(_pick(cells, i_qty)),
                        "unit_price_yuan": amount_to_yuan(_pick(cells, i_unit)),
                        "total_price_yuan": amount_to_yuan(_pick(cells, i_total)),
                        "note": _pick(cells, i_note),
                    }
                )
    return suppliers, items


def _parse_suppliers_from_text(paras: list[str]) -> list[dict]:
    """没有表格时的兜底：按"供应商名称 / 地址 / 金额"三段式扫正文。"""
    suppliers: list[dict] = []
    current: dict | None = None
    for para in paras:
        m_name = re.search(r"(?:中标|成交)供应商名称\s*[:：]\s*(.+)", para)
        if m_name:
            current = {"name": clean_text(m_name.group(1)), "address": "", "credit_code": "",
                       "amount_text": "", "amount_yuan": None, "score": None}
            suppliers.append(current)
            continue
        if current is None:
            continue
        m_addr = re.search(r"(?:中标|成交)供应商地址\s*[:：]\s*(.+)", para)
        if m_addr:
            current["address"] = clean_text(m_addr.group(1))
            continue
        m_amount = re.search(r"(?:中标|成交)金额\s*[:：]\s*(.+)", para)
        if m_amount:
            current["amount_text"] = clean_text(m_amount.group(1))
            current["amount_yuan"] = amount_to_yuan(current["amount_text"])
    return suppliers


def _parse_attachments(doc, base_url: str) -> list[dict]:
    scheme = base_url.split("://")[0]
    out = []
    for anchor in doc.xpath('//a[contains(@href,"content_file")]'):
        href = (anchor.get("href") or "").strip()
        if not href:
            continue
        if href.startswith("//"):
            href = f"{scheme}:{href}"
        elif href.startswith("/"):
            href = base_url.rstrip("/") + href
        out.append({"url": href, "name": clean_text(anchor.text_content())})
    # 去重
    seen, unique = set(), []
    for item in out:
        if item["url"] in seen:
            continue
        seen.add(item["url"])
        unique.append(item)
    return unique


def parse_detail(html: str, url: str, fallback_title: str = "", base_url: str = "") -> dict:
    """解析公告详情页。返回的字段名与数据库列名一一对应。"""
    doc = LH.fromstring(html)
    main = doc.get_element_by_id("mainText")
    if main is None:
        main = doc

    paras = _paragraphs(main)
    full_text = "\n".join(paras)

    project_no = _match_para(paras, PARA_RULES["project_no"])
    project_name = _match_para(paras, PARA_RULES["project_name"])
    total_amount_text = _match_para(paras, PARA_RULES["total_amount_text"])
    award_date_text = _match_para(paras, PARA_RULES["award_date_text"])
    tender_publish_text = _match_para(paras, PARA_RULES["tender_publish_date_text"])
    budget_text = _match_para(paras, PARA_RULES["budget_text"])

    purchaser = _org_name_after(paras, "采购人信息")
    if not purchaser:
        purchaser = _org_name_after(paras, "采购人", window=4)
    agency = _org_name_after(paras, "采购代理机构信息") or _org_name_after(paras, "代理机构信息")

    suppliers, items = _parse_tables(main, url)
    if not suppliers:
        suppliers = _parse_suppliers_from_text(paras)

    title = page_title(html) or clean_text(fallback_title)

    missing = [
        name
        for name, value in (
            ("project_no", project_no),
            ("project_name", project_name),
            ("total_amount", total_amount_text),
            ("purchaser", purchaser),
            ("suppliers", suppliers),
        )
        if not value
    ]

    content_hash = hashlib.sha1(full_text.encode("utf-8")).hexdigest()

    return {
        "url": url,
        "title": title,
        "project_no": project_no,
        "project_name": project_name,
        "total_amount_text": total_amount_text,
        "total_amount_yuan": amount_to_yuan(total_amount_text),
        "award_date": parse_date(award_date_text),
        "tender_publish_date": parse_date(tender_publish_text),
        "budget_text": budget_text,
        "budget_yuan": amount_to_yuan(budget_text),
        "purchaser": purchaser,
        "agency": agency,
        "package_nos": extract_package_nos(title or fallback_title),
        "suppliers": suppliers,
        "items": items,
        "attachments": _parse_attachments(doc, base_url),
        "content_hash": content_hash,
        "body_text_len": len(full_text),
        "missing": missing,
    }


# --------------------------------------------------------------------------
# 小工具
# --------------------------------------------------------------------------
def extract_method(title: str) -> str:
    """标题前缀只有是已知采购方式时才算数。

    注意：区级公告的前缀是「[顺义区]」这类地名，不能误判成采购方式。
    """
    match = re.match(r"^[\[【（(]\s*([^\]】）)]{1,4})\s*[\]】）)]", clean_text(title))
    if not match:
        return "未标注"
    token = match.group(1).strip()
    return METHOD_PREFIX.get(token, "未标注")


def strip_method_prefix(title: str) -> str:
    """去掉标题开头的方括号前缀（采购方式或区名），用于展示。"""
    return re.sub(r"^[\[【（(]\s*[^\]】）)]{1,6}\s*[\]】）)]\s*", "", clean_text(title))
