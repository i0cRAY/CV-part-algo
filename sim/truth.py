"""measure.py 逐筆真值的讀法和 Gazebo 相機的像素方向。給 landmark_error.py、depth_noise.py 和 camera_feed.py 用。"""
import bisect
import math

HFOV = 1.0472     # 機型 model.sdf 的 horizontal_fov
MAX_GAP_MS = 100  # 真值、PX4 前後兩筆的間隔上限


def lerp(samples, times, t):
    """samples 的每一筆是一串數字，times 是它們的時間。前後兩筆線性內插，夾不住或隔太遠回 None"""
    i = bisect.bisect_right(times, t)
    if i == 0 or i == len(times) or times[i] - times[i - 1] > MAX_GAP_MS:
        return None
    a = (t - times[i - 1]) / (times[i] - times[i - 1])
    return [x + a * (y - x) for x, y in zip(samples[i - 1], samples[i])]


def camera_pose(row, yaw_rad=0.0, camera_shift=(0.0, 0.0, 0.0)):
    """一筆真值（不含時間）→ 相機位置、相機的前左上三個軸、機身中心位置、機頭方向（ENU，從東往北，rad）。
    yaw_rad、camera_shift 是故意弄錯真值用的（landmark_error.py 的自我檢查）"""
    n = math.hypot(*row[6:])
    w, x, y, z = (v / n for v in row[6:])
    h = yaw_rad / 2  # 自我檢查用：再繞世界的 z 軸轉
    w, x, y, z = (math.cos(h) * w - math.sin(h) * z, math.cos(h) * x - math.sin(h) * y,
                  math.cos(h) * y + math.sin(h) * x, math.cos(h) * z + math.sin(h) * w)
    # 機身的前、左、上三個軸在世界座標的方向
    front = (1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y))
    left = (2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x))
    up = (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y))
    s = camera_shift
    eye = [e + s[0] * f + s[1] * l + s[2] * u for e, f, l, u in zip(row[:3], front, left, up)]
    # 相機繞機身 y 軸轉 +90°：相機的前是機身的下，相機的上是機身的前，左不變
    return eye, ([-v for v in up], left, front), row[3:6], math.atan2(front[1], front[0])


class Truth:
    """相機和機身的真實位姿，世界座標 ENU、機身 FLU"""

    def __init__(self, path, shift_ms=0.0, yaw_deg=0.0, camera_shift=(0.0, 0.0, 0.0)):
        rows = sorted({float(r[0]): [float(v) for v in r[1:]] for r in map(str.split, open(path))}.items())
        self.times = [t + shift_ms for t, _ in rows]
        self.rows = [r for _, r in rows]
        for a, b in zip(self.rows, self.rows[1:]):  # q 和 −q 是同一個姿態，內插前先轉到同一邊
            if sum(x * y for x, y in zip(a[6:], b[6:])) < 0:
                b[6:] = [-v for v in b[6:]]
        self.yaw_rad = math.radians(yaw_deg)
        self.camera_shift = camera_shift

    def at(self, t):
        row = lerp(self.rows, self.times, t)
        if row is None:
            return None
        return camera_pose(row, self.yaw_rad, self.camera_shift)


def pixel_ray(axes, u, v, width, height):
    """影像座標（像素中心是 +0.5）→ 沿光軸走 1 m 的向量（世界座標 ENU）。axes 是 Truth.at 給的相機三個軸"""
    focal = width / 2 / math.tan(HFOV / 2)
    left, up = -(u - width / 2) / focal, -(v - height / 2) / focal
    return [a + left * l + up * t for a, l, t in zip(*axes)]


def project(eye, axes, point, width, height):
    """世界座標的點 → 影像座標（像素中心是 +0.5）和沿光軸的深度"""
    focal = width / 2 / math.tan(HFOV / 2)
    d = [p - e for p, e in zip(point, eye)]
    ahead, left, up = (sum(a * b for a, b in zip(axis, d)) for axis in axes)
    return width / 2 - focal * left / ahead, height / 2 - focal * up / ahead, ahead
