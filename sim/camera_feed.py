"""主機上讀 camera_stream.py 傳回來的畫面和姿態，算地面的點在畫面的哪裡。給 operator_view.py 用。

格式是 little-endian，一筆接一筆：
  姿態：b"P"，11 個 float64（drone_pose.truth_row）
  影像：b"I"，sim time（ms，uint64）、寬、高（uint32），接著寬 × 高 × 3 bytes 的 RGB
"""
import math
import struct
from collections import deque

from truth import camera_pose, lerp, pixel_ray

POSE, IMAGE = b"P", b"I"
POSE_FORMAT = struct.Struct("<11d")
IMAGE_FORMAT = struct.Struct("<QII")
HISTORY_MS = 10_000  # 姿態留多久，要比等開發板回答的時間長
MAX_WAITING_PICTURES = 5
IMAGE_WIDTH, IMAGE_HEIGHT = 640, 480  # 彩色相機，推薦的 pixel_u、pixel_v 是對它的


def read_exactly(stream, size):
    """讀滿 size bytes；資料斷了回 None"""
    data = stream.read(size)
    return data if len(data) == size else None


def read_records(stream):
    """給 ("P", 11 個數字) 或 ("I", (sim_ms, 寬, 高, RGB))，資料斷了就結束"""
    while kind := stream.read(1):
        layout = {POSE: POSE_FORMAT, IMAGE: IMAGE_FORMAT}[kind]
        head = read_exactly(stream, layout.size)
        if head is None:
            return
        values = layout.unpack(head)
        if kind == IMAGE:
            data = read_exactly(stream, values[1] * values[2] * 3)
            if data is None:
                return
            values = (*values, data)
        yield kind.decode(), values


class PoseHistory:
    """最近一段時間的真實姿態，用 sim time 查"""

    def __init__(self):
        self.times, self.rows = deque(), deque()

    def add(self, row):
        """row 是 drone_pose.truth_row。sim time 倒退（模擬重開）時清掉舊的，回 True"""
        sim_ms, row = row[0], list(row[1:])
        went_back = bool(self.times) and sim_ms < self.times[-1]
        if went_back:
            self.times.clear()
            self.rows.clear()
        # q 和 −q 是同一個姿態，內插前先轉到同一邊
        if self.rows and sum(a * b for a, b in zip(self.rows[-1][6:], row[6:])) < 0:
            row[6:] = [-v for v in row[6:]]
        self.times.append(sim_ms)
        self.rows.append(row)
        while self.times[0] < sim_ms - HISTORY_MS:
            self.times.popleft()
            self.rows.popleft()
        return went_back

    def at(self, sim_ms):
        """那一刻的 truth.camera_pose；前後沒有姿態時回 None"""
        row = lerp(self.rows, self.times, sim_ms)
        return None if row is None else camera_pose(row)

    def latest(self):
        """最新的 truth.camera_pose，還沒收到時回 None"""
        return camera_pose(self.rows[-1]) if self.rows else None


class PictureQueue:
    """還沒有姿態的影像。影像常比同一刻的姿態早到幾毫秒，馬上畫的話算不出框在哪，框會一直閃"""

    def __init__(self):
        self.waiting = deque(maxlen=MAX_WAITING_PICTURES)

    def add(self, picture):
        """picture 是 read_records 的影像。sim time 倒退（模擬重開）時丟掉舊的"""
        if self.waiting and picture[0] < self.waiting[-1][0]:
            self.waiting.clear()
        self.waiting.append(picture)

    def newest_ready(self, history):
        """後一筆姿態已經到了的影像裡最新的一張，沒有就回 None。更舊的丟掉"""
        ready = None
        while self.waiting and history.times and self.waiting[0][0] < history.times[-1]:
            ready = self.waiting.popleft()
        return ready


def ground_point(pose, u, v, depth_m, width, height):
    """畫面上的點 → 地面的世界座標（ENU）。pose 是 camera_pose，depth_m 是離相機的垂直距離"""
    eye, axes, _, _ = pose
    ray = pixel_ray(axes, u, v, width, height)
    scale = depth_m / -ray[2]
    return tuple(e + scale * r for e, r in zip(eye, ray))


def suggested_place(history, point):
    """推薦點 → (地面的世界座標, 當時的機頭方向)，用那一幀的真實姿態算；還沒有那一刻的姿態時回 None"""
    pose = history.at(int(point["frame_timestamp"]))
    if pose is None:
        return None
    u, v = int(point["pixel_u"]) + 0.5, int(point["pixel_v"]) + 0.5  # 像素捨去過，用像素中心
    return ground_point(pose, u, v, float(point["depth_m"]), IMAGE_WIDTH, IMAGE_HEIGHT), pose[3]


def checked_place(history, check, agl_m):
    """確認的是機身正下方，agl_m 是當時的高度；量不到高度就不知道地面在哪，回 None"""
    stamp = check["frame_timestamp"]
    pose = None if stamp == "null" else history.at(int(stamp))
    if pose is None or agl_m is None:
        return None
    eye, _, base, yaw_rad = pose
    return (base[0], base[1], eye[2] - agl_m), yaw_rad


class Place:
    """回答的框在哪。回答可能比那一幀後面的姿態早到，所以每次要畫時再試，算出來就固定"""

    def __init__(self, locate, *arguments):
        self.locate, self.arguments, self.found = locate, arguments, None

    def find(self, history):
        if self.found is None:
            self.found = self.locate(history, *self.arguments)
        return self.found


def zone_corners(centre, yaw_rad, side_m):
    """地面上以 centre 為中心、對齊機頭、邊長 side_m 的正方形，四個角依序繞一圈"""
    x, y, z = centre
    half = side_m / 2
    front = (half * math.cos(yaw_rad), half * math.sin(yaw_rad))
    left = (-front[1], front[0])
    return [(x + a * front[0] + b * left[0], y + a * front[1] + b * left[1], z)
            for a, b in ((1, 1), (1, -1), (-1, -1), (-1, 1))]
