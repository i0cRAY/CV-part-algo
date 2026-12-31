#!/usr/bin/env python3
"""view_layout.py 的測試：python3 sim/view_layout_test.py（M7 04）"""
import unittest

from view_layout import split_window

PANEL_WIDTH, PANEL_HEIGHT = 340, 300


def split(width, height):
    return split_window(width, height, PANEL_WIDTH, PANEL_HEIGHT)


class SplitWindow(unittest.TestCase):
    def test_tall_window_puts_the_panel_below(self):
        self.assertEqual(split(960, 1494), ((0, 0, 960, 720), (0, 720, 960, 774)))

    def test_wide_window_puts_the_panel_on_the_right(self):
        self.assertEqual(split(1920, 1080), ((0, 0, 1440, 1080), (1440, 0, 480, 1080)))

    def test_picture_shrinks_so_the_panel_fits(self):
        picture, panel = split(1200, 1000)  # 4:3 滿版要 900 高，下面只剩 100
        self.assertGreaterEqual(panel[2] if panel[0] else panel[3], PANEL_WIDTH if panel[0] else PANEL_HEIGHT)
        self.assertAlmostEqual(picture[2] / picture[3], 4 / 3, delta=0.01)

    def test_everything_stays_inside_without_overlap(self):
        for width in range(640, 2600, 70):
            for height in range(600, 1600, 70):
                (px, py, pw, ph), (x, y, w, h) = split(width, height)
                self.assertTrue(px >= 0 and py >= 0 and pw > 0 and ph > 0)
                self.assertTrue(px + pw <= x or py + ph <= y)
                self.assertEqual((x + w, y + h), (width, height))
                self.assertAlmostEqual(pw / ph, 4 / 3, delta=0.02)


if __name__ == "__main__":
    unittest.main()
