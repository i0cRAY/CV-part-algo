#!/usr/bin/env python3
"""測試用：量平地懸停時同一個像素的深度跳動，降採樣前、後各算一次（M3 05、G7、manual-tests 3.3）。

用法：depth_noise.py <capture_depth.py 的原始深度> <錄檔> <measure.py 的逐筆真值>

三份要同一段時間錄。每個像素先扣掉「照相機真實位姿，平地（世界 z = 0）應該有的 z-depth」，剩下的才是雜訊，
無人機上下移動和傾斜就不會算進去。降採樣後的用錄檔裡同一時刻的幀，也就是開發板真的收到的。
"""
import array
import math
import statistics
import struct
import sys

from recording import read_recording
from truth import HFOV, Truth


def read_raw(path):
    """回傳 {sim ms: (寬, 高, 深度 m)}"""
    data, at, frames = open(path, "rb").read(), 0, {}
    while at < len(data):
        stamp, width, height = struct.unpack_from("<QII", data, at)
        at += 16
        depth = array.array("f", data[at:at + 4 * width * height])
        if sys.byteorder == "big":
            depth.byteswap()
        frames[stamp] = width, height, depth
        at += 4 * width * height
    return frames


def residuals(width, height, depth_m, pose):
    """每個像素的深度減平地應該有的 z-depth（m）。無效的（0、NaN、inf）是 None"""
    eye, (ahead, left, up), _, _ = pose
    focal = width / 2 / math.tan(HFOV / 2)
    found = []
    for i, z in enumerate(depth_m):
        v, u = divmod(i, width)
        # 像素方向在世界 z 的分量，沿光軸走 1 m；跟 landmark_error.py 一樣照 Gazebo 相機的慣例
        down = -(ahead[2] - (u + 0.5 - width / 2) / focal * left[2] - (v + 0.5 - height / 2) / focal * up[2])
        found.append(z - eye[2] / down if z > 0 and math.isfinite(z) else None)
    return found


def report(name, frames):
    """frames 是每一幀的 residuals"""
    pixels = [[r for r in pixel if r is not None] for pixel in zip(*frames)]
    pixels = [p for p in pixels if len(p) == len(frames)]
    print(f"{name}：{len(frames)} 幀，每幀都有效的像素 {len(pixels)}／{len(frames[0])}")
    if not pixels:
        sys.exit("沒有每幀都有效的像素")
    # 先平均變異數再開根號：只有幾十幀時，stddev 直接平均會偏小
    spread = math.sqrt(statistics.fmean(statistics.variance(p) for p in pixels)) * 1000
    each = sorted(statistics.stdev(p) * 1000 for p in pixels)
    means = [statistics.fmean(r for r in frame if r is not None) * 1000 for frame in frames]
    print(f"  同一個像素的 stddev {spread:.2f} mm（各像素 5%～95%：{each[len(each) // 20]:.2f}～{each[-1 - len(each) // 20]:.2f}）")
    print(f"  整幀平均跟真值差 {statistics.fmean(means):+.2f} mm（各幀 {min(means):+.2f}～{max(means):+.2f}）")


def main():
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    raw = read_raw(sys.argv[1])
    small = {f.sim_ms: f for f in read_recording(sys.argv[2])[0]}
    truth = Truth(sys.argv[3])
    poses = {t: truth.at(t) for t in raw}
    used = [t for t in raw if poses[t] is not None and t in small]
    if len(used) < len(raw):
        print(f"{len(raw) - len(used)} 幀沒有真值或不在錄檔裡，略過", file=sys.stderr)
    if len(used) < 2:
        sys.exit("可以量的幀不到 2 幀")
    heights = [poses[t][0][2] for t in used]
    print(f"相機高度 {min(heights):.3f}～{max(heights):.3f} m")
    report("降採樣前", [residuals(*raw[t], poses[t]) for t in used])
    report("降採樣後", [residuals(small[t].width, small[t].height, [mm / 1000 for mm in small[t].depth_mm], poses[t])
                     for t in used])


main()
