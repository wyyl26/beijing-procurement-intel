"""打标签：判断一条公告属不属于"医疗设备"、是不是"带量采购"。

口径写在配置里（config/settings.toml 的 [analysis]），这里只负责执行。
改口径 = 改配置 + 重跑清洗，不需要重新抓数据。
"""

from __future__ import annotations

import re

from .normalize import clean_text


def _hit(text: str, keywords: list[str]) -> list[str]:
    return [kw for kw in keywords if kw and kw in text]


def is_medical(title: str, project_name: str, purchaser: str, analysis_cfg: dict) -> tuple[bool, list[str]]:
    """判定是否为「医疗设备」采购。

    三条规则（顺序很重要）：
    1. 命中排除词（保洁/食堂/物业/信息化运维…）→ 直接 false，
       这类项目采购人虽然是医院，但买的不是设备；
    2. 标题或项目名命中设备词 → true；
    3. 采购人是医疗机构，且标题含「设备/器械/仪器」等泛设备词 → true。

    返回 (是否医疗, 命中的关键词)，命中词写进报告，方便人工复核误判。
    """
    device_words = analysis_cfg.get("medical_device_keywords", [])
    org_words = analysis_cfg.get("medical_org_keywords", [])
    exclude_words = analysis_cfg.get("medical_exclude_keywords", [])
    generic_device_words = analysis_cfg.get("medical_generic_device_keywords", ["设备", "器械", "仪器"])

    subject = f"{clean_text(title)} {clean_text(project_name)}"

    excluded = _hit(subject, exclude_words)
    if excluded:
        return False, [f"排除:{word}" for word in excluded[:2]]

    hits = _hit(subject, device_words)
    if hits:
        return True, hits

    org_hits = _hit(clean_text(purchaser), org_words)
    if org_hits:
        generic = _hit(subject, generic_device_words)
        if generic:
            return True, [f"采购人:{org_hits[0]}", f"泛设备词:{generic[0]}"]

    return False, []


def is_volume_purchase(*texts: str, analysis_cfg: dict) -> bool:
    """带量采购 / 集采：金额大、供应商少，单独打标签，不混入常规统计。"""
    keywords = analysis_cfg.get("volume_purchase_keywords", [])
    blob = " ".join(clean_text(t) for t in texts if t)
    return bool(_hit(blob, keywords))


def is_truncated_title(title: str) -> bool:
    """列表页标题常被截断成"…"，这是数据质量要盯的点。"""
    text = clean_text(title)
    return text.endswith("…") or text.endswith("...")


def guess_category(title: str, project_name: str, purchaser: str, analysis_cfg: dict) -> str:
    """粗分类，报告里按品类看规模分布。"""
    subject = f"{clean_text(title)} {clean_text(project_name)}"
    if is_medical(title, project_name, purchaser, analysis_cfg)[0]:
        return "医疗设备"
    rules = [
        ("信息化/软件", ["信息", "软件", "系统", "平台", "数据", "网络", "信创", "云"]),
        ("物业服务", ["物业", "保洁", "绿化", "保安", "餐饮", "食堂", "宿舍"]),
        ("工程建设", ["工程", "施工", "改造", "装修", "建设", "维修", "加固"]),
        ("货物采购", ["采购", "设备", "购置", "家具", "车辆", "空调"]),
        ("咨询服务", ["咨询", "设计", "规划", "评估", "审计", "法律", "研究"]),
    ]
    for name, keywords in rules:
        if _hit(subject, keywords):
            return name
    return "其他"
