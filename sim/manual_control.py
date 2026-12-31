"""手動操控的計算：按鍵狀態 → PX4 的位置、速度、加速度設定點。只有計算，給 manual.py 和 operator_view.py 用（M7 02）。

座標是 PX4 的 NED，機頭方向從北往東（順時針）為正。
"""
import math
from typing import NamedTuple

SPEED_MPS = 1.0
CLIMB_MPS = 0.5
TURN_RADPS = math.radians(30)
ACCELERATION_MPS2 = 0.7  # 再大的話 PX4 放開後會衝過頭（1.0 時實測 0.6 m）
MIN_CAMERA_M = 3.0      # 相機離起飛點的地面最低多少
CAMERA_UP_M = 0.09      # 在地上時相機離地，跟 fly.py 一樣
FLOOR_DOWN_M = -(MIN_CAMERA_M - CAMERA_UP_M)
LOWEST_AGL_M = 3.5      # 開發板量到的高度在這以下就不再下降：地面比起飛點高時 MIN_CAMERA_M 擋不住。高度每秒才更新一次，所以多留一點
LEASH_M = 2.0           # 設定點最多超前無人機多少：撞到東西時不能一直往前累積，不然脫困時會突然衝出去


class Stick(NamedTuple):
    """每個方向是 −1、0、1"""
    forward: int
    right: int
    up: int
    turn_right: int


# 鍵名（GDK）→ Stick 的哪一個方向、正負。有的鍵盤沒有 Page Up／Page Down，所以升降也可以用 R／F
KEYS = {"Up": ("forward", 1), "Down": ("forward", -1), "Right": ("right", 1), "Left": ("right", -1),
        "r": ("up", 1), "f": ("up", -1), "Page_Up": ("up", 1), "Page_Down": ("up", -1),
        "e": ("turn_right", 1), "q": ("turn_right", -1)}


def may_descend(agl_m):
    return agl_m is not None and agl_m > LOWEST_AGL_M


def wants_descent(pressed):
    return any(KEYS[key] == ("up", -1) for key in pressed)


def stick_from_keys(pressed, agl_m):
    """按著的鍵（KEYS 的鍵名）→ Stick。agl_m 是開發板量的高度，太低或量不到（None）時不下降"""
    directions = dict.fromkeys(Stick._fields, 0)
    for key in pressed:
        direction, sign = KEYS[key]
        directions[direction] += sign
    directions = {name: max(-1, min(value, 1)) for name, value in directions.items()}  # 同一個方向按了兩個鍵
    if not may_descend(agl_m):
        directions["up"] = max(0, directions["up"])
    return Stick(**directions)


def parse_stick(line):
    """視窗送來的一行「前 右 上 右轉」；看不懂的當作全部放開"""
    fields = line.split()
    if len(fields) != len(Stick._fields) or any(f not in ("-1", "0", "1") for f in fields):
        return Stick(0, 0, 0, 0)
    return Stick(*map(int, fields))


class ManualControl:
    def __init__(self, position, yaw_rad):
        self.target = tuple(position)
        self.velocity = (0.0, 0.0, 0.0)
        self.acceleration = (0.0, 0.0, 0.0)
        self.yaw_rad = yaw_rad

    def step(self, stick, dt_s, position):
        """往前算 dt_s 秒。position 是無人機現在的位置"""
        self.yaw_rad = math.remainder(self.yaw_rad + stick.turn_right * TURN_RADPS * dt_s, 2 * math.pi)
        cos, sin = math.cos(self.yaw_rad), math.sin(self.yaw_rad)
        size = max(1.0, math.hypot(stick.forward, stick.right))
        forward, right = SPEED_MPS * stick.forward / size, SPEED_MPS * stick.right / size
        wanted = (cos * forward - sin * right, sin * forward + cos * right, -CLIMB_MPS * stick.up)

        change = [w - v for w, v in zip(wanted, self.velocity)]
        limit = ACCELERATION_MPS2 * dt_s
        scale = min(1.0, limit / max(math.hypot(*change), limit))
        # 差一點點就直接到，放開後速度才會剛好是 0
        velocity = wanted if scale == 1.0 else tuple(v + scale * c for v, c in zip(self.velocity, change))

        acceleration = tuple((v - old) / dt_s for v, old in zip(velocity, self.velocity))
        target = [t + v * dt_s for t, v in zip(self.target, velocity)]
        ahead_m = math.dist(target, position)
        if ahead_m > LEASH_M and ahead_m > math.dist(self.target, position):
            self.velocity = self.acceleration = (0.0, 0.0, 0.0)
            return
        if target[2] > FLOOR_DOWN_M and velocity[2] > 0:
            # 接手時已經比下限低的話維持原高度，不會突然往上跳
            target[2] = max(FLOOR_DOWN_M, self.target[2])
            velocity = (velocity[0], velocity[1], 0.0)
            acceleration = (acceleration[0], acceleration[1], 0.0)
        self.target, self.velocity, self.acceleration = tuple(target), velocity, acceleration
