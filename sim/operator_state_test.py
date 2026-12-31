#!/usr/bin/env python3
"""operator_state.py 的測試，不用開模擬：python3 sim/operator_state_test.py（M7 01）"""
import re
import unittest
from pathlib import Path

from operator_state import REASON_TEXT, OperatorState, fly_arguments, parse_line

SPEC_STRINGS = Path(__file__).resolve().parent.parent / "src/core/spec_strings.cpp"
FOUND = ("drop_suggestion request_id={} request_session_id=7 frame_timestamp=36500 ok=true pixel_u=153 pixel_v=110 "
         "forward_m=1.750 right_m=-2.250 north_m=11.349 east_m=-2.252 down_m=0.240 depth_m=7.477 height_diff_m=-0.769 "
         "reason=null session_id=8 seq=590 timestamp=36600")
NOT_FOUND = ("drop_suggestion request_id={} request_session_id=7 frame_timestamp=36500 ok=false reason=terrain "
             "counts={{terrain:80,too_high:3}} session_id=8 seq=590 timestamp=36600")
CHECK_OK = "drop_check request_id={} request_session_id=7 frame_timestamp=53300 ok=true reason=null session_id=8 seq=7 timestamp=53312"
CHECK_BAD = ("drop_check request_id={} request_session_id=7 frame_timestamp=53300 ok=false reason=hole counts={{hole:10}} "
             "session_id=8 seq=7 timestamp=53312")


def line(text):
    return f"[   1.000 s] {text}\n"


def ask(state, key, reply, request_id=0, now_s=0.0):
    """按一個鍵，開發板馬上回答"""
    state.request(key, now_s)
    name = "check_request" if key == "c" else "suggest_request"
    state.on_line(line(f"sent {name} request_id={request_id}"), now_s)
    state.on_line(line(reply.format(request_id)), now_s)


class ParseLine(unittest.TestCase):
    def test_result_fields(self):
        kind, fields = parse_line(line(FOUND.format(3)))
        self.assertEqual((kind, fields["request_id"], fields["ok"], fields["pixel_u"]), ("drop_suggestion", "3", "true", "153"))

    def test_discarded_and_other_lines_are_ignored(self):
        self.assertIsNone(parse_line(line("discarded " + FOUND.format(0))))
        self.assertIsNone(parse_line(line("resent suggest_request request_id=0")))
        self.assertIsNone(parse_line("commands: suggest, next, check, drop, delay <ms>, restart\n"))

    def test_exclude_last_request_has_its_id(self):
        kind, fields = parse_line(line("sent suggest_request exclude_last=true request_id=4"))
        self.assertEqual((kind, fields["request_id"]), ("sent", "4"))


class Suggest(unittest.TestCase):
    def setUp(self):
        self.state = OperatorState()

    def test_waits_for_the_answer_then_can_fly(self):
        self.assertFalse(self.state.can("g"))
        self.state.request("s", 0.0)
        self.assertFalse(any(map(self.state.can, "sngc")))
        self.state.on_line(line("sent suggest_request request_id=0"), 0.0)
        self.state.on_line(line(FOUND.format(0)), 0.1)
        self.assertTrue(all(map(self.state.can, "sngc")))
        self.assertEqual(self.state.message, "推薦：前方 1.8 m、左邊 2.2 m")

    def test_not_found_shows_the_reason_and_cannot_fly(self):
        ask(self.state, "s", NOT_FOUND)
        self.assertFalse(self.state.can("g"))
        self.assertIsNone(self.state.suggestion)
        self.assertEqual(self.state.message, "找不到可以投的地方：地形都不合格")

    def test_reply_timeout(self):
        self.state.request("s", 0.0)
        self.state.tick(5.0, None)
        self.assertFalse(self.state.can("s"))
        self.state.tick(5.1, None)
        self.assertTrue(self.state.can("s"))
        self.assertEqual(self.state.message, "開發板沒有回答")

    def test_late_reply_is_not_the_next_answer(self):
        self.state.request("s", 0.0)
        self.state.on_line(line("sent suggest_request request_id=0"), 0.0)
        self.state.tick(5.1, None)
        self.state.request("s", 6.0)
        self.state.on_line(line(FOUND.format(0)), 6.0)  # 新的請求還沒送出去
        self.state.on_line(line("sent suggest_request request_id=1"), 6.0)
        self.state.on_line(line(FOUND.format(0)), 6.1)
        self.assertIsNone(self.state.suggestion)
        self.state.on_line(line(FOUND.format(1)), 6.2)
        self.assertIsNotNone(self.state.suggestion)

    def test_new_suggestion_clears_old_results(self):
        ask(self.state, "s", FOUND)
        ask(self.state, "c", CHECK_OK, 1)
        self.state.request("n", 1.0)
        self.assertIsNone(self.state.suggestion)
        self.assertIsNone(self.state.check)


class Check(unittest.TestCase):
    def setUp(self):
        self.state = OperatorState()
        self.state.tick(0.0, (0.0, 0.0, 5.0))

    def test_result_text(self):
        ask(self.state, "c", CHECK_OK)
        self.assertEqual(self.state.message, "可以投")
        ask(self.state, "c", CHECK_BAD, 1)
        self.assertEqual(self.state.message, "不能投：周圍高低差太大")
        self.assertEqual(self.state.check["ok"], "false")

    def test_expires_after_ten_seconds(self):
        ask(self.state, "c", CHECK_OK)
        self.state.tick(10.0, (0.0, 0.0, 5.0))
        self.assertIsNotNone(self.state.check)
        self.state.tick(10.1, (0.0, 0.0, 5.0))
        self.assertIsNone(self.state.check)
        self.assertNotIn("可以投", self.state.message)  # 文字也不能留著

    def test_expires_after_moving_half_a_metre(self):
        ask(self.state, "c", CHECK_OK)
        self.state.tick(1.0, (0.3, 0.4, 9.0))  # 水平剛好 0.5 m，高度不算
        self.assertIsNotNone(self.state.check)
        self.state.tick(2.0, (0.3, 0.41, 5.0))
        self.assertIsNone(self.state.check)

    def test_check_keeps_the_suggestion(self):
        ask(self.state, "s", FOUND)
        ask(self.state, "c", CHECK_OK, 1)
        self.assertIsNotNone(self.state.suggestion)


class Flight(unittest.TestCase):
    def setUp(self):
        self.state = OperatorState()
        ask(self.state, "s", FOUND)
        ask(self.state, "c", CHECK_OK, 1)

    def test_no_keys_while_flying(self):
        self.state.fly_started()
        self.assertFalse(any(map(self.state.can, "sngc")))
        self.assertIsNone(self.state.check)
        self.assertIsNotNone(self.state.suggestion)
        self.state.fly_ended(True, "到了，懸停中")
        self.assertTrue(self.state.can("c"))

    def test_failure_shows_the_last_line(self):
        self.state.fly_started()
        self.state.fly_ended(False, "PX4 沒有接受 MAV_CMD_DO_SET_MODE")
        self.assertEqual(self.state.message, "飛行失敗：PX4 沒有接受 MAV_CMD_DO_SET_MODE")

    def test_can_steer_except_while_flying(self):
        self.assertTrue(self.state.can_steer())
        self.state.request("s", 1.0)
        self.assertTrue(self.state.can_steer())
        self.state.fly_started()
        self.assertFalse(self.state.can_steer())

    def test_manual_failure_shows_the_last_line(self):
        self.state.manual_ended(True, "已切回懸停")
        self.assertEqual(self.state.message, "可以投")  # 正常結束不蓋掉回答
        self.state.manual_ended(False, "還在地上")
        self.assertEqual(self.state.message, "手動操控中斷：還在地上")

    def test_taking_over_again_clears_only_the_old_failure(self):
        self.state.manual_started()
        self.assertEqual(self.state.message, "可以投")
        self.state.manual_ended(False, "還在地上")
        self.state.manual_started()
        self.assertEqual(self.state.message, "")

    def test_flight_height_follows_the_ground(self):
        # 起飛點的地面在 PX4 原點下方 0.24 m，相機要在推薦點的地面上方 4.5 m
        self.assertEqual(fly_arguments({"north_m": "1", "east_m": "-2", "down_m": "0.240"}), ["1.000", "-2.000", "4.500"])
        self.assertEqual(fly_arguments({"north_m": "1", "east_m": "-2", "down_m": "0.000"})[2], "4.740")
        self.assertEqual(fly_arguments({"north_m": "1", "east_m": "-2", "down_m": "1.240"})[2], "3.500")


class Board(unittest.TestCase):
    def setUp(self):
        self.state = OperatorState()

    def test_height(self):
        self.state.on_line(line("height x30 (agl null x0), last agl=7.512"), 0.0)
        self.assertEqual(self.state.agl_m, 7.512)
        self.state.on_line(line("height x30 (agl null x30), last agl=null"), 1.0)
        self.assertIsNone(self.state.agl_m)

    def test_warning_before_and_after_heartbeats(self):
        self.state.tick(0.0, None)
        self.assertEqual(self.state.board_warning, "沒有收到開發板")
        self.state.on_line(line("heartbeat state=ok fps=10 session_id=8 seq=1 timestamp=100"), 1.0)
        self.state.tick(4.0, None)
        self.assertIsNone(self.state.board_warning)
        self.state.tick(4.1, None)
        self.assertEqual(self.state.board_warning, "沒有收到開發板")
        self.assertIsNone(self.state.agl_m)

    def test_warning_from_the_board(self):
        self.state.on_line(line("heartbeat state=no_px4 fps=10 session_id=8 seq=1 timestamp=100"), 0.0)
        self.state.tick(0.1, None)
        self.assertEqual(self.state.board_warning, "開發板：沒有飛控資料")

    def test_server_ended(self):
        self.state.server_ended("bind: Address already in use")
        self.assertEqual(self.state.message, "假 server 結束了：bind: Address already in use")
        self.assertFalse(any(map(self.state.can, "sngc")))

    def test_server_ended_message_is_not_replaced(self):
        ask(self.state, "c", CHECK_OK)
        self.state.request("s", 1.0)
        self.state.fly_started()
        self.state.server_ended("Killed")
        self.state.tick(20.0, None)
        self.state.fly_ended(True, "到了，懸停中")
        self.state.reset()
        self.assertEqual(self.state.message, "假 server 結束了：Killed")
        self.assertIsNone(self.state.check)

    def test_simulation_restart_clears_everything(self):
        ask(self.state, "s", FOUND)
        self.state.request("c", 1.0)
        self.state.reset()
        self.assertIsNone(self.state.suggestion)
        self.assertTrue(self.state.can("s"))

    def test_every_reason_has_text(self):
        reasons = set(re.findall(r'case (?:Check|Suggest)Reason::\w+: return "(\w+)"', SPEC_STRINGS.read_text()))
        self.assertGreater(len(reasons), 10)
        self.assertEqual(reasons, set(REASON_TEXT))


class Drop(unittest.TestCase):
    def setUp(self):
        self.state = OperatorState()
        self.state.tick(0.0, (0.0, 0.0, 5.0))
        ask(self.state, "c", CHECK_OK)

    def test_only_while_the_check_says_yes(self):
        self.assertFalse(OperatorState().can("d"))
        self.assertTrue(self.state.can("d"))
        ask(self.state, "c", CHECK_BAD, request_id=1)
        self.assertFalse(self.state.can("d"))

    def test_not_after_the_check_expires(self):
        self.state.tick(10.1, (0.0, 0.0, 5.0))
        self.assertFalse(self.state.can("d"))

    def test_not_while_flying(self):
        self.state.fly_started()
        self.assertFalse(self.state.can("d"))

    def test_steering_cancels_the_check(self):
        self.state.steered()
        self.assertFalse(self.state.can("d"))
        self.assertEqual(self.state.message, "手動移動過了，停穩後再按 C")

    def test_steering_cancels_a_check_still_waiting(self):
        self.state.request("c", 1.0)
        self.state.on_line(line("sent check_request request_id=1"), 1.0)
        self.state.steered()
        self.state.on_line(line(CHECK_OK.format(1)), 1.1)
        self.assertFalse(self.state.can("d"))
        self.assertTrue(self.state.can("c"))

    def test_steering_does_not_cancel_a_suggestion(self):
        self.state.request("s", 1.0)
        self.state.on_line(line("sent suggest_request request_id=1"), 1.0)
        self.state.steered()
        self.state.on_line(line(FOUND.format(1)), 1.1)
        self.assertIsNotNone(self.state.suggestion)

    def test_nothing_else_while_dropping(self):
        ask(self.state, "s", FOUND, request_id=1)
        ask(self.state, "c", CHECK_OK, request_id=2)
        self.state.drop_started()
        self.assertFalse(any(map(self.state.can, "sngcd")))
        self.assertFalse(self.state.can_steer())

    def test_only_once(self):
        self.state.drop_started()
        self.state.drop_ended(True, "")
        self.assertEqual(self.state.message, "已投放")
        self.assertTrue(self.state.can_steer())
        self.state.tick(10.1, (0.0, 0.0, 5.0))
        self.assertEqual(self.state.message, "已投放")  # 不被「確認過期」蓋掉
        ask(self.state, "c", CHECK_OK, request_id=1)
        self.assertFalse(self.state.can("d"))

    def test_cancelled_check_after_the_drop_does_not_look_pending(self):
        self.state.drop_started()
        self.state.drop_ended(True, "")
        self.state.request("c", 1.0)
        self.state.steered()
        self.assertEqual(self.state.message, "手動移動過了，停穩後再按 C")

    def test_can_retry_after_a_failure(self):
        self.state.drop_started()
        self.state.drop_ended(False, "箱子沒有往下掉")
        self.assertEqual(self.state.message, "投放失敗：箱子沒有往下掉")
        self.assertTrue(self.state.can("d"))

    def test_new_simulation_has_a_new_box(self):
        self.state.drop_started()
        self.state.drop_ended(True, "")
        self.state.reset()
        ask(self.state, "c", CHECK_OK, request_id=1)
        self.assertTrue(self.state.can("d"))

    def test_new_simulation_while_dropping(self):
        self.state.drop_started()
        self.state.reset()
        self.state.drop_ended(False, "容器不見了")
        self.assertTrue(self.state.can("s"))


class Guide(unittest.TestCase):
    """面板提示下一步按什麼、確認還有效幾秒（M7 04）"""

    def setUp(self):
        self.state = OperatorState()
        self.state.tick(0.0, (0.0, 0.0, 5.0))

    def test_follows_the_steps(self):
        self.assertEqual(self.state.next_key(), "s")
        ask(self.state, "s", NOT_FOUND)
        self.assertEqual(self.state.next_key(), "s")
        ask(self.state, "s", FOUND, request_id=1)
        self.assertEqual(self.state.next_key(), "g")
        self.state.fly_started()
        self.assertIsNone(self.state.next_key())
        self.state.fly_ended(True, "")
        self.assertEqual(self.state.next_key(), "c")
        ask(self.state, "c", CHECK_OK, request_id=2)
        self.assertEqual(self.state.next_key(), "d")
        self.state.drop_started()
        self.state.drop_ended(True, "")
        self.assertIsNone(self.state.next_key())

    def test_bad_check_suggests_another_place(self):
        ask(self.state, "s", FOUND)
        self.state.fly_started()
        self.state.fly_ended(True, "")
        ask(self.state, "c", CHECK_BAD, request_id=1)
        self.assertEqual(self.state.next_key(), "n")

    def test_failed_flight_flies_again(self):
        ask(self.state, "s", FOUND)
        self.state.fly_started()
        self.state.fly_ended(False, "PX4 拒絕")
        self.assertEqual(self.state.next_key(), "g")

    def test_expired_check_checks_again(self):
        ask(self.state, "s", FOUND)
        self.state.fly_started()
        self.state.fly_ended(True, "")
        ask(self.state, "c", CHECK_OK, request_id=1)
        self.state.tick(10.1, (0.0, 0.0, 5.0))
        self.assertEqual(self.state.next_key(), "c")

    def test_seconds_left(self):
        self.assertIsNone(self.state.check_left_s(0.0))
        ask(self.state, "c", CHECK_OK, now_s=2.0)
        self.assertEqual(self.state.check_left_s(5.0), 7.0)


if __name__ == "__main__":
    unittest.main()
