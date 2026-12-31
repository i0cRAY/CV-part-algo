#!/usr/bin/env python3
"""manual_control.py 的測試，不用開模擬：python3 sim/manual_control_test.py（M7 02）"""
import math
import unittest

from manual_control import FLOOR_DOWN_M, LEASH_M, ManualControl, Stick, parse_stick, stick_from_keys, wants_descent

EAST, NORTH = math.pi / 2, 0.0
STEP_S = 0.05
RELEASED = Stick(0, 0, 0, 0)


def fly(control, stick, seconds, follow=True):
    """按住 seconds 秒；follow：無人機完全跟得上設定點"""
    for _ in range(round(seconds / STEP_S)):
        control.step(stick, STEP_S, control.target if follow else (0.0, 0.0, -10.0))


class Directions(unittest.TestCase):
    def moved(self, stick, yaw_rad):
        control = ManualControl((0.0, 0.0, -10.0), yaw_rad)
        fly(control, stick, 3)
        return control

    def test_forward_follows_the_heading(self):  # NED：第一個是北，第二個是東
        north, east, down = self.moved(Stick(1, 0, 0, 0), EAST).target
        self.assertAlmostEqual(north, 0)
        self.assertGreater(east, 2)
        self.assertEqual(down, -10)
        self.assertGreater(self.moved(Stick(1, 0, 0, 0), NORTH).target[0], 2)

    def test_right_of_east_is_south(self):
        north, east, _ = self.moved(Stick(0, 1, 0, 0), EAST).target
        self.assertLess(north, -2)
        self.assertAlmostEqual(east, 0)

    def test_up_is_negative_down(self):
        self.assertLess(self.moved(Stick(0, 0, 1, 0), EAST).target[2], -11)

    def test_right_turn_is_clockwise(self):
        self.assertGreater(self.moved(Stick(0, 0, 0, 1), NORTH).yaw_rad, 0.5)

    def test_yaw_stays_within_half_turn(self):
        control = ManualControl((0.0, 0.0, -10.0), math.pi - 0.01)
        fly(control, Stick(0, 0, 0, 1), 1)
        self.assertLess(control.yaw_rad, 0)


class Speed(unittest.TestCase):
    def setUp(self):
        self.control = ManualControl((0.0, 0.0, -10.0), NORTH)

    def test_one_metre_per_second(self):
        fly(self.control, Stick(1, 0, 0, 0), 3)
        self.assertAlmostEqual(math.hypot(*self.control.velocity), 1.0)

    def test_diagonal_is_not_faster(self):
        fly(self.control, Stick(1, 1, 0, 0), 3)
        self.assertAlmostEqual(math.hypot(*self.control.velocity), 1.0)

    def test_starts_gently(self):
        self.control.step(Stick(1, 0, 0, 0), STEP_S, (0.0, 0.0, -10.0))
        self.assertAlmostEqual(self.control.velocity[0], 0.035)  # 0.7 m/s² × 0.05 s

    def test_acceleration_is_reported(self):  # 給 PX4 提早煞車用
        fly(self.control, Stick(1, 0, 0, 0), 0.5)
        self.assertAlmostEqual(self.control.acceleration[0], 0.7)
        fly(self.control, Stick(1, 0, 0, 0), 2)
        self.assertEqual(self.control.acceleration, (0.0, 0.0, 0.0))
        fly(self.control, RELEASED, 0.5)
        self.assertAlmostEqual(self.control.acceleration[0], -0.7)

    def test_release_stops_within_a_second_and_a_half(self):
        fly(self.control, Stick(1, 0, 0, 0), 3)
        before = self.control.target[0]
        fly(self.control, RELEASED, 1.5)
        self.assertEqual(self.control.velocity, (0.0, 0.0, 0.0))
        self.assertLess(self.control.target[0] - before, 0.75)  # v² / 2a = 0.71 m


class Limits(unittest.TestCase):
    def test_does_not_go_below_the_floor(self):
        control = ManualControl((0.0, 0.0, -4.0), NORTH)
        fly(control, Stick(0, 0, -1, 0), 10)
        self.assertAlmostEqual(control.target[2], FLOOR_DOWN_M)
        self.assertEqual((control.velocity[2], control.acceleration[2]), (0, 0))
        self.assertAlmostEqual(FLOOR_DOWN_M, -2.91)  # 相機離地 3 m，在地上時相機已經離地 0.09 m

    def test_taking_over_below_the_floor_does_not_jump(self):
        control = ManualControl((0.0, 0.0, -1.0), NORTH)
        fly(control, Stick(1, 0, -1, 0), 1)
        self.assertEqual(control.target[2], -1.0)
        fly(control, Stick(0, 0, 1, 0), 1)
        self.assertLess(control.target[2], -1.0)

    def test_does_not_run_ahead_of_a_stuck_drone(self):
        control = ManualControl((0.0, 0.0, -10.0), NORTH)
        fly(control, Stick(1, 0, 0, 0), 20, follow=False)
        self.assertLessEqual(control.target[0], LEASH_M + 0.1)
        fly(control, Stick(-1, 0, 0, 0), 5, follow=False)  # 卡住後可以退回來
        self.assertLess(control.target[0], 1)


class Keys(unittest.TestCase):
    def test_each_key(self):
        for key, stick in (("Up", (1, 0, 0, 0)), ("Down", (-1, 0, 0, 0)), ("Right", (0, 1, 0, 0)), ("Left", (0, -1, 0, 0)),
                           ("Page_Up", (0, 0, 1, 0)), ("Page_Down", (0, 0, -1, 0)), ("r", (0, 0, 1, 0)), ("f", (0, 0, -1, 0)), ("e", (0, 0, 0, 1)), ("q", (0, 0, 0, -1))):
            self.assertEqual(stick_from_keys({key}, 7.5), Stick(*stick), key)

    def test_opposite_keys_cancel(self):
        self.assertEqual(stick_from_keys({"Up", "Down", "Right"}, 7.5), Stick(0, 1, 0, 0))

    def test_two_keys_for_the_same_direction_count_once(self):  # parse_stick 只收 -1、0、1
        self.assertEqual(stick_from_keys({"r", "Page_Up"}, 7.5).up, 1)
        self.assertEqual(stick_from_keys({"f", "Page_Down"}, 7.5).up, -1)

    def test_wants_to_descend(self):
        self.assertTrue(wants_descent({"f", "Up"}))
        self.assertTrue(wants_descent({"Page_Down"}))
        self.assertFalse(wants_descent({"r", "q"}))

    def test_no_descent_when_low_or_unknown(self):
        self.assertEqual(stick_from_keys({"Page_Down"}, 3.51).up, -1)
        self.assertEqual(stick_from_keys({"Page_Down"}, 3.5).up, 0)
        self.assertEqual(stick_from_keys({"Page_Down", "Up"}, None), Stick(1, 0, 0, 0))
        self.assertEqual(stick_from_keys({"Page_Up"}, None).up, 1)


class ParseStick(unittest.TestCase):
    def test_line(self):
        self.assertEqual(parse_stick("1 -1 0 1\n"), Stick(1, -1, 0, 1))

    def test_broken_line_means_released(self):
        for line in ("", "1 0\n", "a b c d\n", "9 0 0 0\n", "nan 0 0 0\n"):
            self.assertEqual(parse_stick(line), RELEASED)


if __name__ == "__main__":
    unittest.main()
