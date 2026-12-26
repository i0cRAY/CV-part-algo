#!/usr/bin/env python3
"""測試用：量開發板的座標誤差（M3 02、spec §14、manual-tests 3.1、3.4、3.10～3.12）。

用法：landmark_error.py <錄檔> <假 server 的 log 或離線回放的輸出> <measure.py 的逐筆真值> [設定檔，預設 config/dev_board.json]

每一次推薦（ok=true）量三項，都用推薦那一幀的時刻：
  地標：深度圖上地標（rescue_lesson4 的 car_cabin 頂面）的中心，跟它的真實座標投影到影像的位置差多少公尺。
        驗相機方向、光軸、z-depth 和深度幀的時間
  座標：推薦的 north、east，跟「推薦的像素用相機的真實位姿換成的地面座標」差多少，再扣掉 PX4 位置本身的誤差。
        驗姿態、yaw、t_cam 和內插
  來回：推薦的 north、east、down 用 §8.5 的公式投影回 RGB 畫面，要落在同一個像素
真值的換算照 Gazebo 相機的慣例寫（+X 往前看、+Y 往左、+Z 往上），不用開發板的公式，這樣開發板的公式弄錯才看得出來。
最後故意把真值弄錯（yaw、相機位置、時間），看誤差有沒有變大，證明量得出錯。無人機要從 Gazebo 世界的原點起飛。
"""
import bisect
import json
import math
import re
import statistics
import sys

from recording import ATTITUDE, POSITION, read_recording

HFOV = 1.0472              # 機型 model.sdf 的 horizontal_fov
RGB_WIDTH, RGB_HEIGHT = 640, 480
# car_cabin：世界座標 (−2.42, −3.02, 0.95)，1.10 × 1.15 × 0.45 m（rescue_lesson4.sdf）
CABIN = (-2.42, -3.02, 0.95 + 0.45 / 2)
CABIN_HALF = (1.10 / 2, 1.15 / 2)
CABIN_BAND_M = 0.1         # 高度跟頂面差這麼多以內的像素當成頂面；車身頂面低 0.43 m
CABIN_MIN_PIXELS = 100     # 7.5 m 高時約 600 個
MAX_GAP_MS = 100           # 真值、PX4 前後兩筆的間隔上限
LIMIT_M = 0.15             # §14


def lerp(samples, times, t):
    """samples 的每一筆是一串數字，times 是它們的時間。前後兩筆線性內插，夾不住或隔太遠回 None"""
    i = bisect.bisect_right(times, t)
    if i == 0 or i == len(times) or times[i] - times[i - 1] > MAX_GAP_MS:
        return None
    a = (t - times[i - 1]) / (times[i] - times[i - 1])
    return [x + a * (y - x) for x, y in zip(samples[i - 1], samples[i])]


def lerp_angles(samples, times, t):
    """角度（rad）走最短的方向內插"""
    i = bisect.bisect_right(times, t)
    if i == 0 or i == len(times) or times[i] - times[i - 1] > MAX_GAP_MS:
        return None
    a = (t - times[i - 1]) / (times[i] - times[i - 1])
    return [x + a * math.remainder(y - x, 2 * math.pi) for x, y in zip(samples[i - 1], samples[i])]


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
        n = math.hypot(*row[6:])
        w, x, y, z = (v / n for v in row[6:])
        h = self.yaw_rad / 2  # 自我檢查用：再繞世界的 z 軸轉
        w, x, y, z = (math.cos(h) * w - math.sin(h) * z, math.cos(h) * x - math.sin(h) * y,
                      math.cos(h) * y + math.sin(h) * x, math.cos(h) * z + math.sin(h) * w)
        # 機身的前、左、上三個軸在世界座標的方向
        front = (1 - 2 * (y * y + z * z), 2 * (x * y + w * z), 2 * (x * z - w * y))
        left = (2 * (x * y - w * z), 1 - 2 * (x * x + z * z), 2 * (y * z + w * x))
        up = (2 * (x * z + w * y), 2 * (y * z - w * x), 1 - 2 * (x * x + y * y))
        s = self.camera_shift
        eye = [e + s[0] * f + s[1] * l + s[2] * u for e, f, l, u in zip(row[:3], front, left, up)]
        # 相機繞機身 y 軸轉 +90°：相機的前是機身的下，相機的上是機身的前，左不變
        return eye, ([-v for v in up], left, front), row[3:6], math.atan2(front[1], front[0])


def project(eye, axes, point, width, height):
    """世界座標的點 → 影像座標（像素中心是 +0.5）和沿光軸的深度"""
    focal = width / 2 / math.tan(HFOV / 2)
    d = [p - e for p, e in zip(point, eye)]
    ahead, left, up = (sum(a * b for a, b in zip(axis, d)) for axis in axes)
    return width / 2 - focal * left / ahead, height / 2 - focal * up / ahead, ahead


def cabin_in_view(eye, axes, width, height):
    """照真值，頂面的四個角是不是都在影像裡，離邊緣至少 1 個像素"""
    for x in (-CABIN_HALF[0], CABIN_HALF[0]):
        for y in (-CABIN_HALF[1], CABIN_HALF[1]):
            u, v, _ = project(eye, axes, (CABIN[0] + x, CABIN[1] + y, CABIN[2]), width, height)
            if not (1 <= u <= width - 1 and 1 <= v <= height - 1):
                return False
    return True


def cabin_in(frame, eye, axes):
    """深度圖上頂面的中心像素、深度的中位數。找的位置不看真值；太小回 None"""
    w, h, focal = frame.width, frame.height, frame.width / 2 / math.tan(HFOV / 2)
    near = set()
    for i, mm in enumerate(frame.depth_mm):
        if mm:
            v, u = divmod(i, w)
            z = mm / 1000
            left, up = -(u + 0.5 - w / 2) / focal, -(v + 0.5 - h / 2) / focal
            if abs(eye[2] + z * (axes[0][2] + left * axes[1][2] + up * axes[2][2]) - CABIN[2]) < CABIN_BAND_M:
                near.add(i)
    best = []
    while near:  # 相連的像素分成一塊一塊，取最大的
        stack, blob = [near.pop()], []
        while stack:
            i = stack.pop()
            blob.append(i)
            for j in (i - w, i + w, i - 1 if i % w else -1, i + 1 if (i + 1) % w else -1):
                if j in near:
                    near.remove(j)
                    stack.append(j)
        best = max(best, blob, key=len)
    us, vs = [i % w for i in best], [i // w for i in best]
    if len(best) < CABIN_MIN_PIXELS:
        return None
    return (statistics.fmean(us) + 0.5, statistics.fmean(vs) + 0.5,
            statistics.median(frame.depth_mm[i] for i in best) / 1000)


def reproject(point, position, angles, t_cam, width, height, focal):
    """§8.5 的重新投影：p_b = (Rz·Ry·Rx)ᵀ·(T − P) − t_cam（NED、FRD）"""
    roll, pitch, yaw = angles
    x, y, z = (a - b for a, b in zip(point, position))
    x, y = math.cos(yaw) * x + math.sin(yaw) * y, -math.sin(yaw) * x + math.cos(yaw) * y
    x, z = math.cos(pitch) * x - math.sin(pitch) * z, math.sin(pitch) * x + math.cos(pitch) * z
    y, z = math.cos(roll) * y + math.sin(roll) * z, -math.sin(roll) * y + math.cos(roll) * z
    x, y, z = x - t_cam[0], y - t_cam[1], z - t_cam[2]
    return focal * y / z + width / 2, -focal * x / z + height / 2


def read_suggestions(path):
    found = []
    for line in open(path):
        if line.startswith("drop_suggestion ") and " ok=true " in line:
            fields = dict(p.split("=", 1) for p in line.split() if "=" in p)
            found.append({k: float(fields[k]) for k in
                          ("frame_timestamp", "pixel_u", "pixel_v", "north_m", "east_m", "down_m", "depth_m")})
    return found


def measure(suggestions, frames, positions, attitudes, truth, t_cam):
    results = []
    for s in suggestions:
        t = s["frame_timestamp"]
        pose = truth.at(t)
        position = lerp([m[2] for m in positions], [m[1] for m in positions], t)
        angles = lerp_angles([m[2] for m in attitudes], [m[1] for m in attitudes], t)
        if pose is None or position is None or angles is None or t not in frames:
            print(f"{t:.0f} ms：沒有前後的真值或 PX4 資料，略過", file=sys.stderr)
            continue
        eye, axes, base, yaw = pose
        r = {"t": t, "frame": frames[t]}
        visible = cabin_in_view(eye, axes, frames[t].width, frames[t].height)
        seen = cabin_in(frames[t], eye, axes) if visible else None
        if visible and seen is None:
            r["landmark_missing"] = True
        if seen is not None:
            u, v, depth = seen
            tu, tv, ahead = project(eye, axes, CABIN, frames[t].width, frames[t].height)
            metres = ahead / (frames[t].width / 2 / math.tan(HFOV / 2))
            r["landmark"] = math.hypot(u - tu, v - tv) * metres
            r["landmark_px"] = (u - tu, v - tv)
            r["landmark_depth"] = depth - ahead
        # 推薦的像素 → 世界座標。pixel 捨去過，用像素中心；depth_m 是垂直距離
        focal = RGB_WIDTH / 2 / math.tan(HFOV / 2)
        ray = [f - (s["pixel_u"] + 0.5 - RGB_WIDTH / 2) / focal * l - (s["pixel_v"] + 0.5 - RGB_HEIGHT / 2) / focal * u
               for f, l, u in zip(*axes)]
        scale = s["depth_m"] / -ray[2]
        east, north = eye[0] + scale * ray[0], eye[1] + scale * ray[1]
        px4 = (position[0] - base[1], position[1] - base[0])  # PX4 的 north、east 減真值
        total = (s["north_m"] - north, s["east_m"] - east)
        r["px4"], r["total"] = math.hypot(*px4), math.hypot(*total)
        r["board"] = math.hypot(total[0] - px4[0], total[1] - px4[1])
        r["yaw"] = math.degrees(math.remainder(angles[2] - (math.pi / 2 - yaw), 2 * math.pi))
        r["heading"] = math.degrees(math.pi / 2 - yaw) % 360
        r["tilt"] = math.degrees(math.acos(max(-1.0, min(1.0, -axes[0][2]))))
        u, v = reproject((s["north_m"], s["east_m"], s["down_m"]), position, angles, t_cam, RGB_WIDTH, RGB_HEIGHT, focal)
        r["round_trip"] = (u - s["pixel_u"], v - s["pixel_v"])
        results.append(r)
    return results


def worst(results, key):
    values = [r[key] for r in results if key in r]
    return f"平均 {statistics.fmean(values):.3f}、最大 {max(values):.3f} m（{len(values)} 次）" if values else "沒有"


def main():
    if len(sys.argv) not in (4, 5):
        sys.exit(__doc__)
    recording, log, truth_path = sys.argv[1:4]
    config = re.sub(r"//[^\n]*", "", open(sys.argv[4] if len(sys.argv) == 5 else "config/dev_board.json").read())
    t_cam = json.loads(config)["camera"]["t_cam"]
    frames, mavlink = read_recording(recording)
    frames = {float(f.sim_ms): f for f in frames}
    suggestions = read_suggestions(log)
    run = lambda truth: measure(suggestions, frames, mavlink[POSITION], mavlink[ATTITUDE], truth, t_cam)
    results = run(Truth(truth_path))
    if not results:
        sys.exit("沒有可以量的推薦")
    print("  sim ms  機頭  傾角 │ 地標 m（u、v 差的像素，深度差 m） │ 座標 m  含 PX4 m  PX4 m  yaw 差 │ 來回差的像素")
    for r in results:
        landmark = (f"{r['landmark']:.3f}（{r['landmark_px'][0]:+.2f}、{r['landmark_px'][1]:+.2f}，{r['landmark_depth']:+.3f}）"
                    if "landmark" in r else "該看到地標卻沒找到" if "landmark_missing" in r else "地標不在畫面裡")
        print(f"{r['t']:8.0f}  {r['heading']:4.0f}° {r['tilt']:3.1f}° │ {landmark} │ {r['board']:.3f}  {r['total']:.3f}  "
              f"{r['px4']:.3f}  {r['yaw']:+.2f}° │ {r['round_trip'][0]:.2f}、{r['round_trip'][1]:.2f}")
    print(f"地標：{worst(results, 'landmark')}")
    print(f"座標（扣掉 PX4 位置誤差）：{worst(results, 'board')}")
    print(f"PX4 位置誤差（不列入合格與否）：{worst(results, 'px4')}")
    # 印出的座標只到公釐，剛好在像素邊界時會差到隔壁，所以容許 0.1 個像素
    same = sum(all(-0.1 <= d <= 1.1 for d in r["round_trip"]) for r in results)
    print(f"投影回去同一個像素：{same}/{len(results)}")
    ok = all(r["board"] < LIMIT_M and r.get("landmark", 0) < LIMIT_M and "landmark_missing" not in r
             for r in results) and same == len(results)
    print("合格" if ok else "不合格", f"（上限 {LIMIT_M} m）")
    print("自我檢查，把真值弄錯：")
    for name, wrong in (("yaw 差 10°", {"yaw_deg": 10.0}), ("相機少 0.15 m 往前", {"camera_shift": (-0.15, 0.0, 0.0)}),
                        ("時間差 200 ms（移動中才看得出來）", {"shift_ms": 200.0})):
        broken = run(Truth(truth_path, **wrong))
        print(f"  {name}：地標 {worst(broken, 'landmark')}；座標 {worst(broken, 'board')}")
    sys.exit(0 if ok else 1)


main()
