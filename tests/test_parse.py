"""解析器测试：用真实页面快照（fixture）当输入。

为什么用快照而不是现场抓：
- 站点改版后，测试会立刻报错，而不是等到报告出错才发现；
- 测试不需要联网，谁都能跑。
"""

import unittest
from pathlib import Path

from market_intel.adapters import beijing

FIXTURES = Path(__file__).parent / "fixtures"
BASE = "http://www.ccgp-beijing.gov.cn"


def load(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8", errors="replace")


class TestListPage(unittest.TestCase):
    def setUp(self):
        self.page = beijing.parse_list(load("list_page.htm"), "sj_award")

    def test_total_pages(self):
        self.assertEqual(self.page.total_pages, 143)

    def test_items(self):
        self.assertGreaterEqual(len(self.page.items), 12)
        first = self.page.items[0]
        self.assertIn("http", first.href)
        self.assertIn("中标公告", first.title)
        self.assertRegex(first.publish_date, r"^\d{4}-\d{2}-\d{2}$")

    def test_list_url_template(self):
        column = {"url": "/xxgg/sjxxgg/zbggs/A002004001002index_{page}.htm"}
        self.assertTrue(beijing.list_url(column, 3).endswith("index_3.htm"))


class TestDetailMultiPackage(unittest.TestCase):
    """多包 + 多供应商的公告。"""

    def setUp(self):
        self.data = beijing.parse_detail(
            load("detail_multi.htm"),
            BASE + "/xxgg/sjxxgg/zbggs/2026/12/demo.htm",
            base_url=BASE,
        )

    def test_core_fields(self):
        self.assertTrue(self.data["project_no"])
        self.assertIn("医用设备", self.data["project_name"] or self.data["title"])
        self.assertIsNotNone(self.data["total_amount_yuan"])

    def test_suppliers_and_amounts(self):
        suppliers = self.data["suppliers"]
        self.assertGreaterEqual(len(suppliers), 1)
        for item in suppliers:
            self.assertTrue(item["name"])
            self.assertTrue(item["credit_code"])
        self.assertTrue(any(s["amount_yuan"] for s in suppliers))

    def test_purchaser_and_agency(self):
        self.assertIn("医院", self.data["purchaser"])
        self.assertTrue(self.data["agency"])

    def test_no_personal_contact_collected(self):
        """合规底线：不得出现电话号码/联系人字段。"""
        blob = str(self.data)
        self.assertNotIn("联系方式", blob)
        self.assertNotRegex(blob, r"0\d{2,3}-?\d{7,8}")

    def test_attachments(self):
        self.assertGreaterEqual(len(self.data["attachments"]), 1)
        self.assertTrue(all(a["url"].startswith("http") for a in self.data["attachments"]))

    def test_content_hash_stable(self):
        again = beijing.parse_detail(load("detail_multi.htm"), "x", base_url=BASE)
        self.assertEqual(self.data["content_hash"], again["content_hash"])


class TestDetailManyItems(unittest.TestCase):
    """明细表有几十行的公告（压力点：表格别截断）。"""

    def setUp(self):
        self.data = beijing.parse_detail(load("detail_many.htm"), "x", base_url=BASE)

    def test_items_are_complete(self):
        self.assertGreaterEqual(len(self.data["items"]), 50)
        first = self.data["items"][0]
        self.assertTrue(first["item_name"])
        self.assertIsNotNone(first["unit_price_yuan"])

    def test_quantity_parsed(self):
        self.assertTrue(any(i["quantity"] for i in self.data["items"]))


class TestDetailSingleSupplier(unittest.TestCase):
    """单供应商的成交公告。"""

    def setUp(self):
        self.data = beijing.parse_detail(load("detail_single.htm"), "x", base_url=BASE)

    def test_single_supplier(self):
        self.assertEqual(len(self.data["suppliers"]), 1)
        self.assertTrue(self.data["suppliers"][0]["name"])

    def test_amount_matches_item_total(self):
        supplier_amount = self.data["suppliers"][0]["amount_yuan"]
        item_total = sum(i["total_price_yuan"] or 0 for i in self.data["items"])
        if supplier_amount and item_total:
            self.assertLessEqual(abs(supplier_amount - item_total), 1_000)


class TestHelpers(unittest.TestCase):
    def test_extract_method(self):
        self.assertEqual(beijing.extract_method("[公开]某项目中标公告"), "公开招标")
        self.assertEqual(beijing.extract_method("[磋商]某项目成交公告"), "竞争性磋商")
        self.assertEqual(beijing.extract_method("没有前缀的标题"), "未标注")

    def test_district_prefix_is_not_method(self):
        # 区级公告前缀是地名，不能当成采购方式
        self.assertEqual(beijing.extract_method("[顺义区]政务云平台升级项目中标公告"), "未标注")
        self.assertEqual(
            beijing.strip_method_prefix("[顺义区]政务云平台升级项目中标公告"),
            "政务云平台升级项目中标公告",
        )

    def test_strip_method_prefix(self):
        self.assertEqual(beijing.strip_method_prefix("[公开]某项目"), "某项目")


if __name__ == "__main__":
    unittest.main()
