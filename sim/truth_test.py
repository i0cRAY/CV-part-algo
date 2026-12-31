#!/usr/bin/env python3
"""truth.py 和 drone_pose.py 的測試，不用開模擬：python3 sim/truth_test.py（M7 01）"""
import math
import unittest
from types import SimpleNamespace as Obj

from drone_pose import truth_row
from truth import camera_pose, project

LEVEL_EAST = (0, 0, 10, 0, 0, 10, 1, 0, 0, 0)  # 機身水平、朝東，相機在 10 m
PIXELS_PER_M = 55.43                           # 焦距 554.26 像素 / 10 m


class Project(unittest.TestCase):
    def test_point_ahead_is_up_in_image(self):
        eye, axes, _, _ = camera_pose(LEVEL_EAST)
        u, v, ahead = project(eye, axes, (1, 0, 0), 640, 480)  # 東邊 1 m
        self.assertAlmostEqual(u, 320, places=2)
        self.assertAlmostEqual(v, 240 - PIXELS_PER_M, places=1)
        self.assertAlmostEqual(ahead, 10)

    def test_point_on_the_left_is_left_in_image(self):
        eye, axes, _, _ = camera_pose(LEVEL_EAST)
        u, _, _ = project(eye, axes, (0, 1, 0), 640, 480)  # 北邊 1 m，朝東時在左邊
        self.assertAlmostEqual(u, 320 - PIXELS_PER_M, places=1)


class TruthRow(unittest.TestCase):
    def test_camera_offset_turns_with_the_body(self):
        # 朝北（繞 z 轉 90°），模型原點在 (1, 2, 3)：機身中心高 0.24 m，相機在它北邊 0.15 m、下面 0.15 m
        half = math.sqrt(0.5)
        pose = Obj(position=Obj(x=1, y=2, z=3), orientation=Obj(w=half, x=0, y=0, z=half))
        row = truth_row(100, pose, (0.15, 0.0, -0.15))
        for got, want in zip(row, (100, 1, 2.15, 3.09, 1, 2, 3.24, half, 0, 0, half), strict=True):
            self.assertAlmostEqual(got, want)


if __name__ == "__main__":
    unittest.main()
