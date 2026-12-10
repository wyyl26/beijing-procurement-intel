"""口径打标签的测试：防止"医院买保洁"被算成医疗设备。"""

import unittest

from market_intel.transform.classify import is_medical, is_volume_purchase, guess_category

CFG = {
    "medical_device_keywords": ["医用设备", "内镜", "超声", "CT", "手术床"],
    "medical_org_keywords": ["医院", "医学中心", "卫生服务中心"],
    "medical_generic_device_keywords": ["设备", "器械", "仪器"],
    "medical_exclude_keywords": ["保洁", "食堂", "物业", "信息化", "运维", "耗材", "维修"],
    "volume_purchase_keywords": ["集中带量", "集采"],
}


class TestMedical(unittest.TestCase):
    def test_device_keyword_hits(self):
        ok, hits = is_medical("市属医院医用设备集中带量采购中标公告", "", "某医院", CFG)
        self.assertTrue(ok)
        self.assertIn("医用设备", hits)

    def test_org_plus_generic_device(self):
        ok, _ = is_medical("某某医院设备采购项目中标公告", "", "北京市某某医院", CFG)
        self.assertTrue(ok)

    def test_org_without_device_is_not_medical(self):
        self.assertFalse(is_medical("某某医院食堂托管服务中标公告", "", "某某医院", CFG)[0])
        self.assertFalse(is_medical("某区人民医院物业服务项目中标公告", "", "某区人民医院", CFG)[0])

    def test_exclude_beats_device_keyword(self):
        """标题既有"设备"又有"维修"→ 属于维保服务，不算设备采购。"""
        self.assertFalse(is_medical("医院超声设备维修服务项目中标公告", "", "某医院", CFG)[0])

    def test_informatization_excluded(self):
        self.assertFalse(
            is_medical("社区卫生服务中心信息化基础建设项目中标公告", "", "某某社区卫生服务中心", CFG)[0]
        )

    def test_consumables_excluded(self):
        self.assertFalse(is_medical("医院检验试剂耗材采购项目中标公告", "", "某医院", CFG)[0])


class TestVolume(unittest.TestCase):
    def test_volume_purchase(self):
        self.assertTrue(is_volume_purchase("医用设备集中带量采购", "", analysis_cfg=CFG))
        self.assertFalse(is_volume_purchase("办公家具采购", "", analysis_cfg=CFG))


class TestCategory(unittest.TestCase):
    def test_categories(self):
        self.assertEqual(guess_category("医院医用设备采购", "", "某医院", CFG), "医疗设备")
        self.assertEqual(guess_category("政务云平台升级", "", "某局", CFG), "信息化/软件")
        self.assertEqual(guess_category("办公楼物业服务", "", "某局", CFG), "物业服务")


if __name__ == "__main__":
    unittest.main()
