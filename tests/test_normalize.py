"""归一化函数的单元测试：拿真实脏数据当用例。"""

import unittest
from datetime import date
from decimal import Decimal

from market_intel.transform.normalize import (
    amount_to_yuan,
    clean_text,
    extract_package_nos,
    extract_score,
    is_valid_credit_code,
    month_key,
    normalize_credit_code,
    parse_date,
    parse_int,
)


class TestAmount(unittest.TestCase):
    def test_wan_yuan(self):
        self.assertEqual(amount_to_yuan("648 万元（人民币）"), 6_480_000)
        self.assertEqual(amount_to_yuan("107.072万元"), 1_070_720)
        self.assertEqual(amount_to_yuan("478.35 万元"), 4_783_500)

    def test_yuan(self):
        self.assertEqual(amount_to_yuan("1,234 元"), 1_234)
        self.assertEqual(amount_to_yuan("1234.56元"), 1_235)

    def test_yi(self):
        self.assertEqual(amount_to_yuan("1.2亿元"), 120_000_000)

    def test_placeholders_are_none(self):
        for text in ("", None, "—", "/", "详见招标文件", "无"):
            self.assertIsNone(amount_to_yuan(text), msg=text)

    def test_no_unit_falls_back_to_yuan(self):
        # 没写单位时按元处理，但这是质量报告要标记的可疑情况
        self.assertEqual(amount_to_yuan("500000"), 500_000)


class TestDate(unittest.TestCase):
    def test_chinese_date(self):
        self.assertEqual(parse_date("2026年12月8日"), date(2026, 12, 8))
        self.assertEqual(parse_date("定标日期： 2026年12月8日"), date(2026, 12, 8))

    def test_iso_and_slash(self):
        self.assertEqual(parse_date("2026-12-08"), date(2026, 12, 8))
        self.assertEqual(parse_date("2026/1/5"), date(2026, 1, 5))

    def test_invalid(self):
        self.assertIsNone(parse_date(""))
        self.assertIsNone(parse_date("2026年13月40日"))

    def test_month_key(self):
        self.assertEqual(month_key(date(2026, 9, 3)), "2026-09")
        self.assertEqual(month_key("2026-9"), "2026-09")


class TestText(unittest.TestCase):
    def test_clean_text_strips_fullwidth_space(self):
        self.assertEqual(clean_text("　北京清华长庚医院　　"), "北京清华长庚医院")
        self.assertEqual(clean_text("  名称：XX  "), "名称：XX")

    def test_credit_code(self):
        self.assertTrue(is_valid_credit_code("91110115MACKLBJ298"))
        self.assertEqual(normalize_credit_code(" 91110115macklbj298 "), "91110115MACKLBJ298")
        self.assertFalse(is_valid_credit_code("91310120MA1J0BR75"))  # 17 位，少一位

    def test_package_nos(self):
        self.assertEqual(extract_package_nos("…采购内镜组（第1、7包）中标公告"), [1, 7])
        self.assertEqual(extract_package_nos("…项目第7包、第19包、第27包"), [7, 19, 27])
        self.assertEqual(extract_package_nos("保安服务中标公告"), [])

    def test_score(self):
        self.assertEqual(extract_score("评审总得分(综合评分法)： 92.75 分"), 92.75)
        self.assertIsNone(extract_score("无"))

    def test_parse_int(self):
        self.assertEqual(parse_int("2"), 2)
        self.assertIsNone(parse_int("详见"))


if __name__ == "__main__":
    unittest.main()
