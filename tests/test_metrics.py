"""指标计算的单元测试：用构造数据验证公式，不依赖真实抓取。"""

import unittest

import pandas as pd

from market_intel.analyze.metrics import (
    concentration,
    discount_analysis,
    hhi_label,
    monthly,
    overview,
)


def make_suppliers(rows):
    return pd.DataFrame(
        [
            {
                "notice_id": f"n{i}",
                "supplier_name": name,
                "credit_code": code,
                "amount_yuan": amount,
            }
            for i, (name, code, amount) in enumerate(rows)
        ]
    )


class TestConcentration(unittest.TestCase):
    def test_known_values(self):
        # 30/25/20/15/10 万 → 份额 30/25/20/15/10 %
        suppliers = make_suppliers(
            [
                ("A 公司", "91110000000000000A", 300_000),
                ("B 公司", "91110000000000000B", 250_000),
                ("C 公司", "91110000000000000C", 200_000),
                ("D 公司", "91110000000000000D", 150_000),
                ("E 公司", "91110000000000000E", 100_000),
            ]
        )
        result = concentration(suppliers, top_n=3)
        self.assertAlmostEqual(result["cr"], 75.0, places=2)
        self.assertAlmostEqual(result["hhi"], 2250.0, places=1)
        self.assertEqual(result["total_amount"], 1_000_000)
        self.assertEqual(result["entity_count"], 5)

    def test_credit_code_beats_name(self):
        """同一家公司名称写错、信用代码相同 → 应合并为一家。"""
        suppliers = make_suppliers(
            [
                ("北京某某科技有限公司", "91110000000000000A", 100_000),
                ("北京某某科技有限公司（曾用名）", "91110000000000000A", 100_000),
                ("另一家公司", "91110000000000000B", 100_000),
            ]
        )
        result = concentration(suppliers, top_n=5)
        self.assertEqual(result["entity_count"], 2)

    def test_empty(self):
        result = concentration(pd.DataFrame(columns=["notice_id", "supplier_name", "credit_code", "amount_yuan"]))
        self.assertEqual(result["cr"], 0.0)
        self.assertEqual(result["top"], [])

    def test_hhi_labels(self):
        self.assertEqual(hhi_label(800), "竞争较充分")
        self.assertEqual(hhi_label(1800), "中度集中")
        self.assertEqual(hhi_label(3000), "高度集中")


class TestOverviewAndMonthly(unittest.TestCase):
    def setUp(self):
        self.notices = pd.DataFrame(
            [
                {"notice_id": "1", "publish_date": "2026-09-05", "total_amount_yuan": 100,
                 "purchaser": "甲医院", "level": "市级", "kind": "award"},
                {"notice_id": "2", "publish_date": "2026-09-20", "total_amount_yuan": 300,
                 "purchaser": "乙医院", "level": "市级", "kind": "award"},
                {"notice_id": "3", "publish_date": "2026-10-01", "total_amount_yuan": None,
                 "purchaser": "丙医院", "level": "区级", "kind": "award"},
            ]
        )

    def test_overview_ignores_none(self):
        result = overview(self.notices, pd.DataFrame({"supplier_name": ["A", "B"]}))
        self.assertEqual(result["notices"], 3)
        self.assertEqual(result["amount"], 400)
        self.assertEqual(result["buyers"], 3)

    def test_monthly(self):
        result = monthly(self.notices)
        self.assertEqual([r["month"] for r in result], ["2026-09", "2026-10"])
        self.assertEqual(result[0]["notices"], 2)


class TestDiscount(unittest.TestCase):
    def test_rate(self):
        # 注意：notice 表自身也有 budget_yuan 列（中标公告为空），
        # 这里刻意保留该列，防止 merge 时取错列导致的"永远配对不上"回归
        notices = pd.DataFrame(
            [
                {"notice_id": "1", "project_no": "P1", "total_amount_yuan": 800, "title": "t", "budget_yuan": None},
                {"notice_id": "2", "project_no": "P2", "total_amount_yuan": 500, "title": "t", "budget_yuan": None},
                {"notice_id": "3", "project_no": "P3", "total_amount_yuan": 100, "title": "t", "budget_yuan": None},
            ]
        )
        tender = pd.DataFrame(
            [
                {"project_no": "P1", "budget_yuan": 1000},
                {"project_no": "P2", "budget_yuan": 1000},
                {"project_no": "P3", "budget_yuan": 9},  # 折扣率 11 倍 → 异常，应剔除
            ]
        )
        result = discount_analysis(notices, tender)
        self.assertEqual(result["candidates"], 3)
        self.assertEqual(result["paired"], 3)
        self.assertEqual(result["median_rate"], 65.0)  # (80% + 50%) / 2
        self.assertEqual(result["outliers"], 1)


if __name__ == "__main__":
    unittest.main()
