#!/usr/bin/env python3
"""camera_feed.py 的測試，不用開模擬：python3 sim/camera_feed_test.py（M7 01）"""
import io
import struct
import unittest

from camera_feed import Place, PictureQueue, PoseHistory, checked_place, ground_point, read_records, suggested_place, zone_corners
from truth import camera_pose

LEVEL_EAST = (0, 0, 10, 0, 0, 10, 1, 0, 0, 0)  # 機身水平、朝東，相機在 10 m
METRE_PIXELS = 55.4256                         # 焦距 554.256 像素 / 10 m


def image(sim_ms, width, height, data):
    return b"I" + struct.pack("<QII", sim_ms, width, height) + data


class GroundPoint(unittest.TestCase):
    def test_pixel_becomes_the_ground_point_it_shows(self):
        point = ground_point(camera_pose(LEVEL_EAST), 320, 240 - METRE_PIXELS, 10.0, 640, 480)
        for got, want in zip(point, (1.0, 0.0, 0.0), strict=True):
            self.assertAlmostEqual(got, want, places=3)


class History(unittest.TestCase):
    def setUp(self):
        self.history = PoseHistory()
        self.history.add((100, *LEVEL_EAST))
        self.history.add((120, 1, 0, 10, 1, 0, 10, -1, 0, 0, 0))  # 往東 1 m，同一個姿態但四元數變號

    def test_interpolates_between_poses(self):
        self.assertAlmostEqual(self.history.at(110)[0][0], 0.5)

    def test_opposite_quaternion_sign_is_the_same_attitude(self):
        # 偏一點才看得出來：剛好在中間時 1 和 −1 會抵消成 0
        self.assertAlmostEqual(self.history.at(112)[3], 0.0)

    def test_no_pose_outside_the_range(self):
        self.assertIsNone(self.history.at(130))
        self.assertIsNone(self.history.at(90))

    def test_latest(self):
        self.assertAlmostEqual(self.history.latest()[2][0], 1.0)
        self.assertIsNone(PoseHistory().latest())

    def test_time_going_back_clears_the_history(self):
        self.assertFalse(self.history.add((140, *LEVEL_EAST)))
        self.assertTrue(self.history.add((5, *LEVEL_EAST)))
        self.assertIsNone(self.history.at(110))

    def test_keeps_only_the_last_ten_seconds(self):
        for t in range(140, 10_141, 20):
            self.history.add((t, *LEVEL_EAST))
        self.assertIsNone(self.history.at(110))
        self.assertIsNotNone(self.history.at(150))


class Places(unittest.TestCase):
    """回答可能比那一幀後面的姿態早到，要等姿態到了再算一次，不然框整次都不出現"""
    CHECK = {"frame_timestamp": "104"}
    POINT = {"frame_timestamp": "104", "pixel_u": "319", "pixel_v": "239", "depth_m": "10.0"}

    def setUp(self):
        self.history = PoseHistory()
        self.history.add((100, *LEVEL_EAST))

    def test_check_waits_for_the_pose(self):
        place = Place(checked_place, self.CHECK, 9.0)
        self.assertIsNone(place.find(self.history))
        self.history.add((116, *LEVEL_EAST))
        self.assertEqual(place.find(self.history), ((0, 0, 1.0), 0.0))  # 相機 10 m、離地 9 m：地面在 1 m

    def test_place_stays_when_the_history_is_gone(self):
        self.history.add((116, *LEVEL_EAST))
        place = Place(checked_place, self.CHECK, 9.0)
        place.find(self.history)
        self.assertIsNotNone(place.find(PoseHistory()))

    def test_no_height_or_frame_means_no_place(self):
        self.history.add((116, *LEVEL_EAST))
        self.assertIsNone(checked_place(self.history, self.CHECK, None))
        self.assertIsNone(checked_place(self.history, {"frame_timestamp": "null"}, 9.0))

    def test_suggestion_uses_the_pixel_centre(self):
        self.history.add((116, *LEVEL_EAST))
        (x, y, z), yaw_rad = suggested_place(self.history, self.POINT)
        for got, want in ((x, 0.00902), (y, 0.00902), (z, 0.0), (yaw_rad, 0.0)):  # 半個像素 = 0.5 / 55.4256 m
            self.assertAlmostEqual(got, want, places=4)


class Pictures(unittest.TestCase):
    """影像常比同一刻的姿態早到幾毫秒，要等姿態到了才能畫框"""

    def setUp(self):
        self.history, self.pictures = PoseHistory(), PictureQueue()
        self.history.add((100, *LEVEL_EAST))

    def test_picture_waits_for_the_pose_after_it(self):
        self.pictures.add((104, 1, 1, b"abc"))
        self.assertIsNone(self.pictures.newest_ready(self.history))
        self.history.add((116, *LEVEL_EAST))
        self.assertEqual(self.pictures.newest_ready(self.history)[0], 104)
        self.assertIsNotNone(self.history.at(104))
        self.assertIsNone(self.pictures.newest_ready(self.history))  # 每張只給一次

    def test_skips_to_the_newest(self):
        for t in (104, 108, 130):
            self.pictures.add((t, 1, 1, b"abc"))
        self.history.add((116, *LEVEL_EAST))
        self.assertEqual(self.pictures.newest_ready(self.history)[0], 108)
        self.history.add((133, *LEVEL_EAST))
        self.assertEqual(self.pictures.newest_ready(self.history)[0], 130)

    def test_old_pictures_after_a_restart_are_dropped(self):
        self.pictures.add((104, 1, 1, b"abc"))
        self.pictures.add((5, 1, 1, b"abc"))  # 模擬重開，時間從頭
        self.history.add((8, *LEVEL_EAST))
        self.assertEqual(self.pictures.newest_ready(self.history)[0], 5)
        self.history.add((200, *LEVEL_EAST))
        self.assertIsNone(self.pictures.newest_ready(self.history))


class ReadRecords(unittest.TestCase):
    def test_reads_poses_and_images(self):
        row = (100.0, *map(float, LEVEL_EAST))
        stream = io.BytesIO(b"P" + struct.pack("<11d", *row) + image(133, 2, 1, b"abcdef"))
        self.assertEqual(list(read_records(stream)), [("P", row), ("I", (133, 2, 1, b"abcdef"))])

    def test_truncated_record_ends_quietly(self):
        self.assertEqual(list(read_records(io.BytesIO(image(1, 640, 480, b"\0" * 10)))), [])
        self.assertEqual(list(read_records(io.BytesIO(b"P1234"))), [])


class ZoneCorners(unittest.TestCase):
    def test_square_around_the_centre(self):
        corners = {(round(x, 3), round(y, 3), z) for x, y, z in zone_corners((2, 3, 1), 0.0, 1.0)}
        self.assertEqual(corners, {(2.5, 3.5, 1), (2.5, 2.5, 1), (1.5, 3.5, 1), (1.5, 2.5, 1)})

    def test_turns_with_the_heading(self):
        corners = zone_corners((0, 0, 0), 0.7853981634, 1.0)  # 轉 45°，角在軸上，離中心 0.707 m
        self.assertAlmostEqual(max(x for x, _, _ in corners), 0.7071, places=4)


if __name__ == "__main__":
    unittest.main()
