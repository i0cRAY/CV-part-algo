#!/usr/bin/env python3
"""box.py 的測試，不用開模擬：python3 sim/box_test.py（M3 05）"""
import unittest

from box import report_box


def sample(base_z_m, box_z_m, side_m=0.0):
    """機身水平、在原點正上方，箱子往東（機身朝東時是前方）偏 side_m"""
    return (0.0, 0.0, base_z_m), (side_m, 0.0, box_z_m), (side_m, 0.0, box_z_m - base_z_m)


HUNG = sample(4.70, 4.51)     # 掛著時箱子在機身中心下方 0.19 m
GROUND = sample(4.70, 0.05)


class ReportBox(unittest.TestCase):
    def test_hanging_box_reports_offset(self):
        text = "\n".join(report_box([HUNG, sample(4.70, 4.51, side_m=0.10)], release=False))
        self.assertIn("前 m: 平均 +0.0500，範圍 +0.0000～+0.1000", text)
        self.assertIn("上 m: 平均 -0.1900", text)
        self.assertIn("水平距離: 最大 0.1000 m", text)

    def test_release_reports_where_it_left(self):
        # 低 4 cm 還不算離開，低 6 cm 才算；落地的位置不列入（不量落地偏移）
        lines = report_box([HUNG, sample(4.70, 4.47), sample(4.70, 4.45, side_m=0.02), sample(4.70, 0.05, side_m=0.3)], release=True)
        self.assertIn("旁邊 0.0200 m（機身高度 4.70 m）", lines[-1])
        self.assertIn("水平距離: 最大 0.0000 m", lines[-2])

    def test_box_that_never_leaves(self):
        self.assertEqual(report_box([HUNG, HUNG], release=True), ["箱子沒有往下掉（沒有釋放，或機身還在地上）"])

    def test_attached_limit(self):
        # 門檻 0.3 m 的兩邊
        self.assertGreater(len(report_box([sample(4.70, 4.41)], release=False)), 1)
        self.assertEqual(report_box([sample(4.70, 4.39)], release=False), ["開始量時箱子已經不在機身上"])

    def test_box_already_on_the_ground(self):
        self.assertEqual(report_box([GROUND, GROUND], release=True), ["開始量時箱子已經不在機身上"])

    def test_box_already_on_the_ground_while_climbing(self):
        self.assertEqual(report_box([GROUND, sample(4.90, 0.05)], release=True), ["開始量時箱子已經不在機身上"])

    def test_box_already_on_the_ground_without_release(self):
        self.assertEqual(report_box([GROUND, GROUND], release=False), ["開始量時箱子已經不在機身上"])


unittest.main()
