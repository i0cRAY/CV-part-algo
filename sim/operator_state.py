"""備案視窗的操作狀態：讀假 server 印的字、什麼時候能按哪個鍵、結果多久失效。只有邏輯，時間由呼叫端傳進來。

給 operator_view.py 用。合格與否、原因、推薦點都用開發板回的，這裡不判斷。設計見
docs/superpowers/specs/2026-12-31-operator-view-design.md
"""
import math
import re

REPLY_TIMEOUT_S = 5
HEARTBEAT_TIMEOUT_S = 3
CHECK_VALID_S = 10            # spec §7 的提案：過了 10 秒或水平移動超過 0.5 m，確認的結果就清掉
CHECK_VALID_M = 0.5
DROP_CAMERA_M = 4.5           # 投放高度，從相機量（spec §11）
TAKEOFF_GROUND_DOWN_M = 0.24  # 起飛點的地面在 PX4 原點下方多少：相機在機身下 0.15 m，再加 fly.py 的 CAMERA_UP_M

# 原因代碼 → 畫面上的字（spec §7、§8.6）
REASON_TEXT = {
    "hole": "周圍高低差太大",
    "rough": "地面不平",
    "slope": "坡度太大",
    "invalid_depth": "深度無效太多",
    "too_low": "太低",
    "too_high": "太高",
    "tilted": "機身太斜",
    "moving": "還在移動",
    "no_depth": "沒有深度",
    "no_px4": "沒有飛控資料",
    "terrain": "地形都不合格",
    "excluded": "都在排除範圍",
}

LINE = re.compile(r"\[ *[\d.]+ s\] (drop_suggestion|drop_check|heartbeat|height|sent) (.*)")
FIELD = re.compile(r"(\w+)=(\S+)")


def parse_line(line):
    """假 server 印的一行 → (種類, 欄位)；用不到的（丟掉的訊息、重送、說明）回 None"""
    found = LINE.match(line)
    return (found[1], dict(FIELD.findall(found[2]))) if found else None


def fly_arguments(point):
    """推薦的位置 → fly.sh 的 north、east、相機離地。fly.py 假設目標的地面跟起飛點一樣高，差多少用 down_m 補回來"""
    camera_m = DROP_CAMERA_M + TAKEOFF_GROUND_DOWN_M - float(point["down_m"])
    return [f"{float(v):.3f}" for v in (point["north_m"], point["east_m"], camera_m)]


def suggestion_text(point):
    forward_m, right_m = float(point["forward_m"]), float(point["right_m"])
    return (f"推薦：{'前方' if forward_m >= 0 else '後方'} {abs(forward_m):.1f} m、"
            f"{'右邊' if right_m >= 0 else '左邊'} {abs(right_m):.1f} m")


MANUAL_FAILED = "手動操控中斷："


class OperatorState:
    def __init__(self):
        self.suggestion = None     # 找到的推薦（假 server 印的欄位）
        self.check = None          # 還有效的確認結果
        self.agl_m = None
        self._message = "按 S 推薦"
        self.board_warning = None
        self.flying = False
        self._arrived = False      # 已經用 G 飛到現在的推薦點
        self.dropping = False
        self._dropped = False      # 箱子已經投了，沒有第二個
        self._server_error = None  # 假 server 結束的原因，之後不會被別的訊息蓋掉
        self._waiting_since_s = None
        self._waiting_key = None
        self._request_id = None    # 正在等的請求；假 server 印出 sent 之前還不知道
        self._heartbeat = None     # (收到的時間, state)
        self._base = None          # 機身中心的世界座標
        self._checked_at = None    # (時間, 當時的 _base)

    @property
    def message(self):
        """最近一次的回答或錯誤"""
        return self._message if self._server_error is None else self._server_error

    def can(self, key):
        """key 是 s 推薦、n 換一個、g 飛過去、c 確認、d 投放"""
        idle = self._server_error is None and self.can_steer() and self._waiting_since_s is None
        if key == "g":
            return idle and self.suggestion is not None
        if key == "d":
            return idle and not self._dropped and self.check is not None and self.check["ok"] == "true"
        return idle

    def next_key(self):
        """照流程接下來按哪個鍵，在忙或已經投放時是 None。只是提示，別的鍵一樣能按"""
        if self._dropped:
            return None
        if self.check is not None:
            key = "d" if self.check["ok"] == "true" else "s" if self.suggestion is None else "n"
        elif self.suggestion is None:
            key = "s"
        else:
            key = "c" if self._arrived else "g"
        return key if self.can(key) else None

    def check_left_s(self, now_s):
        """確認的結果還有效幾秒，沒有結果時是 None"""
        return None if self.check is None else max(0.0, CHECK_VALID_S - (now_s - self._checked_at[0]))

    def can_steer(self):
        """能不能手動操控。等開發板回答時也可以"""
        return not self.flying and not self.dropping

    def steered(self):
        """正在手動移動：確認的結果不能用了，還沒回來的也是"""
        waiting_check = self._waiting_since_s is not None and self._waiting_key == "c"
        if waiting_check:
            self._waiting_since_s = None
        if waiting_check or self.check is not None:
            self.check = None
            if waiting_check or not self._dropped:
                self._message = "手動移動過了，停穩後再按 C"

    def request(self, key, now_s):
        """送出推薦、換一個或確認"""
        self._waiting_since_s, self._waiting_key, self._request_id = now_s, key, None
        self.check = None
        if key != "c":
            self.suggestion = None
            self._arrived = False
        self._message = "確認中…" if key == "c" else "找投放點中…"

    def on_line(self, line, now_s):
        parsed = parse_line(line)
        if parsed is None:
            return
        kind, fields = parsed
        if kind == "heartbeat":
            self._heartbeat = (now_s, fields["state"])
        elif kind == "height":
            self.agl_m = None if fields["agl"] == "null" else float(fields["agl"])
        elif self._waiting_since_s is None:
            return
        elif kind == "sent":
            self._request_id = fields["request_id"]
        elif fields["request_id"] == self._request_id:
            self._waiting_since_s = None
            self._on_result(kind, fields, now_s)

    def _on_result(self, kind, fields, now_s):
        ok = fields["ok"] == "true"
        if kind == "drop_check":
            self.check, self._checked_at = fields, (now_s, self._base)
            self._message = "可以投" if ok else f"不能投：{REASON_TEXT[fields['reason']]}"
        elif ok:
            self.suggestion = fields
            self._message = suggestion_text(fields)
        else:
            self._message = f"找不到可以投的地方：{REASON_TEXT[fields['reason']]}"

    def tick(self, now_s, base):
        """時間前進。base 是機身中心現在的世界座標，不知道時是 None"""
        self._base = base
        if self._waiting_since_s is not None and now_s - self._waiting_since_s > REPLY_TIMEOUT_S:
            self._waiting_since_s = None
            self._message = "開發板沒有回答"
        if self.check is not None:
            checked_s, checked_base = self._checked_at
            moved = base is not None and checked_base is not None and math.dist(base[:2], checked_base[:2]) > CHECK_VALID_M
            if moved or now_s - checked_s > CHECK_VALID_S:
                self.check = None
                if not self._dropped and not self.dropping:
                    self._message = "確認的結果過期了，要投之前再按 C"
        if self._heartbeat is None or now_s - self._heartbeat[0] > HEARTBEAT_TIMEOUT_S:
            self.board_warning = "沒有收到開發板"
            self.agl_m = None
        else:
            state = self._heartbeat[1]
            self.board_warning = None if state == "ok" else f"開發板：{REASON_TEXT[state]}"

    def fly_started(self):
        self.flying = True
        self._arrived = False
        self.check = None
        self._message = "飛往推薦點…"

    def fly_ended(self, ok, last_line):
        self.flying = False
        self._arrived = ok
        self._message = "到了，按 C 確認" if ok else f"飛行失敗：{last_line}"

    def drop_started(self):
        self.dropping = True
        self._message = "投放中…"

    def drop_ended(self, ok, last_line):
        self.dropping = False
        self._dropped = self._dropped or ok
        self._message = "已投放" if ok else f"投放失敗：{last_line}"

    def manual_started(self):
        if self._message.startswith(MANUAL_FAILED):
            self._message = ""

    def manual_ended(self, ok, last_line):
        if not ok:
            self._message = f"{MANUAL_FAILED}{last_line}"

    def server_ended(self, last_line):
        self._server_error = f"假 server 結束了：{last_line}"
        self.check = self._waiting_since_s = None

    def reset(self):
        """模擬重開：舊的位置和結果都不能用了"""
        self.suggestion = self.check = self._waiting_since_s = None
        self._dropped = self._arrived = False
        self._message = "模擬重開了，按 S 推薦"
